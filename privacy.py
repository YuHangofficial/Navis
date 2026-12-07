"""Sanitize free text before persistence. Never echo configuration on parse failure."""
import json
import re
from pathlib import Path


def configured_keys():
    try:
        config = json.loads((Path.home()/".pi/agent/models.json").read_text(encoding="utf-8-sig"))
        return {s for provider in config["providers"].values()
                if isinstance(provider, dict)
                and isinstance(s := provider.get("apiKey"), str) and len(s) >= 12}
    except (OSError, ValueError, AttributeError, KeyError, TypeError):
        return set()


#: Cache for :func:`redaction_keys`. Importing this module must not read the
#: user's Pi configuration, so it stays empty until the first caller needs keys.
KEYS = None


def redaction_keys():
    """Return the API keys to redact, reading the local Pi config on first use.

    The read is deliberately deferred out of import time: importing this module
    must not touch ``~/.pi/agent/models.json``. The result is cached so the keys
    are still read once, as before. A missing or unreadable file still yields an
    empty set.
    """
    global KEYS
    if KEYS is None:
        KEYS = configured_keys()
    return KEYS

FIELD = re.compile(
    r"""(?ix)((?:api[_-]?key|(?:access|refresh|auth)[_-]?token|password|secret)["']?\s*[:=]\s*)"""
    r"""(?:"(?:\\.|[^"\\])*(?:"|$)|'(?:\\.|[^'\\])*(?:'|$)|[^\s,"'}]+)""",
    re.DOTALL,
)


def mask_field(match):
    prefix = match[1]
    value = match[0][len(prefix):]
    quote = value[0] if value.startswith(('"', "'")) else ""
    return prefix + quote + "[redacted]" + quote


def clean(value, keys=None):
    """Redact credentials from ``value``.

    ``keys`` lets a caller inject the exact secrets to remove; when it is omitted
    the lazily loaded local configuration supplies them.
    """
    text = str(value)
    text = re.sub(r"(?im)^(\s*(?:set-cookie|cookie)\s*:)\s*[^\r\n]+", r"\1 [redacted]", text)
    text = re.sub(r'''(?i)(["'](?:cookie|set-cookie)["']\s*:\s*)"(?:\\.|[^"\\])*"''',r'\1"[redacted]"',text)
    for secret in sorted(redaction_keys() if keys is None else keys, key=len, reverse=True):
        text = text.replace(secret, "[redacted]")
    text = re.sub(r"(?i)\b(Bearer|Basic)\s+[^\s,\"']+", r"\1 [redacted]", text)
    text = FIELD.sub(mask_field, text)
    return re.sub(r"\b(?:sk-|xai-|ghp_|github_pat_)[a-zA-Z0-9_-]{8,}", "[redacted]", text)
