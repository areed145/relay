"""The notify bridge's channels: what each service is sent, and which of a person's ways a page goes."""

from __future__ import annotations

import asyncio
import json
import logging
import smtplib
import socketserver
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import httpx
import pytest
from conftest import Server, eventually, standalone_config
from test_notify import page

from relay import Reject
from relay.bridges import channels
from relay.bridges.channels import Email, Page, Undelivered, sequence
from relay.bridges.notify import NotifyBridge
from relay.config import BridgeConfig
from relay.registry import Registry
from relay.service import RelayService

HOOK = "https://flow.example/hook?sig=s3cret"
CHANNELS: dict[str, Any] = {
    "ntfy": {"type": "ntfy", "url": "http://ntfy.field/", "token": "tk_1"},
    "teams": {"type": "teams", "webhooks": {"shift": HOOK}},
    "email": {"type": "email", "host": "smtp.field", "from": "Ops OS <ops@field.example>"},
}


class Far:
    """The services at the other end: what each got, and which are down."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.http: list[tuple[str, str, Any]] = []
        self.mail: list[Any] = []
        self.down: set[str] = set()

        def deliver(channel: Email, msg: Any) -> None:
            if "email" in self.down:
                raise smtplib.SMTPAuthenticationError(535, b"no")
            self.mail.append(msg)

        monkeypatch.setattr(Email, "_deliver", deliver)

    def handle(self, req: httpx.Request) -> httpx.Response:
        if req.url.host in self.down:
            return httpx.Response(503)
        assert req.headers.get("authorization") == ("Bearer tk_1" if req.url.host == "ntfy.field" else None)
        self.http.append((req.method, str(req.url), json.loads(req.content or b"null")))
        return httpx.Response(202)

    def bridge(self, people: dict[str, Any], given: dict[str, Any] = CHANNELS, **spec: Any) -> NotifyBridge:
        config = {
            "name": "pager",
            "type": "notify",
            "channels": given,
            "people": people,
            "links": {"case": "http://conn/m/#/case/{case_id}"},
            "routes": [{"match": "work.*.page.*", "page": True}],
        }
        client = httpx.AsyncClient(transport=httpx.MockTransport(self.handle))
        b = NotifyBridge(None, BridgeConfig.model_validate(config | spec), client=client)  # type: ignore[arg-type]

        async def nothing_later(env: Any) -> list[Any]:
            return []

        b._after = nothing_later  # type: ignore[method-assign]
        return b


@pytest.fixture
def far(monkeypatch: pytest.MonkeyPatch) -> Far:
    return Far(monkeypatch)


async def test_ntfy_replaces_quiets_and_takes_away(far: Far) -> None:
    b = far.bridge({"jo": {"ntfy": "northfield-jo"}})
    await b.handle(page(to=["jo"], priority="urgent"))
    await b.handle(page("updated", to=["jo"]))
    await b.handle(page("cleared", to=["jo"], withdraw=True))
    (_, url, first), (_, _, update), gone = far.http
    assert url == "http://ntfy.field/" and first == {
        "topic": "northfield-jo",
        "title": "Freezer warm",
        "message": "High at lake",
        "priority": 5,
        "sequence_id": "case_1",
        "click": "http://conn/m/#/case/case_1",
    }
    assert (update["priority"], update["sequence_id"]) == (2, "case_1")
    assert gone == ("DELETE", "http://ntfy.field/northfield-jo/case_1", None)


def test_a_tag_a_service_would_refuse_becomes_an_id_it_takes() -> None:
    assert sequence("case_1") == "case_1"
    assert sequence("a b/c") == sequence("a b/c") != sequence("a b/d")
    assert len(sequence("x" * 65)) == 32


async def test_teams_gets_an_adaptive_card_with_a_link_into_conn(far: Far) -> None:
    b = far.bridge({"jo": {"teams": "shift"}})
    await b.handle(page(to=["jo"], title="MW_04_PRESS *high*"))
    [(_, url, body)] = far.http
    card = body["attachments"][0]["content"]
    assert url == HOOK and body["attachments"][0]["contentType"] == "application/vnd.microsoft.card.adaptive"
    assert [x["inlines"][0]["text"] for x in card["body"]] == ["MW_04_PRESS *high*", "High at lake", "For jo"]
    assert card["actions"] == [{"type": "Action.OpenUrl", "title": "Open in Conn", "url": "http://conn/m/#/case/case_1"}]


async def test_where_nothing_can_be_replaced_an_update_is_left_out_but_the_end_is_told(far: Far) -> None:
    b = far.bridge({"jo": [{"teams": "shift"}, {"email": "jo@field.example"}]})
    await b.handle(page(to=["jo"]))
    await b.handle(page("updated", to=["jo"], title="Freezer warm, with 2 knock-on alarms"))
    await b.handle(page("cleared", to=["jo"], title="Cleared: Freezer warm"))
    await b.handle(page("cleared", to=["jo"], withdraw=True))
    assert len(far.http) == 2
    assert [m["Subject"] for m in far.mail] == ["Freezer warm", "Cleared: Freezer warm"]
    assert far.mail[0]["References"] == far.mail[1]["References"] == "<case_1@field.example>"  # one thread
    assert (far.mail[0]["Importance"], far.mail[1]["Importance"]) == ("high", "low")


async def test_an_email_is_safe_to_read_whatever_an_alarm_is_called(far: Far) -> None:
    channels = CHANNELS | {"email": CHANNELS["email"] | {"originator": "guid-1"}}
    b = far.bridge({"jo": {"email": "jo@field.example"}}, channels)
    await b.handle(page(to=["jo"], title="Hot </script><b>\nBcc: all@x", message="1 < 2"))
    [m] = far.mail
    assert m["Subject"] == "Hot </script><b> Bcc: all@x" and m["Bcc"] is None
    assert "http://conn/m/#/case/case_1" in m.get_body(("plain",)).get_content()
    body = m.get_body(("html",)).get_content()
    assert "<b>\nBcc" not in body and "1 &lt; 2" in body
    script = body.split('<script type="application/adaptivecard+json">')[1].split("</script>")[0]
    card = json.loads(script)
    assert card["originator"] == "guid-1" and card["version"] == "1.0" and card["body"][0]["text"].startswith("Hot </script>")
    await far.bridge({"jo": {"email": "jo@field.example"}}).handle(page(to=["jo"]))
    assert "adaptivecard" not in far.mail[1].as_string()  # Outlook drops a card nobody registered


async def test_a_way_for_when_the_others_failed(far: Far) -> None:
    b = far.bridge({"jo": [{"ntfy": "jo"}, {"email": "jo@field.example", "when": "failed"}]})
    await b.handle(page(to=["jo"]))
    assert len(far.http) == 1 and not far.mail
    far.down = {"ntfy.field"}
    env = page(to=["jo"], tag="case_2")
    with pytest.raises(Undelivered, match="ntfy answered 503"):
        await b.handle(env)
    assert len(far.mail) == 1  # at once, not after the retries
    with pytest.raises(Undelivered):
        await b.handle(env)
    assert len(far.mail) == 1
    far.down = set()
    await b.handle(env)  # ntfy is still tried: the email may not be seen
    assert len(far.http) == 2 and len(far.mail) == 1
    await b.handle(page("cleared", to=["jo"], tag="case_2"))  # the end goes wherever the page went
    await b.handle(page("cleared", to=["jo"]))
    assert len(far.http) == 4 and len(far.mail) == 2


async def test_a_quiet_page_about_no_case_is_a_page_of_its_own(far: Far) -> None:
    """Dispatch's note that a door opened: over as soon as it is sent, but nothing it follows."""
    b = far.bridge({"jo": [{"ntfy": "jo"}, {"email": "jo@field.example", "when": "failed"}]})
    door = {"to": ["jo"], "quiet": True, "final": True, "reason": "event", "priority": "normal"}
    await b.handle(page(tag="door_1", **door))
    await b.handle(page(tag="door_2", **door))
    assert [(x["priority"], x["sequence_id"]) for _, _, x in far.http] == [(2, "door_1"), (2, "door_2")]
    far.down = {"ntfy.field"}
    with pytest.raises(Undelivered):
        await b.handle(page(tag="door_3", **door))
    assert len(far.mail) == 1 and far.mail[0]["Importance"] == "low"


