"""Which durable consumer reads which route, for the parts of Relay that read a list of them from the config.

A route's consumer is named by a number, ``<prefix>-<n>``. Going by its position alone, adding or reordering routes
would hand one route's place to another and lose what it had waiting. So a route keeps the consumer that already reads
its pattern, a changed one takes over a consumer no other route wants, and what is left over is removed.
"""

from __future__ import annotations

import logging
import re

from .client import Relay

log = logging.getLogger("relay.durables")


async def assign(relay: Relay, prefix: str, patterns: list[str]) -> dict[str, str]:
    """The durable for each pattern. Removes the consumers named ``<prefix>-<n>`` that no pattern needs anymore."""
    named = re.compile(re.escape(prefix) + r"-(\d+)")
    have: dict[tuple[str, str], str | None] = {}  # (stream, durable) -> the pattern it reads
    for s in await relay.js.streams_info():
        if s.config.name and s.state.consumer_count:
            for c in await relay.js.consumers_info(s.config.name):
                if named.fullmatch(c.name):
                    have[s.config.name, c.name] = c.config.filter_subject
    want = {p: await relay.stream_for(p) for p in patterns}
    out: dict[str, str] = {}
    for same in (True, False):
        for p, stream in want.items():
            free = sorted(((s, n) for s, n in have if s == stream), key=lambda k: int(k[1].rsplit("-", 1)[1]))
            found = next((k for k in free if not same or have[k] == p), None)
            if p not in out and found:
                out[p] = found[1]
                del have[found]
    for stream, name in have:
        log.info("no route needs %s anymore: removed", name)
        await relay.js.delete_consumer(stream, name)
    number = 0
    for p in want:
        while p not in out:
            if f"{prefix}-{number}" not in out.values():
                out[p] = f"{prefix}-{number}"
            number += 1
    return out
