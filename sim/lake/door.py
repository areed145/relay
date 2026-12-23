"""One alarm through the lake's own files: the front door is left open.

1. Opening it is one page without a sound, and no case.
2. Ten minutes later, by the lake's own limit, Sigint opens an alert at its next look, Dispatch a case, and the phone rings.
3. The person accepts it in Conn. Nothing pages again.
4. Shutting the door is a page without a sound, and the case closes.

It runs inside the simulation, on its clock: every time here is simulated. Exit 0 when every step passed.
"""

from __future__ import annotations

import os
import sys
import time
from collections.abc import Callable
from datetime import datetime
from typing import Any

import httpx

MINUTE = 60.0
DOOR = "binary_sensor.front_door"
LIMIT, LOOKS = 10 * MINUTE, 5 * MINUTE  # sigint/assets.yaml's on_delay, and compose.yaml's --every
SLACK = 2 * MINUTE  # for the messages between the pieces, on a clock where a real second is many


def key(name: str) -> dict[str, str]:
    return {"authorization": f"Bearer {os.environ[name]}"}


HTTP = httpx.Client(timeout=30)
HOUSE, HA = "http://homeassistant:8123", key("LAKE_HA_TOKEN")
DISPATCH, WORK = "http://dispatch:8100", key("DISPATCH_TOKEN")
CONN, SCREEN = "http://conn:8110/api", key("CONN_TOKEN")
SIGINT = "http://sigint:8000"


def get(url: str, headers: dict[str, str] | None = None, **params: Any) -> Any:
    r = HTTP.get(url, headers=headers or {}, params=params)
    r.raise_for_status()
    return r.json()


def until(what: str, check: Callable[[], Any], within: float) -> Any:
    end, why = time.monotonic() + within, ""
    while time.monotonic() < end:
        try:
            if got := check():
                return got
        except (httpx.HTTPError, KeyError, ValueError) as e:
            why = f" (last: {type(e).__name__}: {e})"
        time.sleep(5)
    raise SystemExit(
        f"  ✗ {what} didn't happen within {within / MINUTE:.0f} minutes{why}; the phone got {[p['title'] for p in pages()]}"
    )


def step(text: str) -> None:
    print(f"  ✓ {time.strftime('%H:%M:%S')}  {text}", flush=True)


def pages() -> list[dict[str, Any]]:
    got: list[dict[str, Any]] = get(f"{HOUSE}/sim/pages", HA)
    return got


def quiet(page: dict[str, Any]) -> bool:
    return bool((page.get("data") or {}).get("push", {}).get("interruption-level") == "passive")


def door(state: str) -> float:
    r = HTTP.post(f"{HOUSE}/sim/set", headers=HA, json={"entity_id": DOOR, "state": state})
    r.raise_for_status()
    return datetime.fromisoformat(r.json()["at"]).timestamp()


def cases() -> list[dict[str, Any]]:
    got: list[dict[str, Any]] = get(f"{DISPATCH}/cases", WORK)
    return got


def since(at: float, page: dict[str, Any]) -> float:
    return datetime.fromisoformat(page["at"]).timestamp() - at


def main() -> int:
    asset = "lake-front-door"
    until("Sigint watching the front door", lambda: get(f"{SIGINT}/ops/assets/{asset}").get("holding"), 90 * MINUTE)
    until("Conn", lambda: get(f"{CONN}/overview", SCREEN), 10 * MINUTE)
    assert not pages() and not cases(), f"something paged before anything happened: {pages()} {cases()}"
    step("Sigint knows the front door is shut; nothing has paged")

    opened = door("on")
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
    assert link == f"http://lake-nuc:8110/m/#/case/{case['id']}", link
    step(f"left open: the phone rang after {waited / MINUTE:.1f} min with '{page['title']}', about case {case['id']}")

    r = HTTP.post(f"{CONN}/act", headers=SCREEN, json={"action": "accept_case", "target": case["id"], "viewer": "adam"})
    r.raise_for_status()
    heard = lambda: [e.get("label") for e in get(f"{SIGINT}/ops/events", asset=asset)] == ["true"]  # noqa: E731
    until("Sigint hearing that the alarm was real", heard, SLACK)
    step("accepted in Conn, and Sigint marked the alarm as real")
    have = len(pages())
    time.sleep(12 * MINUTE)  # past the 5 minutes after which an unanswered page is sent again
    assert len(pages()) == have, f"it paged again after it was accepted: {pages()[have:]}"
    step("12 minutes on, nothing has paged again")

    shut = door("off")
    done = until(
        "the case to close",
        lambda: (c := get(f"{DISPATCH}/cases/{case['id']}", WORK))["state"] != "open" and c,
        LOOKS + SLACK,
    )
    step(f"the door shut: the case is {done['state']} ({done.get('outcome')}) within {(time.time() - shut) / MINUTE:.1f} min")

    time.sleep(LOOKS)
    got = [(p["title"], quiet(p)) for p in pages()]
    assert got == [("Front Door opened", True), (page["title"], False), ("Front Door closed", True)], got
    assert len(cases()) == 1, cases()
    step("three pages in all, one of them with a sound, and one case")
    return 0


if __name__ == "__main__":
    sys.exit(main())
