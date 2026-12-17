"""LLM-провайдеры: Anthropic (Claude) и любой OpenAI-совместимый endpoint.

Переводят с учётом глоссария и типа строки; ответ — строгий JSON-массив.
"""

from __future__ import annotations

from ck3loc.core import instructions, net

import json

from .base import ProviderError, ProviderIncomplete, ProviderInfo, ProviderThrottled, TranslationProvider
from .presets import endpoint, preset, preset_for_url

_LANG_NAMES = {
    "english": "английского", "french": "французского", "german": "немецкого",
    "spanish": "испанского", "russian": "русский", "simp_chinese": "китайского",
    "korean": "корейского", "polish": "польского", "japanese": "японского",
}

_SYSTEM = """Ты — профессиональный переводчик модов Crusader Kings 3.
Правила:
1. Маркеры вида ⟦T1⟧ — защищённые игровые коды: переноси их в перевод без изменений, не переводить и не удалять.
2. Литеральную последовательность \\n сохраняй как есть.
3. Тип строки подсказывает стиль: name/title — краткое название; desc — описание; rule — правило игры; tooltip — подсказка.
4. Соблюдай глоссарий, если он дан.
5. Верни ТОЛЬКО JSON-массив строк-переводов той же длины и в том же порядке, без пояснений."""


def _build_user_prompt(texts, source_lang, target_lang, glossary, context_types, guidance=''):
    src = _LANG_NAMES.get(source_lang, source_lang)
    tgt = _LANG_NAMES.get(target_lang, target_lang)
    parts = [f"Переведи с {src} на {tgt}."]
    if glossary:
        parts.append("Глоссарий (обязательно):")
        parts.extend(f"  {s} → {t}" for s, t in glossary[:80])
    items = []
    for i, text in enumerate(texts):
        t = (context_types[i] if context_types and i < len(context_types)
             else "text")
        items.append({"type": t, "text": text})
    parts.append("Строки (JSON):")
    parts.append(json.dumps(items, ensure_ascii=False))
    return instructions.append("\n".join(parts),guidance)


def _parse_array(raw: str, expected: int) -> list[str]:
    """Разобрать JSON-массив переводов.

    Неполный или обрезанный ответ — это ``ProviderIncomplete``: конвейер
    повторит батч меньшими частями, а не потеряет строки и не остановит задание.
    """
    raw = raw.strip()
    if raw.startswith("```"):
        raw = raw.strip("`")
        if raw.startswith("json"):
            raw = raw[4:]
    start, end = raw.find("["), raw.rfind("]")
    if start == -1 or end == -1:
        raise ProviderIncomplete("LLM вернула не JSON-массив.")
    try:
        arr = json.loads(raw[start : end + 1])
    except json.JSONDecodeError as e:
        raise ProviderIncomplete(f"LLM вернула повреждённый JSON: {e.msg}") from e
    if not isinstance(arr, list) or len(arr) != expected:
        raise ProviderIncomplete(
            f"LLM вернула {len(arr) if isinstance(arr, list) else '?'} строк "
            f"вместо {expected}."
        )
    return [str(x) for x in arr]


def _reject_echo(values, api_key: str) -> None:
    if api_key and any(api_key in text for text in values):
        raise ProviderError('Сервис вернул данные авторизации. Ответ отклонён.')


def list_models(base_url: str, api_key: str = "") -> list[str]:
    """Модели OpenAI-совместимого сервиса: GET {base_url}/models → data[].id."""
    import httpx

    base_url = (base_url or "").strip().rstrip("/")
    if not base_url:
        raise ProviderError("Укажите адрес OpenAI-совместимого API.")
    base_url = endpoint(base_url)
    headers = {"Authorization": f"Bearer {api_key}"} if api_key else {}
    try:
        resp = net.get(f"{base_url}/models", headers=headers, timeout=30.0)
    except httpx.HTTPError:
        raise ProviderError(f"LLM API ({base_url}): сетевая ошибка") from None
    if resp.status_code != 200:
        raise ProviderError(f"LLM API ({base_url}): HTTP {resp.status_code}")
    try:
        payload = resp.json()
        items = payload.get("data", payload.get("models", [])) if isinstance(payload, dict) else payload
        names = {str(i.get("id") or i.get("name")) for i in items if isinstance(i, dict) and (i.get("id") or i.get("name"))}
    except (ValueError, AttributeError, TypeError) as e:
        raise ProviderError(f"LLM API ({base_url}): неожиданный ответ списка моделей") from e
    _reject_echo(names, api_key)
    return sorted(names)


