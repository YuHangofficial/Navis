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


KEYS = configured_keys()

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


def clean(value):
    text = str(value)
    text = re.sub(r"(?im)^(\s*(?:set-cookie|cookie)\s*:)\s*[^\r\n]+", r"\1 [redacted]", text)
    text = re.sub(r'''(?i)(["'](?:cookie|set-cookie)["']\s*:\s*)"(?:\\.|[^"\\])*"''',r'\1"[redacted]"',text)
    for secret in sorted(KEYS, key=len, reverse=True):
        text = text.replace(secret, "[redacted]")
    text = re.sub(r"(?i)\b(Bearer|Basic)\s+[^\s,\"']+", r"\1 [redacted]", text)
    text = FIELD.sub(mask_field, text)
    return re.sub(r"\b(?:sk-|xai-|ghp_|github_pat_|pcp_)[a-zA-Z0-9_-]{8,}", "[redacted]", text)