async def test_a_way_for_when_nobody_answered(far: Far) -> None:
    b = far.bridge({"jo": [{"ntfy": "jo"}, {"teams": "shift", "when": "unanswered"}]})
    await b.handle(page(to=["jo"]))
    await b.handle(page("updated", to=["jo"], reason="unanswered"))  # says more, and rings nowhere new
    assert not [u for _, u, _ in far.http if u == HOOK]
    await b.handle(page(to=["jo"], reason="unanswered"))
    assert len([u for _, u, _ in far.http if u == HOOK]) == 1
    await b.handle(page("cleared", to=["jo"], reason="cleared"))
    assert len([u for _, u, _ in far.http if u == HOOK]) == 2


async def test_a_channel_that_hangs_holds_up_nobody_else(far: Far, nats_server: Server) -> None:
    """A burst while two channels hang: every phone rings at once, and each page on them is tried once meanwhile."""
    cfg = standalone_config(nats_server.url)
    cfg.topology.domains["work"] = cfg.topology.domains["demo"]
    svc = RelayService(cfg, Registry(mode="open"))
    await svc.start(guard=False)
    b = far.bridge({"ann": [{"email": "ann@field.example"}, {"teams": "shift"}, {"ntfy": "ann"}], "jo": {"ntfy": "jo"}})
    b.relay = svc.relay
    hung: list[str] = []

    async def hang(p: Page, address: str) -> None:
        hung.append(p.tag)
        await asyncio.sleep(60)

    b.channels["email"].send = b.channels["teams"].send = hang  # type: ignore[method-assign]
    running = asyncio.create_task(b.run())
    try:
        await asyncio.sleep(0.5)
        for i in range(12):
            env = page(to=["ann", "jo"], tag=f"case_{i}")
            env.source = svc.relay.source
            await svc.relay.publish_envelope(env)
        await eventually(lambda: len(far.http) == 24, timeout=5)
        assert len(hung) == len(set(hung)) * 2 == 16  # eight at a time on each: the rest wait for room
    finally:
        running.cancel()
        await svc.stop()


