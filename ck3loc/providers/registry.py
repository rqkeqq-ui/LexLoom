"""Реестр провайдеров и хранение API-ключей (Windows Credential Manager)."""

from __future__ import annotations

from hashlib import sha256

from ck3loc.core import settings

from .base import ProviderError, TranslationProvider
from .deepl import DeepLProvider
from .google import GoogleProvider
from .google_free import GoogleFreeProvider
from .llm import AnthropicProvider, OpenAICompatProvider
from .presets import endpoint, preset, preset_for_url
from .yandex import YandexProvider
from .chatgpt import ChatGPTProvider
from .web_free import WEB_FREE_PROVIDERS

PROVIDERS: dict[str, type[TranslationProvider]] = {
    "google_free": GoogleFreeProvider,
    **{p.info.name: p for p in WEB_FREE_PROVIDERS},
    "google": GoogleProvider,
    "yandex": YandexProvider,
    "deepl": DeepLProvider,
    "claude": AnthropicProvider,
    "openai": OpenAICompatProvider,
    'chatgpt': ChatGPTProvider,
}

_KEYRING_SERVICE = "ck3loc"


def _slot(provider_name: str, base_url: str | None) -> str:
    if provider_name == 'openai':
        address = endpoint(settings.get('openai_base_url') if base_url is None else base_url)
        return f"openai_{sha256(address.encode()).hexdigest()}_api_key"
    return f"{provider_name}_api_key"


def get_api_key(provider_name: str, *, base_url: str | None = None) -> str:
    try:
        import keyring

        return keyring.get_password(_KEYRING_SERVICE, _slot(provider_name, base_url)) or ""
    except Exception:
        return ""


def set_api_key(provider_name: str, key: str, *, base_url: str | None = None) -> None:
    import keyring

    slot = _slot(provider_name, base_url)
    if key:
        keyring.set_password(_KEYRING_SERVICE, slot, key)
    elif keyring.get_password(_KEYRING_SERVICE, slot):
        keyring.delete_password(_KEYRING_SERVICE, slot)


def has_legacy_key(base_url: str) -> bool:
    try:
        import keyring

        slot = _slot('openai', base_url)
        destination = keyring.get_password(_KEYRING_SERVICE, 'openai_migration_target')
        if destination and destination != slot:
            return False
        legacy = keyring.get_password(_KEYRING_SERVICE, 'openai_api_key')
        current = keyring.get_password(_KEYRING_SERVICE, slot)
        return bool(legacy and (not current or (destination and current == legacy)))
    except Exception:
        return False


def bind_legacy_key(base_url: str) -> None:
    """Move the unscoped key only after an explicit choice of recipient."""
    import keyring
    from filelock import FileLock
    from ck3loc.core.db import data_dir

    with FileLock(str(data_dir() / 'openai-migration.lock'), timeout=5):
        slot = _slot('openai', base_url)
        if not has_legacy_key(base_url):
            raise ValueError('Проверьте сохранённые ключи')
        legacy = keyring.get_password(_KEYRING_SERVICE, 'openai_api_key')
        # If copying succeeded but removing the legacy entry failed, a retry
        # may finish the transfer only for that same address.
        keyring.set_password(_KEYRING_SERVICE, 'openai_migration_target', slot)
        keyring.set_password(_KEYRING_SERVICE, slot, legacy)
        if keyring.get_password(_KEYRING_SERVICE, slot) != legacy:
            raise ValueError('Не удалось сохранить ключ')
        keyring.delete_password(_KEYRING_SERVICE, 'openai_api_key')


# Параметры провайдеров из «Настройки → Дополнительно для LLM и Яндекса».
SETTING_OPTIONS = {
    "openai": {"base_url": "openai_base_url", "model": "openai_model"},
    "claude": {"model": "claude_model"},
    "yandex": {"folder_id": "yandex_folder_id"},
}


def provider_options(name: str, options: dict | None = None) -> dict:
    """Явные параметры важнее сохранённых в настройках."""
    cfg = settings.load()
    merged = dict(options or {})
    for option, key in SETTING_OPTIONS.get(name, {}).items():
        if not merged.get(option):
            value = (cfg.get(key) or "").strip()
            if value:
                merged[option] = value
    return merged


def key_required(name: str) -> bool:
    """Нужен ли ключ: свой OpenAI-совместимый сервер (локальный ИИ) может работать без него."""
    cls = PROVIDERS.get(name)
    if cls is None or not cls.info.needs_key:
        return False
    if name == "openai":
        url = provider_options(name).get("base_url")
        return not url or (preset_for_url(url) != 'custom' and preset(preset_for_url(url)).needs_key)
    return True


def make_provider(name: str, **options) -> TranslationProvider:
    cls = PROVIDERS.get(name)
    if cls is None:
        raise ProviderError(
            f"Неизвестный провайдер «{name}». Доступны: {', '.join(PROVIDERS)}"
        )
    resolved = provider_options(name, options)
    if name == 'openai':
        address = endpoint(resolved.get('base_url'))
        resolved['base_url'] = address
        return cls(api_key=get_api_key(name, base_url=address), **resolved)
    return cls(api_key=get_api_key(name), **resolved)


def provider_titles() -> list[tuple[str, str, int]]:
    """(имя, заголовок, волна) — для интерфейса."""
    return [(n, c.info.title, c.info.wave) for n, c in PROVIDERS.items()]
