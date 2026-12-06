"""Navis interface inventory. Importing this module performs no probes or I/O."""
from dataclasses import dataclass
from types import MappingProxyType


@dataclass(frozen=True)
class Interface:
    protocol: str
    native_resume: bool
    auth: str = "unverified"


AGENTS = MappingProxyType({
    "codex": Interface("app-server", True),
    "claude": Interface("stream-json", True),
    "deepseek": Interface("dsh-headless", False),
    "grok-build": Interface("streaming-messages-json", True),
    "grok-bot": Interface("BLOCKED_UNSUPPORTED_INTERFACE", False),
})
