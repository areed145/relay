"""The terminal console, on a node played by an httpx transport."""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from conftest import Server, eventually, standalone_config
from textual import events
from textual.widgets import DataTable, Input, Static

from relay import Registry
from relay import console as C
from relay.cli import main
from relay.console import Node, Unreachable
from relay.tui import LISTS, MOVED, TABS, Help, RelayConsole

NOW = datetime.now(UTC)
UP = {"nats": {"connected": True}}


def iso(minutes_ago: float = 0) -> str:
    return (NOW - timedelta(minutes=minutes_ago)).isoformat()


def message(n: int, subject: str = "ha.lake.state.changed", correlation: str | None = None, **data: Any) -> dict[str, Any]:
    domain, _, kind, event = subject.split(".")
    return {
        "id": f"01M{n:03d}", "subject": subject, "kind": f"{domain}.{kind}.{event}", "schema": 1, "time": iso(10 - n / 100),
        "source": {"service": "lake-ha", "site": "lake"}, "entities": ["ent_1"], "correlation": correlation, "causation": None,
        "data": data or {"entity_id": "sensor.kitchen", "new_state": {"state": str(n)}},
    }  # fmt: skip


SOURCE = {"site": "lake", "source": "lake-ha", "status": "offline", "since": iso(5), "last_seen": iso(5), "interval_s": 30.0,
          "reason": "refused"}  # fmt: skip
VALUE = {"value": "61.2", "quality": "good", "source": "lake-ha", "time": iso(), "age_s": 4.0, "expires": iso(-60)}
STORED = [message(n) for n in range(1, 41)]
LIVE = message(50, "sigint.lake.alert.opened", correlation="01M007", title="Kitchen is cold")
API: dict[str, Any] = {
    "/api/info": {"deployment": "home", "site": "lake", "role": "hub", "sites": ["lake", "hewie"], "domains": ["ha", "sigint"],
                  "registry_mode": "strict", "kinds": 2, "nats": {"servers": [], "connected": True}, "uptime_s": 7300,
                  "rate_per_s": 0.4, "version": "0.1.0", "bridges": []},
    "/api/projects": [{"name": "home", "sites": ["lake", "hewie"], "exercise": False, "own": True, "open": 2, "urgent": 1}],
    "/api/traffic": {"rate_per_s": 0.4, "publishers": [
        {"source": "lake-ha@lake", "kind": "ha.state.changed", "count": 40, "rejected": 1, "last": iso()}]},
    "/api/traffic/history": {"step_s": 60, "until": iso(), "minutes": 60, "counted": 60, "sources": [
        {"source": "lake-ha@lake", "per_s": [0.4] * 60}]},
    "/api/sites": [{"site": "hewie", "status": "quiet", "since": iso(3), "last_seen": iso(3), "interval_s": 20.0, "grace": 2,
                    "reason": "no heartbeat for 180s"}],
    "/api/sources": [SOURCE],
    "/api/deadletters": [{"seq": 3, "subject": "ha.lake.state.changed", "reason": "no entity_id", "consumer": "guard",
                          "site": "lake", "id": "01M001", "time": iso(30), "body": "{not json"}],
    "/api/streams": [{"name": "SITE_LAKE", "exists": True, "plan": "captures ha.lake.*.*", "messages": 40, "bytes": 12345,
                      "first_seq": 1, "last_seq": 40, "consumers": 0,
                      "sources": [{"name": "SITE_HEWIE", "lag": 7, "active_s": 2.0}]},
                     {"name": "RELAY_HA", "exists": False, "plan": "sources SITE_LAKE"}],
    "/api/consumers": [{"stream": "RELAY_HA", "name": "dispatch", "filter": None, "pending": 500, "ack_pending": 0,
                        "redelivered": 0, "waiting": 1, "delivered_seq": None}],
    "/api/kinds": [{"kind": "ha.state.changed", "description": "A thing changed", "latest": 1,
                    "versions": {"1": {"type": "object"}}},
                   {"kind": "sigint.alert.opened", "description": "", "latest": 2, "versions": {"1": {}, "2": {}}}],
    "/api/state": [{"site": "lake", "entity": "ent_1", "refs": ["sensor.kitchen"], "components": {"temperature": VALUE},
                    "stale": {}},
                   {"site": "lake", "entity": "ent_2", "refs": [], "components": {}, "stale": {"state": VALUE | {"why": "old"}}}],
}  # fmt: skip


