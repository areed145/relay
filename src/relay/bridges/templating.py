"""Small helpers bridges share: fill a ``{name}`` template from a message, and match a message against ``when``."""

from __future__ import annotations

import string
from typing import Any

from ..envelope import Envelope


class _Fields(dict[str, Any]):
    def __missing__(self, key: str) -> str:
        return ""


def fields(env: Envelope, **extra: Any) -> dict[str, Any]:
    """What a template can name: the payload's top-level fields, then ``site``, ``service``, ``kind``, ``event``,
    ``id``, ``correlation``, ``entity`` (the first Lattice id) and anything in ``extra``."""
    s = env.subject
    out: dict[str, Any] = dict(env.data) if isinstance(env.data, dict) else {"data": env.data}
    out.update(
        site=s.site,
        service=env.source.service,
        kind=env.kind,
        event=s.event,
        id=env.id,
        correlation=env.correlation or env.id,
        entity=env.entities[0] if env.entities else "",
    )
    out.update(extra)
    return out


def fill(template: str, values: dict[str, Any]) -> str:
    """``"{site}: {title}"`` -> ``"lake: Freezer warm"``. A missing name is empty, never an error."""
    return string.Formatter().vformat(template, (), _Fields(values))


def wanted(when: dict[str, Any] | None, values: dict[str, Any]) -> bool:
    """Every ``when`` key equals the message's field (a list means any of them)."""
    for k, want in (when or {}).items():
        got = values.get(k)
        if isinstance(want, list):
            if got not in want:
                return False
        elif got != want:
            return False
    return True
