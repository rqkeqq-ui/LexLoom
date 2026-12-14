"""Профили OpenAI-совместимых сервисов. Адрес определяет получателя ключа."""

from __future__ import annotations

from dataclasses import dataclass, replace
from urllib.parse import urlsplit

from ck3loc.core import settings


@dataclass(frozen=True)
class LlmPreset:
    id: str
    title: str
    base_url: str
    model: str          # модель по умолчанию; пусто — выбрать через «Загрузить модели»
    needs_key: bool
    key_url: str = ''


PRESETS: tuple[LlmPreset, ...] = (
    LlmPreset('custom', 'Свой адрес', '', '', True),
    LlmPreset('openai', 'OpenAI', 'https://api.openai.com/v1', 'gpt-4o-mini', True,
              'https://platform.openai.com/api-keys'),
    LlmPreset('deepseek', 'DeepSeek', 'https://api.deepseek.com/v1', 'deepseek-chat', True,
              'https://platform.deepseek.com/api_keys'),
    LlmPreset('mistral', 'Mistral', 'https://api.mistral.ai/v1', 'mistral-small-latest', True,
              'https://console.mistral.ai/api-keys'),
    LlmPreset('openrouter', 'OpenRouter', 'https://openrouter.ai/api/v1', '', True, 'https://openrouter.ai/keys'),
    LlmPreset('lmstudio', 'LM Studio (локально)', 'http://127.0.0.1:1234/v1', '', False),
    LlmPreset('ollama', 'Ollama (локально)', 'http://127.0.0.1:11434/v1', '', False),
    LlmPreset('llamacpp', 'llama.cpp (локально)', 'http://127.0.0.1:8080/v1', '', False),
)
_BY_ID = {p.id: p for p in PRESETS}


def endpoint(url: str) -> str:
    """Keep path case and port. Never store or display embedded credentials."""
    address = (url or '').strip() or _BY_ID['openai'].base_url
    try:
        parts = urlsplit(address)
        if (parts.scheme not in ('http', 'https') or not parts.hostname or parts.port == 0
                or parts.username is not None or any(c in address for c in '?#\\')
                or any(c.isspace() or ord(c) < 32 for c in address)):
            raise ValueError
    except ValueError:
        raise ValueError('Проверьте адрес сервера') from None
    return parts._replace(netloc=parts.netloc.lower()).geturl().rstrip('/')


def saved_presets(cfg: dict) -> list[LlmPreset]:
    models = cfg.get('openai_models', {})
    profiles = [replace(p, model=models.get(p.base_url, p.model)) for p in PRESETS]
    for url, model in models.items():
        try:
            if endpoint(url) == url and preset_for_url(url) == 'custom':
                profiles.append(LlmPreset(url, url, url, model, False))
        except ValueError:
            continue
    return profiles


def profile_values(url: str, model: str, *, cfg: dict | None = None) -> dict:
    cfg = settings.load() if cfg is None else cfg
    models = dict(cfg.get('openai_models', {}))
    try:
        if cfg.get('openai_base_url') or cfg.get('openai_model'):
            models[endpoint(cfg.get('openai_base_url'))] = cfg['openai_model']
    except ValueError:
        pass  # An invalid legacy URL must not prevent correcting the address.
    address = endpoint(url)
    models[address] = model
    return dict(openai_base_url=address if url.strip() else '', openai_model=model, openai_models=models)


def preset(preset_id: str) -> LlmPreset:
    return _BY_ID.get(preset_id, PRESETS[0])


def preset_for_url(url: str) -> str:
    if not url:
        return 'custom'
    try:
        target = endpoint(url)
    except ValueError:
        return 'custom'
    return next((p.id for p in PRESETS if p.base_url == target), 'custom')


def apply_preset(preset_id: str) -> LlmPreset:
    """Записать адрес и модель пресета; модель пользователя (не из пресетов) сохраняется."""
    chosen = preset(preset_id)
    if chosen.id == 'custom':
        return chosen
    current_model = (settings.get('openai_model') or '').strip()
    default_models = {p.model for p in PRESETS if p.model}
    values = {'openai_base_url': chosen.base_url}
    if not current_model or current_model in default_models:
        values['openai_model'] = chosen.model
    settings.save(values)
    return chosen