def node(asked: list[httpx.Request] | None = None, token: str = "t") -> Node:
    def answer(request: httpx.Request) -> httpx.Response:
        if asked is not None:
            asked.append(request)
        if request.headers.get("authorization") != "Bearer t":
            return httpx.Response(401, json={"detail": "a valid bearer token is required"})
        path, q = request.url.path, request.url.params
        if path == "/api/messages":
            corr = q.get("correlation")
            return httpx.Response(200, json=[m for m in STORED if not corr or m["id"] == corr])
        if path == "/api/tail":  # the same message twice, as a broker may deliver it
            return httpx.Response(200, text=": connected\n\n" + f"data: {json.dumps(LIVE)}\n\n" * 2)
        return httpx.Response(200, json=API[path])

    return Node("http://relay", token, httpx.MockTransport(answer))


def shown(app: RelayConsole, selector: str) -> str:
    """The text a Static holds, as drawn 100 columns wide."""
    from rich.console import Console

    con = Console(width=100)
    with con.capture() as got:
        con.print(app.screen_stack[0].query_one(selector, Static).content)
    return got.get()


async def test_home_says_what_needs_a_person() -> None:
    app = RelayConsole(node(), splash=False)
    async with app.run_test(size=(120, 50)) as p:
        await eventually(lambda: app.home is not None and "5 things to look at" in shown(app, "#status"))
        home = shown(app, "#home-view")
        for words in ("site hewie is quiet", "lake-ha@lake is offline: refused", "RELAY_HA doesn't exist", "1 dead letter in",
                      "dispatch is 500 messages behind", "up 2 h", "Messages per second by source",
                      "Who this node hears", "no heartbeat for 180s"):  # fmt: skip
            assert words in home, words

        def painted() -> list[str]:
            return ["".join(s.text for s in strip) for strip in app.screen._compositor.render_strips()]

        await eventually(lambda: "keys" in painted()[-1])  # the footer is drawn a moment after the rest
        lines = painted()
        assert "2 messages" not in lines[-1]  # the number is on the tab
        row = next(i for i, line in enumerate(lines) if "1 dead letter in" in line)
        assert row < 10  # the news is at the top, with no banner over it
        app.filters["delivery"] = "no such stream"
        await p.click(offset=(lines[row].index("dead letter"), row))
        await p.pause(0.2)
        assert app.tab == "delivery" and app._visible("delivery")  # the filter that hid them is gone
        await p.press("right_square_bracket", "right_square_bracket")
        assert app.tab == "home"


@pytest.mark.parametrize("size", [(140, 45), (48, 34)])
async def test_every_tab_draws_its_rows_and_the_first_in_full(size: tuple[int, int]) -> None:
    app = RelayConsole(node(), splash=False)
    async with app.run_test(size=size) as p:
        for i, tab in enumerate(LISTS, 2):
            await p.press(str(i))
            await p.pause(1.2 if tab == "messages" else 0.2)
            assert app.tab == tab
            table = app.query_one(f"#{tab}-rows", DataTable)
            assert table.row_count == len(app.rows[tab]) > 0, tab
            spec = LISTS[tab]
            says = [dict(zip(spec.columns, spec.cells(row), strict=True)) for row in app.rows[tab]]
            columns = [c for c in (spec.narrow if size[0] < 70 else spec.columns) if any(str(row[c]).strip() for row in says)]
            assert [str(c.label) for c in table.ordered_columns] == columns, tab
            assert len(shown(app, f"#{tab}-detail")) > 40, tab