class AnthropicProvider(TranslationProvider):
    default_model = "claude-sonnet-5"
    info = ProviderInfo("claude", "Claude (Anthropic API)", needs_key=True, wave=2)
    batch_size = 30

    def translate_batch(self, texts, source_lang, target_lang,
                        glossary=None, context_types=None, *, guidance=''):
        import httpx

        if not self.api_key:
            raise ProviderError("Не задан API-ключ Anthropic. Настройки → ключи.")
        model = self.options.get("model") or self.default_model
        try:
            resp = net.post(
                "https://api.anthropic.com/v1/messages",
                headers={
                    "x-api-key": self.api_key,
                    "anthropic-version": "2023-06-01",
                },
                json={
                    "model": model,
                    "max_tokens": self.options.get("response_tokens") or 8000,
                    "system": _SYSTEM,
                    "messages": [{
                        "role": "user",
                        "content": _build_user_prompt(
                            texts, source_lang, target_lang, glossary,
                            context_types, guidance),
                    }],
                },
                timeout=180.0,
            )
            resp.raise_for_status()
            payload = resp.json()
        except httpx.HTTPStatusError as e:
            if e.response.status_code == 429:
                raise ProviderThrottled(e.response.headers.get("Retry-After","")) from None
            raise ProviderError(
                f"Anthropic: HTTP {e.response.status_code} — "
                f"{e.response.text[:200]}"
            ) from e
        except httpx.HTTPError as e:
            raise ProviderError(f"Anthropic: сетевая ошибка ({e})") from e
        blocks = payload.get("content", [])
        raw = "".join(b.get("text", "") for b in blocks if b.get("type") == "text")
        return _parse_array(raw, len(texts))


class OpenAICompatProvider(TranslationProvider):
    default_model = "gpt-4o-mini"
    info = ProviderInfo("openai", "LLM (OpenAI-совместимый API)",
                        needs_key=True, wave=2)
    batch_size = 30

    def translate_batch(self, texts, source_lang, target_lang,
                        glossary=None, context_types=None, *, guidance=''):
        import httpx

        base_url = endpoint(self.options.get("base_url"))
        profile = preset(preset_for_url(base_url))
        if not self.api_key and profile.id != 'custom' and profile.needs_key:
            raise ProviderError("Не задан API-ключ. Настройки → ключи.")
        model = self.options.get("model") or self.default_model
        # Локальным серверам (LM Studio, llama.cpp, Ollama) ключ не нужен.
        headers = {"Authorization": f"Bearer {self.api_key}"} if self.api_key else {}
        try:
            resp = net.post(
                f"{base_url}/chat/completions",
                headers=headers,
                json={
                    "model": model,
                    **({"max_tokens": self.options["response_tokens"]} if self.options.get("response_tokens") else {}),
                    "messages": [
                        {"role": "system", "content": _SYSTEM},
                        {"role": "user", "content": _build_user_prompt(
                            texts, source_lang, target_lang, glossary,
                            context_types, guidance)},
                    ],
                },
                timeout=180.0,
            )
            resp.raise_for_status()
            payload = resp.json()
        except httpx.HTTPStatusError as e:
            if e.response.status_code == 429:
                raise ProviderThrottled(e.response.headers.get("Retry-After","")) from None
            raise ProviderError(f"LLM API ({base_url}): HTTP {e.response.status_code}") from None
        except httpx.HTTPError:
            raise ProviderError(f"LLM API ({base_url}): сетевая ошибка") from None
        raw = payload.get("choices", [{}])[0].get("message", {}).get("content", "")
        translated = _parse_array(raw, len(texts))
        _reject_echo(translated, self.api_key)
        return translated