async def test_a_slow_channel_is_waited_for(far: Far) -> None:
    b = far.bridge({"jo": [{"email": "jo@field.example"}, {"ntfy": "jo", "when": "failed"}]})
    send = b.channels["email"].send

    async def slow(p: Page, address: str) -> None:
        await asyncio.sleep(0.2)
        await send(p, address)

    b.channels["email"].send = slow  # type: ignore[method-assign]
    await asyncio.gather(*(b.handle(page(to=["jo"], tag=f"case_{i}")) for i in range(12)))
    assert len(far.mail) == 12 and not far.http


def slow_mail(monkeypatch: pytest.MonkeyPatch, greeting: float, answer: float) -> tuple[int, list[str]]:
    """A mail server that is slow to greet, or to say it has taken a mail."""
    monkeypatch.undo()  # the real ``_deliver``
    took: list[str] = []

    class Mail(socketserver.StreamRequestHandler):
        def handle(self) -> None:
            time.sleep(greeting)
            self.wfile.write(b"220 slow\r\n")
            while line := self.rfile.readline().strip():
                if line.upper() == b"DATA":
                    self.wfile.write(b"354 go on\r\n")
                    lines = iter(self.rfile.readline, b".\r\n")
                    took.append(next(x for x in lines if x.startswith(b"Subject")).decode())
                    list(lines)
                    time.sleep(answer)
                self.wfile.write(b"221 bye\r\n" if line.upper() == b"QUIT" else b"250 ok\r\n")

    class Server(socketserver.ThreadingTCPServer):
        allow_reuse_address, daemon_threads, request_queue_size = True, True, 64

    srv = Server(("127.0.0.1", 0), Mail)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return int(srv.server_address[1]), took