async def test_delivery_lists_what_fails_first() -> None:
    fine = {"stream": "SITE_LAKE", "name": "guard", "filter": None, "pending": 3, "ack_pending": 0, "redelivered": 0,
            "waiting": 1, "delivered_seq": 40}  # fmt: skip
    fails = fine | {"name": "broken", "pending": 0, "ack_pending": 20, "redelivered": 20}
    busy = fine | {"name": "busy", "pending": 0, "ack_pending": 2}
    old = API["/api/deadletters"][0] | {"seq": 2, "time": iso(3000), "reason": "long ago"}
    late = API["/api/streams"][0] | {"name": "RELAY_LATE", "sources": [{"name": "SITE_HEWIE", "lag": 900, "active_s": 2.0}]}
    rows = C.delivery([*API["/api/streams"], late], [fine, busy, fails, *API["/api/consumers"]], [*API["/api/deadletters"], old])
    assert [(r["what"], r.get("name") or r["reason"]) for r in rows] == [
        ("stream", "RELAY_HA"), ("consumer", "broken"), ("consumer", "dispatch"),
        ("stream", "RELAY_LATE"), ("dead letter", "no entity_id"),
        ("consumer", "guard"), ("consumer", "busy"), ("stream", "SITE_LAKE"), ("dead letter", "long ago"),
    ]  # fmt: skip
    assert [str(C.delivery_cells(r)[2]) for r in rows] == [
        "missing", "20 sent again", "500 behind", "900 behind", "no entity_id",
        "3 behind", "2 not acknowledged yet", "7 behind", "long ago",
    ]  # fmt: skip
    assert [r["name"] for r in rows if "behind" in C.delivery_text(r)] == ["dispatch", "RELAY_LATE", "guard", "SITE_LAKE"]
    assert "Traceback" in C.delivery_text(old | {"what": "dead letter", "reason": "x" * 90 + "Traceback"})


def test_a_message_the_consumer_never_handled_is_not_a_failing_consumer() -> None:
    c = API["/api/consumers"][0] | {"pending": 0, "ack_pending": 1, "redelivered": 3}
    assert str(C.consumer_state(c)) == "1 sent again, 2 given up on"
    assert [str(t) for _, t in C.attention(UP, [], [], [], [], [c])] == [
        "consumer dispatch is failing: 1 message was sent to it again", "consumer dispatch never handled 2 messages"]  # fmt: skip
    c["ack_pending"] = 0
    assert [str(t) for _, t in C.attention(UP, [], [], [], [], [c])] == ["consumer dispatch never handled 3 messages"]


def test_home_says_when_a_consumer_fails() -> None:
    c = API["/api/consumers"][0] | {"pending": 0, "ack_pending": 20, "redelivered": 20}
    assert [str(t) for _, t in C.attention(UP, [], [], [], [], [c])] == [
        "consumer dispatch is failing: 20 messages were sent to it again"]  # fmt: skip


def test_a_kind_says_who_publishes_it_and_a_rejected_one_comes_first() -> None:
    sent = {"source": "a@lake", "kind": "sigint.alert.opened", "count": 2, "rejected": 0, "last": iso(9)}
    odd = {"source": "b@lake", "kind": "odd.thing.done", "count": 1, "rejected": 1, "last": iso(1)}
    rows = C.kinds(API["/api/kinds"], {"publishers": [sent, odd, sent | {"source": "c@hewie", "count": 5, "last": iso(4)}]})
    assert [(r["kind"], r["latest"], r["messages"], r["rejected"]) for r in rows] == [
        ("odd.thing.done", None, 1, 1), ("sigint.alert.opened", 2, 7, 0), ("ha.state.changed", 1, 0, 0),
    ]  # fmt: skip
    assert rows[2]["last"] is None and rows[1]["last"] == iso(4) and len(rows[1]["publishers"]) == 2


@pytest.mark.parametrize("old", list(MOVED))
async def test_an_old_tab_opens_the_one_that_has_its_rows_now(old: str) -> None:
    app = RelayConsole(node(), tab=old, splash=False)
    async with app.run_test(size=(120, 40)) as p:
        await p.pause(0.3)
        assert app.tab == MOVED[old] in TABS


@pytest.mark.parametrize("tab", [t for t in TABS if t != "home"])
async def test_names_are_whole_when_a_tab_is_painted_as_soon_as_it_is_drawn(tab: str) -> None:
    app = RelayConsole(node(), splash=False, tab=tab)
    async with app.run_test(size=(200, 45)) as p:
        t = app.query_one(f"#{tab}-rows", DataTable)
        for _ in range(100):
            await p.pause(0.05)
            if t.row_count:
                break

        def painted() -> list[str]:
            return [t.render_line(y).text.rstrip() for y in range(t.row_count + 1)]

        app._draw(tab)
        first = painted()
        await p.pause(0.5)
        assert first == painted()
        for row, line in zip(t.ordered_rows, painted()[1:], strict=True):
            assert all(str(cell).strip() in line for cell in t.get_row(row.key)), line
        assert t.row_count


