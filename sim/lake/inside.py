"""What a script inside the simulation uses: the pieces' addresses, the phone, and waiting on the simulated clock."""

from __future__ import annotations

import os
import time
from collections.abc import Callable
from datetime import datetime
from typing import Any

import httpx

MINUTE = 60.0


def key(name: str) -> dict[str, str]:
    return {"authorization": f"Bearer {os.environ[name]}"}


HTTP = httpx.Client(timeout=30)
HOUSE, HA = "http://homeassistant:8123", key("LAKE_HA_TOKEN")
DISPATCH, WORK = "http://dispatch:8100", key("DISPATCH_TOKEN")
CONN, SCREEN = "http://conn:8110/api", key("CONN_TOKEN")
SIGINT = "http://sigint:8000"
PIECES = {"Lattice": "http://lattice:8095", "Relay": "http://relay:8096", "Sigint": SIGINT, "Dispatch": DISPATCH,
          "Conn": "http://conn:8110"}  # fmt: skip


def get(url: str, headers: dict[str, str] | None = None, **params: Any) -> Any:
    r = HTTP.get(url, headers=headers or {}, params=params)
    r.raise_for_status()
    return r.json()


def answers(piece: str) -> bool:
    try:
        return HTTP.get(f"{PIECES[piece]}/healthz").status_code == 200
    except httpx.HTTPError:
        return False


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


def _sent() -> list[dict[str, Any]]:
    got: list[dict[str, Any]] = get(f"{HOUSE}/sim/pages", HA)
    return got


def _takes_back(sent: dict[str, Any]) -> bool:
    return bool(sent.get("message") == "clear_notification")  # Home Assistant's word for it; it has a tag and no title


def pages() -> list[dict[str, Any]]:
    """What the phone showed, also what was taken off it since."""
    return [p for p in _sent() if not _takes_back(p)]


def taken_back() -> list[dict[str, Any]]:
    """Each time a page was taken off the phone, by its ``data.tag``: the case it was about."""
    return [p for p in _sent() if _takes_back(p)]


def quiet(page: dict[str, Any]) -> bool:
    return bool((page.get("data") or {}).get("push", {}).get("interruption-level") == "passive")


def tell(entity_id: str, **what: Any) -> float:
    """Change something in the house (``house.py``); returns when."""
    r = HTTP.post(f"{HOUSE}/sim/set", headers=HA, json={"entity_id": entity_id, **what})
    r.raise_for_status()
    return datetime.fromisoformat(r.json()["at"]).timestamp()


def break_house(how: str) -> float:
    r = HTTP.post(f"{HOUSE}/sim/break", headers=HA, json={"how": how})
    r.raise_for_status()
    return datetime.fromisoformat(r.json()["at"]).timestamp()


TAKEN = {"accept_case": "accepted", "decline_case": "declined"}
UNANSWERED: set[str] = set()  # cases whose answer Conn heard nothing back about


def act(action: str, case_id: str, **fields: Any) -> bool:
    """What a person does in Conn. Conn waits 3 simulated seconds for Dispatch, which is 75 ms at 40 times speed, so it can say
    that Dispatch did not answer when Dispatch did take it, and a second try is then refused. Like a person, look at the case
    before calling that a failure. Any other error is one."""
    body = {"action": action, "target": case_id, "viewer": "adam", "fields": fields}
    try:
        HTTP.post(f"{CONN}/act", headers=SCREEN, json=body).raise_for_status()
    except httpx.HTTPError as e:
        if not isinstance(e, httpx.HTTPStatusError) or "did not answer" in e.response.text:
            UNANSWERED.add(case_id)
        if case_id not in UNANSWERED or get(f"{DISPATCH}/cases/{case_id}", WORK).get("triage") != TAKEN[action]:
            raise
        print(f"    Conn heard nothing back about {action}, and Dispatch had taken it", flush=True)
    return True


def do_step(case_id: str, takes: float) -> str | None:
    """What a person does next on a case they accepted: the step that has been open for ``takes``, whose title this returns. The
    last step only waits for the alarm to clear, and the case closes once it is done, so they leave that one open."""
    case = get(f"{DISPATCH}/cases/{case_id}", WORK)
    last = case["steps"][-1]["name"]
    for task in case["tasks"]:
        opened = datetime.fromisoformat(task["created"]).timestamp()
        if task["state"] in ("ready", "claimed") and task["step"] != last and time.time() >= opened + takes:
            asks = task.get("decision")  # the step can't be done until they say which of its options they chose
            fields = {"decision": {"decided": asks["options"][0]}} if asks else {}
            body = {"action": "complete_task", "target": task["id"], "viewer": "adam", "fields": fields}
            HTTP.post(f"{CONN}/act", headers=SCREEN, json=body).raise_for_status()
            return str(task["title"])
    return None


def cases() -> list[dict[str, Any]]:
    got: list[dict[str, Any]] = get(f"{DISPATCH}/cases", WORK, limit=500)
    return got


def ready() -> None:
    watching = lambda: get(f"{SIGINT}/ops/assets/lake-front-door").get("holding")  # noqa: E731
    until("Sigint watching the front door", watching, 90 * MINUTE)
    until("Conn", lambda: get(f"{CONN}/overview", SCREEN), 10 * MINUTE)
    assert not pages() and not cases(), f"something paged before anything happened: {pages()} {cases()}"
