"""A made-up weather office: it says beforehand which weather is coming, and the upset that is that weather follows.

It speaks what the US National Weather Service speaks (``/alerts/active``, GeoJSON), so the site's Relay reads it with the bridge
that it would read the real one with (``nws``). Every warning has the status ``Exercise``, which that bridge takes only where it
is told to, so none can pass for real weather.

An office is seldom right to the minute: the weather comes up to ``OFF`` before or after what it said. It says nothing of any
upset that isn't weather, or that no real office could know of: only of those with ``foretold`` in ``upsets.yaml``.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

from sensors import chance
from upsets import Upset, Upsets

OFF = 30 * 60.0  # seconds


def _said(at: float) -> str:
    return datetime.fromtimestamp(at, UTC).isoformat()


def warning(u: Upset, at: float) -> dict[str, Any] | None:
    """What the office says of an upset at a moment; None before it knows, and once it is over."""
    f = u.foretold
    if f is None:
        return None
    issued, onset = u.at - f.ahead, u.at + OFF * (2 * chance(u.seed, "onset") - 1)
    onset -= onset % 900  # a quarter of an hour is as exact as they get
    if not issued <= at < onset + f.lasts:
        return None
    body = {"id": f"urn:exercise:{u.seed}", "event": f.what, "status": "Exercise", "messageType": "Alert"}
    body |= {"severity": f.severity.capitalize(), "headline": f.says or f.what, "sent": _said(issued)}
    body |= {"effective": _said(issued), "onset": _said(onset), "ends": _said(onset + f.lasts), "expires": _said(onset + f.lasts)}
    return {"type": "Feature", "geometry": None, "properties": body}


def alerts_json(upsets: Upsets, n: int, at: float, asked: Upset | None = None) -> dict[str, Any]:
    """What is in force: of the upset before the ``n``th, of that one, and of the next, and of one that somebody ``asked`` for."""
    found = [warning(u, at) for u in (*(upsets[i] for i in range(max(0, n - 1), n + 2)), *([asked] if asked else []))]
    return {"type": "FeatureCollection", "features": [f for f in found if f], "updated": _said(at)}