async def test_a_draw_or_a_reading_due_while_the_console_closes_does_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    """The widgets go before the timers do, and both looked for them once more."""
    app = RelayConsole(node([]), tab="messages", splash=False)
    async with app.run_test(size=(120, 40)) as p:
        await p.pause(1.3)
        with monkeypatch.context() as closing:
            closing.setattr(app, "_running", False)
            await app.query_one("#tabs").remove()
            app.fresh = True
            app._draw_live()  # both raised NoMatches
            await app.poll().wait()


async def test_messages_follow_hold_the_selection_and_filter() -> None:
    asked: list[httpx.Request] = []
    app = RelayConsole(node(asked), tab="messages", splash=False)
    async with app.run_test(size=(120, 40)) as p:
        await p.pause(1.3)
        assert [m["id"] for m in app.rows["messages"]][:2] == ["01M050", "01M040"]  # newest first, the live one once
        assert "Kitchen is cold" in shown(app, "#messages-detail")
        await p.press("down", "down")
        assert app.shown["messages"][0] == "01M039"
        app.live["01M060"] = message(60)
        app.fresh = True
        await p.pause(1.1)
        assert app.rows["messages"][0]["id"] == "01M060" and app.shown["messages"][0] == "01M039"
        await p.press("space")
        app.live["01M061"] = message(61)
        app.fresh = True
        await p.pause(1.1)
        assert app.rows["messages"][0]["id"] == "01M060"  # paused
        await p.press("slash", *"sigint", "full_stop", "greater_than_sign", "enter")
        await p.pause(0.2)
        assert [q for r in asked if (q := r.url.params.get("subject"))][-1] == "sigint.>"
        assert not app.query_one("#filter", Input).has_class("open")
        await p.press("escape")
        await p.pause(1.2)
        await p.press("up", "up", "up", "c")
        await p.pause(0.3)
        assert app.correlation == "01M007"
        assert "01M007" in {r.url.params.get("correlation") for r in asked}


async def test_terminal_commands_in_other_peoples_text_do_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    odd = "P\x1b[2J\x1b]52;c;aGk=\x07ump\x9b\n\tok"
    monkeypatch.setitem(LIVE["data"], "title", odd)
    monkeypatch.setitem(API["/api/sources"][0], "reason", odd)
    n, says = node(), "P[2J]52;c;aGk=ump\n\tok"
    assert (await n.get("/api/sources"))[0]["reason"] == says
    assert [m["data"]["title"] async for m in n.tail(">") if m] == [says, says]
    await n.close()


async def test_other_tabs_filter_by_words_and_help_closes_on_any_key() -> None:
    app = RelayConsole(node(), tab="kinds", splash=False)
    async with app.run_test(size=(120, 40)) as p:
        await p.pause(0.3)
        await p.press("slash", *"alert", "enter")
        assert app.query_one("#kinds-rows", DataTable).row_count == 1
        await p.press("slash", *"zzz", "enter")
        assert "nothing matches" in shown(app, "#kinds-detail")
        await p.press("escape", "question_mark")
        assert app.query_one("#kinds-rows", DataTable).row_count == 2 and isinstance(app.screen, Help)
        await p.press("x")
        assert not isinstance(app.screen, Help)
        await p.press("question_mark")
        for _ in range(2):  # the second is waiting behind the one that closes it
            app.post_message(events.Key("x", None))
        await p.pause(0.2)
        assert len(app.screen_stack) == 1
        await p.click("#--content-tab-delivery")
        await p.pause(0.2)
        assert app.focused is app.query_one("#delivery-rows")


@pytest.mark.parametrize("tab", list(LISTS))
async def test_brackets_in_other_peoples_text_are_only_text(tab: str, monkeypatch: pytest.MonkeyPatch) -> None:
    odd = "no route [/dev/ttyUSB0] [red]"

    def bracket(v: Any) -> Any:
        if isinstance(v, dict):
            return {k: bracket(x) for k, x in v.items()}
        if isinstance(v, list):
            return [bracket(x) for x in v]
        return v + odd if isinstance(v, str) and v[:2] != "20" else v  # not the times

    if tab == "messages":
        monkeypatch.setitem(globals(), "LIVE", bracket(LIVE))
    else:
        for path in LISTS[tab].paths:
            monkeypatch.setitem(API, path, bracket(API[path]))
    app = RelayConsole(node(), tab=tab, splash=False)
    async with app.run_test(size=(120, 40)) as p:
        await p.pause(1.2 if tab == "messages" else 0.2)
        assert "[/dev/ttyUSB0] [red]" in shown(app, f"#{tab}-detail").replace("\n", " ")


