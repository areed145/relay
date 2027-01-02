"""Subject naming: ``<domain>.<site>.<kind>.<event>``.

A message *kind* is the same name without the site, ``<domain>.<kind>.<event>`` (``sigint.alert.opened``), so one
registered kind is published from every site: ``sigint.lake.alert.opened``, ``sigint.hewie.alert.opened``.

Request/reply traffic uses the same four tokens behind an ``rpc.`` prefix (``rpc.dispatch.ioc.case.start``) so that
JetStream streams, which capture ``<domain>.>``, never store or answer requests.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

TOKEN = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")
RESERVED_DOMAINS = frozenset({"relay", "rpc", "_inbox", "$js", "$sys", "$kv", "$o"})
RPC_PREFIX = "rpc"
DLQ_PREFIX = "relay.dlq"
# Relay's own messages, the only kinds allowed in the reserved ``relay`` domain. Source events and heartbeats are live
# (not stored): their lasting record is the RELAY_SOURCES and RELAY_SITES buckets. A site going quiet and coming back
# is stored at the hub (RELAY_RELAY), so a consumer that was down still hears of it.
STORED_SYSTEM_KINDS = frozenset(
    {
        "relay.site.quiet",
        "relay.site.back",
        "relay.space.low",
        "relay.space.ok",
        "relay.mode.changed",
        "relay.entity_mode.changed",
        "relay.piece.stopped",
        "relay.piece.back",
    }
)
SYSTEM_KINDS = STORED_SYSTEM_KINDS | {
    "relay.source.online",
    "relay.source.offline",
    "relay.site.heartbeat",
    "relay.reach.read",  # a request, never stored
    "relay.page.send",  # one too: a site asks its neighbor to send a page it couldn't
}


class SubjectError(ValueError):
    """A subject, kind or token that breaks the naming rules."""


def check_token(token: str, what: str = "token") -> str:
    if not TOKEN.match(token):
        raise SubjectError(
            f"{what} {token!r} must be 1-64 lowercase letters, digits, '_' or '-', starting with a letter or digit"
        )
    return token


@dataclass(frozen=True, slots=True)
class Kind:
    """A registered message type: ``<domain>.<kind>.<event>``."""

    domain: str
    noun: str
    event: str

    @classmethod
    def parse(cls, text: str) -> Kind:
        parts = text.split(".")
        if len(parts) != 3:
            raise SubjectError(f"kind {text!r} must have three tokens: <domain>.<kind>.<event>")
        domain, noun, event = (check_token(p, name) for p, name in zip(parts, ("domain", "kind", "event"), strict=True))
        if domain in RESERVED_DOMAINS and text not in SYSTEM_KINDS:
            raise SubjectError(f"domain {domain!r} is reserved")
        return cls(domain, noun, event)

    def subject(self, site: str) -> Subject:
        return Subject(self.domain, check_token(site, "site"), self.noun, self.event)

    def __str__(self) -> str:
        return f"{self.domain}.{self.noun}.{self.event}"


@dataclass(frozen=True, slots=True)
class Subject:
    """A concrete subject a message is published on."""

    domain: str
    site: str
    noun: str
    event: str

    @classmethod
    def parse(cls, text: str) -> Subject:
        parts = text.split(".")
        if len(parts) == 5 and parts[0] == RPC_PREFIX:
            parts = parts[1:]
        if len(parts) != 4:
            raise SubjectError(f"subject {text!r} must have four tokens: <domain>.<site>.<kind>.<event>")
        domain, site, noun, event = (check_token(p, n) for p, n in zip(parts, ("domain", "site", "kind", "event"), strict=True))
        if domain in RESERVED_DOMAINS and f"{domain}.{noun}.{event}" not in SYSTEM_KINDS:
            raise SubjectError(f"domain {domain!r} is reserved")
        return cls(domain, site, noun, event)

    @property
    def kind(self) -> Kind:
        return Kind(self.domain, self.noun, self.event)

    @property
    def rpc(self) -> str:
        return f"{RPC_PREFIX}.{self}"

    @property
    def dlq(self) -> str:
        return f"{DLQ_PREFIX}.{self}"

    def __str__(self) -> str:
        return f"{self.domain}.{self.site}.{self.noun}.{self.event}"


def pattern(domain: str | None = None, site: str | None = None, kind: str | None = None, event: str | None = None) -> str:
    """Build a subscription pattern; a missing token is ``*``.

    ``pattern("sigint", kind="alert")`` -> ``sigint.*.alert.*``
    """
    return ".".join(
        check_token(t, n) if t else "*" for t, n in ((domain, "domain"), (site, "site"), (kind, "kind"), (event, "event"))
    )


def check_pattern(text: str) -> str:
    """Validate a subscription pattern with NATS wildcards (``*`` one token, ``>`` the rest)."""
    parts = text.split(".")
    for i, p in enumerate(parts):
        if p == ">":
            if i != len(parts) - 1:
                raise SubjectError(f"'>' must be the last token in {text!r}")
        elif p != "*":
            check_token(p)
    return text


def matches(pat: str, subject: str) -> bool:
    """NATS wildcard match: ``sigint.*.alert.>`` matches ``sigint.lake.alert.opened``."""
    p, s = pat.split("."), subject.split(".")
    for i, tok in enumerate(p):
        if tok == ">":
            return len(s) > i
        if i >= len(s) or (tok != "*" and tok != s[i]):
            return False
    return len(p) == len(s)