async def test_a_mail_server_slow_to_answer_gets_a_page_once(far: Far, monkeypatch: pytest.MonkeyPatch) -> None:
    port, took = slow_mail(monkeypatch, greeting=0, answer=1)
    monkeypatch.setattr(channels, "CONNECT_S", 0.2)
    email = CHANNELS["email"] | {"host": "127.0.0.1", "port": port, "security": "none"}
    await far.bridge({"jo": {"email": "jo@field.example"}}, {"email": email}).handle(page(to=["jo"]))
    assert len(took) == 1


async def test_a_mail_server_that_hangs_leaves_the_shared_threads_free(far: Far, monkeypatch: pytest.MonkeyPatch) -> None:
    port, _ = slow_mail(monkeypatch, greeting=3, answer=0)
    monkeypatch.setattr(channels, "CONNECT_S", 1.0)
    asyncio.get_running_loop().set_default_executor(ThreadPoolExecutor(1))
    email = CHANNELS["email"] | {"host": "127.0.0.1", "port": port, "security": "none"}
    b = far.bridge({"jo": {"email": "jo@field.example"}}, {"email": email})
    sending = [asyncio.create_task(b.handle(page(to=["jo"], tag=f"case_{i}"))) for i in range(8)]
    await asyncio.sleep(0.1)
    await asyncio.wait_for(asyncio.to_thread(lambda: None), 0.5)  # as a host name is looked up
    ended = await asyncio.gather(*sending, return_exceptions=True)
    assert all(isinstance(e, Undelivered) for e in ended)


async def test_two_people_on_one_address_get_one_page(far: Far) -> None:
    b = far.bridge({"ana": {"ntfy": "desk"}, "ben": {"ntfy": "desk"}})
    await b.handle(page(to=["ana", "ben"]))
    assert len(far.http) == 1


async def test_a_page_the_broker_sends_again_rings_once(far: Far) -> None:
    b = far.bridge({"jo": {"ntfy": "jo"}})
    env = page(to=["jo"])
    await b.handle(env)
    await b.handle(env)
    assert len(far.http) == 1


async def test_a_pager_that_isnt_told_the_tag_gets_no_updates(far: Far) -> None:
    sms = {"type": "webhook", "url": "http://far/sms", "body": {"number": "{address}", "text": "{title}"}}
    b = far.bridge({"jo": {"sms": "+1"}}, {"sms": sms})
    await b.handle(page(to=["jo"]))
    await b.handle(page("updated", to=["jo"]))
    assert len(far.http) == 1
    assert b.describe()["channels"][0]["can"] == {"quiet": False, "replace": False, "withdraw": False}


def test_a_short_target_is_checked_too(far: Far) -> None:
    teams = CHANNELS["teams"] | {"phones": {"jo": "https://flow.example/hook?sig=s3cret"}}
    with pytest.raises(ValueError, match="a name in webhooks") as e:
        far.bridge({}, {}, target=teams)
    assert "s3cret" not in str(e.value)
    with pytest.raises(ValueError, match="need channels"):
        far.bridge({"jo": {"ntfy": "jo"}}, {}, target={"type": "homeassistant"})


async def test_a_failure_says_which_channel_and_never_its_address(far: Far, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.INFO)
    b = far.bridge({"jo": [{"teams": "shift"}, {"email": "jo@field.example"}, {"ntfy": "jo"}]})
    await b.handle(page(to=["jo"]))
    far.down = {"flow.example", "email"}
    with pytest.raises(Undelivered) as e:
        await b.handle(page(to=["jo"], tag="case_2"))
    assert str(e.value) == "teams answered 503"
    teams, email, ntfy = (next(c for c in b.describe()["channels"] if c["name"] == n) for n in ("teams", "email", "ntfy"))
    assert teams["error"] == "teams answered 503" and teams["sent_at"] and teams["error_at"]
    assert email["error"] == "email didn't take it (SMTPAuthenticationError 535)"
    assert "error" not in ntfy and ntfy["can"] == {"quiet": True, "replace": True, "withdraw": True}
    assert "s3cret" not in caplog.text + str(e.value) + json.dumps(b.describe())