async def test_a_paused_console_keeps_only_so_many() -> None:
    app = RelayConsole(node(), tab="messages", splash=False)
    async with app.run_test(size=(120, 40)) as p:
        await p.pause(1.2)
        await p.press("space")
        app.live |= {m["id"]: m for m in (message(n) for n in range(1000, 3000))}
        app.fresh = True
        await p.pause(1.2)
        assert len(app.live) <= 541 and len(app.rows["messages"]) == 41


@pytest.mark.parametrize("reader", ["poll", "follow"])
async def test_a_reader_that_goes_on_after_the_console_closed_ends_quietly(reader: str) -> None:
    app = RelayConsole(node(), tab="messages", splash=False)
    async with app.run_test() as p:
        await p.pause(0.1)
    assert not app.screen_stack
    app.node = node()  # its answer was on the way
    await asyncio.wait_for(getattr(RelayConsole, reader).__wrapped__(app), 5)


async def test_a_refusal_is_on_the_status_line() -> None:
    app = RelayConsole(node(token="wrong"), splash=True)
    async with app.run_test() as p:
        await p.pause(0.3)
        assert "set RELAY_TOKEN" in shown(app, "#status")


def test_a_column_is_as_wide_as_the_longest_line_of_a_text() -> None:
    assert C.width(C.Text("no heartbeat\nfor 90s\nor so")) == 12 and C.width(C.Text("")) == 0
    assert C.width(C.Text("温度")) == 4  # two cells each


def test_words_for_sizes_and_times() -> None:
    assert [C.span(s) for s in (5, 90, 7200, 90000, 200000)] == ["5 s", "1 min", "2 h", "25 h", "2 d"]
    assert [C.size(n) for n in (0, 999, 1500, 2.5e9)] == ["0 B", "999 B", "1.5 KB", "2.5 GB"]
    assert C.ago(None) == "never" and C.gist({"data": [1, 2]}) == "[1, 2]"


def test_an_unknown_tab_is_refused(capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["--tab", "nope"]) == 2
    assert all(t in capsys.readouterr().err.replace("\n", " ") for t in TABS[:1])


async def test_home_says_that_nats_is_away(monkeypatch: pytest.MonkeyPatch) -> None:
    app = RelayConsole(node(), splash=False)
    get = app.node.get
    async with app.run_test(size=(120, 50)) as p:
        await p.pause(0.3)

        async def away(path: str, **params: Any) -> Any:  # as a node does: it answers for itself, and fails for the rest
            if path == "/api/info":
                return await get(path) | {"nats": {"servers": [], "connected": False}}
            if path != "/api/traffic":
                raise Unreachable("500: Internal Server Error")
            return await get(path)

        monkeypatch.setattr(app.node, "get", away)
        await p.press("r")
        await p.pause(0.3)
        home = shown(app, "#home-view")
        assert "not connected to NATS: no message moves here" in home and "RELAY_HA" not in home
        assert "1 thing to look at" in shown(app, "#status")


async def test_home_says_so_when_a_real_broker_stops(nats_server: Server, registry: Registry) -> None:
    from relay.app import Runtime, create_app
    from relay.service import RelayService

    cfg = standalone_config(nats_server.url)
    rt = Runtime(cfg, RelayService(cfg, registry))
    await rt.start()
    app = RelayConsole(Node("http://relay", None, httpx.ASGITransport(create_app(cfg, rt, start=False))), splash=False)
    try:
        async with app.run_test(size=(120, 50)) as p:
            await eventually(lambda: app.home is not None)
            assert "not connected" not in shown(app, "#home-view")
            nats_server.stop()
            await eventually(lambda: not rt.service.relay.connected)
            await p.press("r")
            await eventually(lambda: "not connected to NATS: no message moves here" in shown(app, "#home-view"))
    finally:
        nats_server.start()  # so that the node can stop as it should
        await rt.stop()
