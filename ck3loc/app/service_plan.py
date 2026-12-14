"""Bind a confirmed translation to the exact provider used for the draft."""
from __future__ import annotations

import hashlib
import json

from ck3loc.providers import chatgpt, registry
from ck3loc.providers.base import TranslationProvider


def _reference(*values: str) -> str:
    return hashlib.sha256(json.dumps(values).encode()).hexdigest()


def account_ref(registration: str) -> str:
    return _reference('chatgpt', registration)[:16] if registration else ''


def billing(name: str, requests: int) -> dict:
    if not requests or name.endswith('_free'):
        return dict(billing='none', cost=0)
    return dict(billing='subscription' if name == 'chatgpt' else 'unknown', cost=None)


def service_ref(provider: TranslationProvider) -> str:
    """Compare the constructed client, including its credential, not fresh settings."""
    name = provider.info.name
    options = provider.options
    return _reference(name, getattr(provider, 'registration', ''), provider.api_key,
                      options.get('base_url', ''), options.get('folder_id', ''),
                      options.get('model', ''))


def connection(name: str, model: str) -> dict:
    """Read the selected credential without probing the service or renewing tokens."""
    provider = registry.make_provider(name, **({'model': model} if model else {}))
    result = dict(service_ref=service_ref(provider), recipient=provider.info.title)
    if name == 'chatgpt':
        if not model or not provider.registration or not chatgpt.is_signed_in(provider.registration):
            raise ValueError('Select a signed-in ChatGPT account and model')
        result['account_ref'] = account_ref(provider.registration)
    elif provider.info.needs_key:
        if not provider.api_key and registry.key_required(name):
            raise ValueError('Missing provider credentials')
        if name == 'openai':
            result['recipient'] = provider.options.get('base_url') or 'https://api.openai.com/v1'
        if name == 'deepl':
            result['recipient'] = 'api-free.deepl.com' if provider.api_key.endswith(':fx') else 'api.deepl.com'
    return result