async def test_someone_on_no_channel_gets_everyones_or_is_a_dead_letter(far: Far) -> None:
    with pytest.raises(Reject, match="no phone for zoe: add it to the 'pager' bridge's people"):
        await far.bridge({}).handle(page(to=["zoe"]))
    await far.bridge({}, everyone=[{"ntfy": "control-room"}]).handle(page(to=["zoe"]))
    assert far.http[0][2]["topic"] == "control-room"


@pytest.mark.parametrize(
    ("people", "says"),
    [
        ({"jo": {"pigeon": "x"}}, "'pigeon', which isn't one of its channels"),
        ({"jo": [{"ntfy": "a", "email": "b"}]}, "one channel and an address"),
        ({"jo": "a-topic"}, "one channel and an address"),
        ({"jo": [{"ntfy": "a", "when": "later"}]}, "when: failed or unanswered"),
        ({"jo": [{"ntfy": "a", "when": "failed"}]}, "must be for every page"),
        ({"jo": {"teams": "nights"}}, "a name in webhooks .shift."),
    ],
)
def test_a_way_that_cant_work_is_refused_at_the_start(far: Far, people: dict[str, Any], says: str) -> None:
    with pytest.raises(ValueError, match=says):
        far.bridge(people)


@pytest.mark.parametrize(
    ("channel", "says"),
    [
        ({"type": "ntfy"}, "needs 'url'"),
        ({"type": "teams", "webhooks": {"shift": "${TEAMS_SHIFT}"}}, "no address for the Teams webhook shift"),
        ({"type": "email", "host": "h"}, "needs 'from'"),
        ({"type": "email", "host": "h", "from": "a@b", "security": "ssl"}, "security 'ssl' is not supported"),
        ({"type": "email", "host": "h", "from": "a@b", "security": "none", "password": "p"}, "a password needs"),
    ],
)
def test_a_channel_that_cant_work_is_refused_at_the_start(far: Far, channel: dict[str, Any], says: str) -> None:
    with pytest.raises(ValueError, match=says):
        far.bridge({}, {"x": channel})
    with pytest.raises(ValueError, match="not both"):
        far.bridge({}, target={"type": "homeassistant"})


def test_email_signs_in_only_once_the_line_is_private(monkeypatch: pytest.MonkeyPatch) -> None:
    did: list[str] = []

    class Smtp:
        def __init__(self, host: str, port: int, timeout: float) -> None:
            did.append(f"{host}:{port}")

        sock = None

        def quit(self) -> None:
            did.append("quit")
            raise smtplib.SMTPResponseException(421, b"busy")  # the page was taken all the same

        def __getattr__(self, name: str) -> Any:
            return lambda *a, **kw: did.append(name)

    monkeypatch.setattr(smtplib, "SMTP", Smtp)
    monkeypatch.setenv("SMTP_PASSWORD", "p")
    options = {"host": "smtp.field", "from": "ops@field.example", "user": "ops", "password_env": "SMTP_PASSWORD"}
    Email("email", options)._deliver(None)  # type: ignore[arg-type]
    assert did == ["smtp.field:587", "starttls", "login", "send_message", "quit", "close"]


async def test_home_assistants_token_goes_to_home_assistant_only(monkeypatch: pytest.MonkeyPatch, far: Far) -> None:
    monkeypatch.setenv("HA_TOKEN", "ha")
    b = far.bridge({"jo": {"hook": "x"}}, {"hook": {"type": "webhook", "url": "http://far/hook"}})
    await b.handle(page(to=["jo"]))  # Far checks that no token came
    assert far.http[0][2]["address"] == "x"
