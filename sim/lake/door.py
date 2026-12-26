"""One alarm through the lake's own files: the front door is left open.

1. Opening it is one page without a sound, and no case.
2. Ten minutes later, by the lake's own limit, Sigint opens an alert at its next look, Dispatch a case, and the phone rings.
3. The person accepts it in Conn, and does each of its steps in time. Nothing pages again.
4. Shutting the door is a page without a sound, and the case closes.

It runs inside the simulation, on its clock: every time here is simulated. Exit 0 when every step passed.
"""

from __future__ import annotations

import sys
import time
from datetime import datetime
from typing import Any

from inside import DISPATCH, MINUTE, SIGINT, WORK, act, cases, do_step, get, pages, quiet, ready, step, tell, until

DOOR = "binary_sensor.front_door"
LIMIT, LOOKS = 10 * MINUTE, 5 * MINUTE  # sigint/assets.yaml's on_delay, and compose.yaml's --every
SLACK = 2 * MINUTE  # for the messages between the pieces, on a clock where a real second is many


def since(at: float, page: dict[str, Any]) -> float:
    return datetime.fromisoformat(page["at"]).timestamp() - at


def main() -> int:
    asset = "lake-front-door"
    ready()
    step("Sigint knows the front door is shut; nothing has paged")

    opened = tell(DOOR, state="on")
    first = until("the page that it opened", lambda: next(iter(pages()), None), 2 * MINUTE)
    assert first["title"] == "Front Door opened" and quiet(first), first
    step(f"the door opened: '{first['title']}', without a sound, {since(opened, first):.0f} s later")

    page = until(
        "the page that it was left open", lambda: next((p for p in pages() if not quiet(p)), None), LIMIT + LOOKS + SLACK
    )
    waited = since(opened, page)
    assert waited >= LIMIT, f"it rang after {waited:.0f} s, before the limit of {LIMIT:.0f} s"
    [case] = cases()
    link = page["data"]["url"]
    assert link.endswith(f"/m/#/case/{case['id']}"), link  # at whatever address the lake's config gives Conn
    step(f"left open: the phone rang after {waited / MINUTE:.1f} min with '{page['title']}', about case {case['id']}")

    until("Conn taking the accept", lambda: act("accept_case", case["id"]), SLACK)
    heard = lambda: [e.get("label") for e in get(f"{SIGINT}/ops/events", asset=asset)] == ["true"]  # noqa: E731
    until("Sigint hearing that the alarm was real", heard, SLACK)
    step("accepted in Conn, and Sigint marked the alarm as real")
    have = len(pages())
    for wanted in ("Look at the cameras", "If nobody is there"):
        done = until(f"the step '{wanted}'", lambda: do_step(case["id"], 3 * MINUTE), 5 * MINUTE)
        assert done.startswith(wanted), done
        step(f"did the step '{done}'")
    time.sleep(12 * MINUTE)  # past the 5 minutes after which an unanswered page is sent again, and a step's 10
    assert len(pages()) == have, f"it paged again after it was accepted: {pages()[have:]}"
    step("12 minutes on, nothing has paged again")

    shut = tell(DOOR, state="off")
    closed = until(
        "the case to close",
        lambda: (c := get(f"{DISPATCH}/cases/{case['id']}", WORK))["state"] != "open" and c,
        LOOKS + SLACK,
    )
    step(f"the door shut: the case is {closed['state']} ({closed.get('outcome')}) within {(time.time() - shut) / MINUTE:.1f} min")

    time.sleep(LOOKS)
    got = [(p["title"], quiet(p)) for p in pages()]
    assert got == [("Front Door opened", True), (page["title"], False), ("Front Door closed", True)], got
    assert len(cases()) == 1, cases()
    step("three pages in all, one of them with a sound, and one case")
    return 0


if __name__ == "__main__":
    sys.exit(main())
