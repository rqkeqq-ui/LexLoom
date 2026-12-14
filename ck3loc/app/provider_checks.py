"""Explicit non-generating probes shared by Qt and the MCP adapter."""
from __future__ import annotations

import re

from ck3loc.providers import chatgpt, llm, presets, registry


def model_ids(name: str, destination: str, *, key: str | None = None, refresh: bool = True) -> list[str]:
    if name == 'chatgpt':
        return sorted({row['slug'] for row in chatgpt.models(destination, refresh=refresh)})
    if name == 'openai':
        url = presets.endpoint(destination)
        if key is None:
            key = registry.get_api_key(name, base_url=url)
        return llm.list_models(url, key)
    raise ValueError('Provider has no model catalogue')


def connection_status(name: str, cfg: dict, *, key: str | None = None,
                      include_models: bool = False, allow_catalogue: bool = True) -> dict:
    """Read an existing catalogue only. A stored key is not proof of access."""
    model = cfg.get(name + '_model', '')
    if name == 'chatgpt':
        destination = cfg.get('chatgpt_account', '')
        if not allow_catalogue or not destination or not chatgpt.is_signed_in(destination):
            return dict(state='login', network_checked=False, reason='Нужен вход')
    elif registry.PROVIDERS[name].info.needs_key:
        destination = cfg.get('openai_base_url', '')
        if key is None:
            extra = dict(base_url=destination) if name == 'openai' else {}
            key = registry.get_api_key(name, **extra)
        if name != 'openai':
            if key:
                return dict(state='unchecked', network_checked=False, reason='Ключ сохранён')
            return dict(state='missing', network_checked=False, reason='Добавьте ключ API')
        profile = presets.preset(presets.preset_for_url(presets.endpoint(destination)))
        if not allow_catalogue or (not key and profile.id != 'custom' and profile.needs_key):
            return dict(state='missing', network_checked=False, reason='Добавьте ключ API')
    else:
        return dict(state='unchecked', network_checked=False, reason='Перевод не отправлялся')

    models = model_ids(name, destination, key=key, refresh=False)
    report = dict(state='catalogue', network_checked=True, reason='Перевод не отправлялся')
    if model and model not in models:
        report.update(state='offline', reason='Модель недоступна')
    if include_models:
        report['models'] = models
    return report


def check_failure(exc: Exception) -> dict:
    """Return a known failure category only, never provider text or URLs."""
    if isinstance(exc, chatgpt.SignInRequired):
        return dict(state='login', reason='Нужен вход', network_checked=False)
    match = re.search(r'HTTP (\d{3})\b', str(exc))
    code = int(match[1]) if match else None
    state = {401:'login', 403:'login', 402:'funds', 429:'limit'}.get(code, 'offline')
    return dict(state=state, http_status=code, reason='Не удалось проверить доступ', network_checked=True)
