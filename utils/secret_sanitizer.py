"""Redact credentials from provider errors and persisted diagnostic data."""

from __future__ import annotations

import os
import re
from collections.abc import Mapping
from typing import Any


_SECRET_ENV_NAMES = (
    'WOLFRAM_APP_ID',
    'RAPIDAPI_KEY',
    'ALPHA_VANTAGE_API_KEY',
    'SUPABASE_KEY',
    'FINNHUB_API_KEY',
    'FRED_API_KEY',
    'MASSIVE_API_KEY',
    'NVIDIA_API_KEY',
    'SUPABASE_DB_PASSWORD',
)
_SENSITIVE_FIELD_TOKENS = (
    'api_key', 'apikey', 'app_id', 'appid', 'token', 'secret',
    'password', 'passwd', 'credential', 'authorization', 'cookie',
)
_QUERY_SECRET = re.compile(
    r'(?i)([?&](?:api[_-]?key|appid|app[_-]?id|token|access[_-]?token|secret|password)=)[^&#\s"<>]+'
)
_HEADER_SECRET = re.compile(
    r'''(?i)(["']?\b(?:x-api-key|x-alpha-vantage-key|x-wolfram-app-id|x-rapidapi-key|apikey|appid|authorization|cookie)\b["']?\s*[:=]\s*["']?)[^\s"'<>;,}]+'''
)
_JSON_SECRET = re.compile(
    r'''(?i)(["']?\b(?:api[_-]?key|appid|app[_-]?id|token|access[_-]?token|secret|password|authorization|cookie)\b["']?\s*:\s*["']?)[^\s"'<>;,}]+'''
)
_BEARER_SECRET = re.compile(r'(?i)(\bbearer\s+)[a-z0-9._~+/-]+=*')


def configured_secrets(extra: tuple[str, ...] = ()) -> tuple[str, ...]:
    values = {
        value for value in (os.environ.get(name) for name in _SECRET_ENV_NAMES)
        if isinstance(value, str) and value
    }
    values.update(value for value in extra if isinstance(value, str) and value)
    return tuple(sorted(values, key=len, reverse=True))


def sanitize_text(value: Any, *, extra_secrets: tuple[str, ...] = ()) -> str:
    text = str(value or '')
    for secret in configured_secrets(extra_secrets):
        text = text.replace(secret, '***')
    text = _QUERY_SECRET.sub(r'\1***', text)
    text = _HEADER_SECRET.sub(r'\1***', text)
    text = _JSON_SECRET.sub(r'\1***', text)
    return _BEARER_SECRET.sub(r'\1***', text)


def sanitize_payload(value: Any, *, extra_secrets: tuple[str, ...] = None) -> Any:
    """Recursively redact secret-like fields and sanitize free text."""
    extra_secrets = extra_secrets or ()
    if isinstance(value, Mapping):
        sanitized = {}
        for key, item in value.items():
            key_text = str(key)
            normalized = key_text.lower().replace('-', '_')
            if any(token in normalized for token in _SENSITIVE_FIELD_TOKENS):
                sanitized[key_text] = '***'
            else:
                sanitized[key_text] = sanitize_payload(item, extra_secrets=extra_secrets)
        return sanitized
    if isinstance(value, (list, tuple, set)):
        return [sanitize_payload(item, extra_secrets=extra_secrets) for item in value]
    if isinstance(value, str):
        return sanitize_text(value, extra_secrets=extra_secrets)
    if value is None or isinstance(value, (bool, int, float)):
        return value
    return sanitize_text(value, extra_secrets=extra_secrets)


def allowlisted_fields(value: Any, allowed: tuple[str, ...]) -> dict[str, Any]:
    """Keep only approved top-level diagnostic fields, then redact values."""
    if not isinstance(value, Mapping):
        return {}
    return sanitize_payload({key: value[key] for key in allowed if key in value})
