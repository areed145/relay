"""The installer's part of a new site with a code (#874): the hub's bundle, the service there, and the new machine.
``deploy/site/trial_join.py`` does it all with containers."""

from __future__ import annotations

import json
import pwd
import stat
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

import pytest
import uvicorn
import yaml
from conftest import free_port, wait_port
from test_joins import WANTS, Machine, cfg
from test_site_install import ALONE, CENTER, PUBLIC, home  # noqa: F401

import joining  # type: ignore[import-not-found]  # isort: skip  # test_site_install puts it on the path
import ops_os  # type: ignore[import-not-found]  # isort: skip
import tailnet  # type: ignore[import-not-found]  # isort: skip
from relay.config import Config
from relay.joins import Door, Joins
from relay.store import MemoryStore

TAKES = CENTER | {"joins": {"address": "mesa-hub"}}


@pytest.mark.parametrize(
    ("own", "says"),
    [
        ({"address": "http://mesa"}, "without a port"),
        ({}, "joins.address"),
        ({"address": "mesa", "tailscale": "yes"}, "joins.tailscale"),
        ({"address": "mesa", "people": ["eve"]}, "joins.people"),
        ({"address": "mesa", "people": []}, "joins.people"),
        ({"address": "mesa", "key": "x"}, "joins.key"),
        (None, "joins:"),
    ],
)
def test_what_a_hub_has_to_say_about_new_sites(own: Any, says: str) -> None:
    assert any(says in x for x in ops_os.faults(CENTER | {"joins": own}))


def test_only_a_hub_that_says_so_takes_new_sites(tmp_path: Path) -> None:
    assert ops_os.faults(TAKES) == [] and ops_os.faults(ALONE | {"joins": TAKES["joins"]})
    files = dict.fromkeys(ops_os.hubs.configs(CENTER), "x")
    without, takes = (ops_os.compose(b, b["images"], tmp_path, others=files)["services"] for b in (CENTER, TAKES))
    assert without["relay"]["ports"] == ["127.0.0.1:8096:8096"]  # its API stays on the machine, either way
    assert takes["relay"]["ports"] == ["127.0.0.1:8096:8096", "8097:8097"]
    assert "joins" not in ops_os.relay_config(CENTER, tmp_path)


def test_relay_takes_what_the_bundle_says(tmp_path: Path) -> None:
    own = {"address": "100.64.0.1", "tailscale": True, "people": ["ann-lee"]}
    said = Config.model_validate(ops_os.relay_config(CENTER | {"release": "2027.01.09", "joins": own}, tmp_path)).joins
    assert said and said.people == ["ann-lee"] and said.tell["release"] == "2027.01.09"
    assert "/ops-os-2027.01.09/join.sh" in said.command and said.command.endswith("| sh -s -- --tailscale")
    first = Config.model_validate(ops_os.relay_config(TAKES, tmp_path)).joins
    assert first and first.people == ["jo"] and "--tailscale" not in first.command and "release" not in first.tell


def test_the_wizard_starts_from_what_was_said_before(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(tailnet, "address", lambda: "100.64.0.9")

    def asked(was: dict[str, Any], number: str | None) -> Any:
        return joining.question(was, ["jo"], lambda q, default="", like="": default, lambda q, o, before="": number or before)

    assert asked({}, None) == {} and asked(TAKES, "3") == {}
    assert asked(TAKES, None) == {"joins": {"address": "mesa-hub"}}
    had = {"joins": {"address": "old", "tailscale": True, "people": ["jo", "gone"]}}
    assert asked(had, None) == {"joins": {"address": "100.64.0.9", "tailscale": True, "people": ["jo"]}}


def test_tailscale_is_only_for_a_machine_that_cant_reach_the_hub(monkeypatch: pytest.MonkeyPatch) -> None:
    def never(*_: Any) -> str:
        raise AssertionError("it was asked about Tailscale")

    monkeypatch.setattr(tailnet, "connect", never)
    monkeypatch.setattr(joining, "reaches", lambda at: True)
    joining.connect("hub:8097", True, None, never)
    monkeypatch.setattr(joining, "reaches", lambda at: False)
    with pytest.raises(joining.Failed, match="on its network, or on a VPN"):
        joining.connect("hub:8097", False, None, never)


def test_a_site_is_its_tag_and_takes_the_way_to_a_hub_behind_a_router(monkeypatch: pytest.MonkeyPatch) -> None:
    lines, on = list[list[str]](), iter([None, "100.64.0.7"] * 3)
    monkeypatch.setattr(tailnet, "address", lambda: next(on))
    monkeypatch.setattr(tailnet.shutil, "which", lambda _: "/bin/tailscale")
    monkeypatch.setattr(subprocess, "run", lambda line, **_: lines.append(line) or subprocess.CompletedProcess(line, 0))
    for hub, tag in (("100.64.0.1", None), ("192.168.4.46", "tag:ops-site"), ("mesa-hub", "tag:ops-site")):
        assert tailnet.connect(lambda what: True, tag, hub) == "100.64.0.7"
    assert ["--accept-routes" in x for x in lines] == [False, True, False]
    assert ["--advertise-tags=tag:ops-site" in x for x in lines] == [False, True, True]
    monkeypatch.setenv("TS_LOGIN_SERVER", "http://ours")
    monkeypatch.setenv("TS_AUTHKEY", "once")  # Headscale refuses a tag that is asked for with a key
    on = iter([None, "100.64.0.7"])
    asked = list[str]()
    tailnet.connect(lambda what: not asked.append(what), "tag:ops-site", "192.168.4.46")
    assert not any("--advertise-tags" in x for x in lines[-1]) and "routes" in asked[0]
    own = {"address": "192.168.4.46", "tailscale": True, "tag": "tag:ops-site"}
    assert ops_os.faults(CENTER | {"joins": own}) == []
    said = joining.config(CENTER | {"joins": own}, "https://x")["command"]
    assert said.endswith("| sh -s -- --tailscale --tag tag:ops-site")
    for wrong in (own | {"tag": "ops-site"}, own | {"tag": "tag:x; rm"}, own | {"tailscale": False}):
        assert any("joins.tag" in x for x in ops_os.faults(CENTER | {"joins": wrong}))


@pytest.mark.parametrize(
    ("status", "says"), [('{"Self": {"Tags": ["tag:ops-site"]}}', False), ('{"Self": {}}', True), ("", True)]
)
def test_a_machine_that_isnt_its_tag_is_told(status: str, says: bool, monkeypatch: pytest.MonkeyPatch, capsys: Any) -> None:
    monkeypatch.setattr(tailnet, "address", lambda: "100.64.0.7")
    monkeypatch.setattr(joining, "reaches", lambda at: True)
    monkeypatch.setattr(subprocess, "run", lambda line, **_: subprocess.CompletedProcess(line, 0, status, ""))
    joining.connect("hub:8097", True, "tag:ops-site", lambda what: False)
    assert ("isn't tag:ops-site on Tailscale" in capsys.readouterr().out) is says
    assert tailnet.untagged(None) == ""


def test_a_no_to_tailscale_changes_nothing_and_its_key_isnt_on_the_line(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ran = tmp_path / "ran"
    fake = tmp_path / "bin/tailscale"
    fake.parent.mkdir()
    fake.write_text(f"""#!/bin/sh
if [ "$1" = ip ]; then [ -f {ran} ] && echo 100.64.0.7; exit 0; fi
echo "$@" > {ran}; for a in "$@"; do case $a in file:*) cat "${{a#file:}}" > {ran}.key;; esac; done
""")
    fake.chmod(0o755)
    (fake.parent / "sudo").write_text('#!/bin/sh\nexec "$@"\n')
    (fake.parent / "sudo").chmod(0o755)
    monkeypatch.setenv("PATH", f"{fake.parent}:/usr/bin:/bin")
    monkeypatch.setenv("TS_AUTHKEY", "tskey-once")
    monkeypatch.setenv("TS_LOGIN_SERVER", "http://ours")
    with pytest.raises(joining.Failed, match="Nothing was changed"):
        tailnet.connect(lambda what: False)
    assert not ran.exists()
    assert tailnet.connect(lambda what: True) == "100.64.0.7"
    assert "--login-server http://ours" in ran.read_text() and "tskey-once" not in ran.read_text()
    assert Path(f"{ran}.key").read_text() == "tskey-once"


@pytest.fixture
def hub() -> Any:
    """A Relay's door, with what it says to a person."""
    port = free_port()
    at = Joins(cfg(port=port, address="127.0.0.1"), MemoryStore())
    srv = uvicorn.Server(uvicorn.Config(Door(at).app, host="127.0.0.1", port=port, log_level="error"))
    ran = threading.Thread(target=srv.run, daemon=True)
    ran.start()
    wait_port(port)
    yield at
    srv.should_exit = True
    ran.join(5)


def test_a_new_machine_and_relay_speak_the_same(hub: Joins, monkeypatch: pytest.MonkeyPatch, capsys: Any) -> None:
    monkeypatch.setattr(joining, "EVERY", 0.02)
    new = hub.invite("barn", by="jo")
    line = new["line"].split()
    barn = joining.Hub(*line[-2:])
    assert barn.say()["site"] == "barn"

    def jo() -> None:
        while not (row := hub.view()["joins"][0])["check"]:
            pass
        hub.approve(new["id"], by="jo", seen=row["check"])
        hub.done(new["id"], None)

    yes = threading.Thread(target=jo)
    yes.start()
    barn.ask_to_join(WANTS)
    yes.join(5)
    with pytest.raises(joining.Failed, match="Another machine has used this code"):
        joining.Hub(*line[-2:]).say(join=WANTS | {"key": PUBLIC[0]})
    with pytest.raises(joining.Failed, match="doesn't know this code"):
        joining.Hub(line[-2], line[-1][:-2] + ("AA" if line[-1][-2:] != "AA" else "BB")).say()
    with pytest.raises(joining.Failed, match="isn't a whole code"):
        joining.Hub(line[-2], line[-1][:-1])


def test_a_no_is_heard_with_its_reason(hub: Joins) -> None:
    new = hub.invite("barn", by="jo")
    barn = joining.Hub(*new["line"].split()[-2:])
    barn.say(join=WANTS)
    hub.refuse(new["id"], by="jo", reason="not ours")
    with pytest.raises(joining.Failed, match="said no to barn at mesa: not ours"):
        barn.ask_to_join(WANTS)


def test_a_check_that_isnt_its_own_stops_the_new_machine(hub: Joins) -> None:
    """Somebody who has the code too, and asked first with keys of their own, can answer with the check that the hub shows."""
    barn = joining.Hub(*hub.invite("barn", by="jo")["line"].split()[-2:])
    barn.say = lambda **_: {"status": "asked", "site": "barn", "hub": "mesa", "check": "4f2a 91c0 7d3e 55b1"}
    with pytest.raises(joining.Failed, match="something else than what this machine asked"):
        barn.ask_to_join(WANTS)


def test_an_answer_that_isnt_the_hubs_is_refused(monkeypatch: pytest.MonkeyPatch, hub: Joins) -> None:
    line = hub.invite("barn", by="jo")["line"].split()
    monkeypatch.setattr(Joins, "hear", lambda *_: (b'{"status": "joined"}', "0" * 64))
    with pytest.raises(joining.Failed, match="isn't the hub"):
        joining.Hub(*line[-2:]).say()


def test_the_hubs_machine_lets_in_what_was_approved_and_says_how_it_went(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    one = {"id": "k7mq2p", "site": "barn", "decided_by": "jo", "asked": WANTS | {"alone": True}}
    lines: list[list[str]] = []

    def run(line: list[str], **_: Any) -> Any:
        lines.append(line)
        return subprocess.CompletedProcess(line, len(lines) - 1, "", "no room\n")

    monkeypatch.setattr(subprocess, "run", run)
    assert joining.add(one, Path("ops_os.py"), tmp_path) is None and joining.add(one, Path("ops_os.py"), tmp_path) == "no room"
    at = lines[0].index("add-site")
    assert lines[0][at : at + 2] == ["add-site", "barn"] and {"--works-alone", "--yes", str(tmp_path)} <= set(lines[0])


@pytest.fixture
def jo(monkeypatch: pytest.MonkeyPatch) -> Any:
    """``new_site`` at a hub, with Relay's own rules behind it."""
    at = Joins(cfg(), MemoryStore())
    monkeypatch.setattr(joining, "EVERY", 0.0)

    def call(port: int, token: str, path: str, body: Any = None) -> Any:
        where, _, by = path.removeprefix("/api/joins").partition("?by=")
        key, _, what = where.strip("/").partition("/")
        if what in ("approve", "refuse"):
            return (
                at.approve(key, by=by, seen=body["check"]) if what == "approve" else at.refuse(key, by=by, reason=body["reason"])
            )
        return at.done(key, body["problem"]) if what == "done" else at.invite(body["site"], by=by) if body else at.view()

    monkeypatch.setattr(joining, "call", call)
    return at, lambda agree: joining.new_site("barn", "jo", lambda: "t", Path("ops_os.py"), Path("/mesa"), agree)


def asked(at: Joins) -> str:
    """A machine with barn's line has asked."""
    new = at.invite("barn", by="jo")
    assert Machine(at, new["line"]).say(join=WANTS)
    return str(new["id"])


def test_a_person_at_the_hub_says_yes_and_sees_the_check(jo: Any, monkeypatch: pytest.MonkeyPatch, capsys: Any) -> None:
    at, run = jo
    key = asked(at)

    def yes(what: str) -> bool:
        assert at.view()["joins"][0]["check"] in capsys.readouterr().out
        at.seen -= 60  # nothing else here lets sites in, so this does
        return True

    added: list[Any] = []
    monkeypatch.setattr(joining, "add", lambda one, *_: added.append(one["id"]))
    run(yes)
    assert added == [key] and at.view()["joins"][0]["status"] == "joined" and "barn is in" in capsys.readouterr().out


def test_nothing_that_a_new_machine_says_reaches_the_terminal_as_more_than_words(jo: Any, capsys: Any) -> None:
    at, run = jo
    new = at.invite("barn", by="jo")
    said = WANTS | {"machine": "pc\x1b]52;c;eA==\x07\r\n", "reads": ["Zigbee\n  Check   dead beef\x1b[8m"]}
    assert Machine(at, new["line"]).say(join=said)
    with pytest.raises(joining.Failed):
        run(lambda what: False)
    out = capsys.readouterr().out
    assert not {"\x1b", "\x07", "\r"} & set(out) and "\n  Check   dead" not in out and "Sends   ha, z2m (Zigbee" in out


def test_a_no_after_it_failed_ends_it_too(jo: Any) -> None:
    at, run = jo
    key = asked(at)
    at.approve(key, by="jo", seen=at.view()["joins"][0]["check"])
    at.done(key, "no room")
    with pytest.raises(joining.Failed, match="barn stays out"):
        run(lambda what: False)
    assert at.view()["joins"][0]["status"] == "refused" and at.invite("barn", by="jo")["line"]


def test_without_a_service_it_lets_in_by_itself_even_after_a_yes_just_before(jo: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    at, run = jo
    key, looks = asked(at), list[int]()

    def later(_: float) -> None:
        looks.append(1)
        at.seen -= 3  # as time goes by, with nobody asking what was approved

    monkeypatch.setattr(joining.time, "sleep", later)
    monkeypatch.setattr(joining, "add", lambda *_: None)
    run(lambda what: True)
    assert at.view()["joins"][0] | {"id": key, "status": "joined"} == at.view()["joins"][0] and 5 < len(looks) < 15


def test_a_no_at_the_hub_keeps_it_out(jo: Any) -> None:
    at, run = jo
    asked(at)
    with pytest.raises(joining.Failed, match="barn stays out"):
        run(lambda what: False)
    assert at.view()["joins"][0]["status"] == "refused" and at.approved() == []


def test_the_line_comes_first_and_running_it_out_ends_the_wait(jo: Any, capsys: Any, monkeypatch: pytest.MonkeyPatch) -> None:
    at, run = jo
    monkeypatch.setattr(joining.time, "sleep", lambda s: at.refuse(at.view()["joins"][0]["id"], by="jo"))
    with pytest.raises(joining.Failed, match="isn't waiting any more"):
        run(lambda what: True)
    assert "curl x | sh -s -- mesa-hub:8097 " in capsys.readouterr().out


def test_only_who_may_can_add_a_site_at_the_hub(tmp_path: Path) -> None:
    for bundle, by, says in ((CENTER, None, "takes no new sites yet"), (TAKES, "ann-lee", "ann-lee may not")):
        (tmp_path / "bundle.yaml").write_text(yaml.safe_dump(bundle, sort_keys=False))
        with pytest.raises(joining.Failed, match=says):
            ops_os.new_site(tmp_path, "barn", by)


def test_the_service_runs_only_where_systemd_does(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    file, ran = tmp_path / "x/ops-os-mesa-let-in.service", list[list[str]]()
    monkeypatch.delenv("UV", raising=False)
    monkeypatch.setattr(joining, "unit", lambda site: (file, ["systemctl", "--user"]))
    monkeypatch.setattr(joining.shutil, "which", lambda x: None)
    todo = joining.keep_running("mesa", Path("/o/ops_os.py"), Path("/s/mesa"), Path("/home/a b/100%"), True)
    assert "let-in /s/mesa" in todo and not file.exists()
    assert joining.keep_running("mesa", Path("/o/ops_os.py"), Path("/s/mesa"), Path("/home/a b/100%"), False) is None

    def run(line: list[str], **_: Any) -> Any:
        ran.append(line)
        return subprocess.CompletedProcess(line, 0, "", "")

    monkeypatch.setattr(joining.shutil, "which", lambda x: f"/bin/{x}")
    monkeypatch.delenv("UV", raising=False)
    monkeypatch.setattr(joining.Path, "is_dir", lambda self: True)
    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setattr(joining, "LINGERS", tmp_path)
    monkeypatch.setenv("DOCKER_HOST", "unix:///run/user/7/docker.sock")
    assert joining.keep_running("mesa", Path("/o/ops_os.py"), Path("/s/the mesa"), Path("/home/a b/100%"), True) is None
    unit = file.read_text()
    assert 'ExecStart="/bin/uv" "run" "/o/ops_os.py" "let-in" "/s/the mesa"' in unit and "/home/a b/100%%" in unit
    assert "DOCKER_HOST=unix:///run/user/7/docker.sock" in unit
    assert ["systemctl", "--user", "restart", file.name] in ran and not stat.S_IMODE(file.stat().st_mode) & stat.S_IWOTH
    monkeypatch.setattr(joining.os, "geteuid", lambda: 0)
    assert joining.keep_running("mesa", Path("/o/ops_os.py"), Path("/s/the mesa"), Path("/x"), True) is None
    monkeypatch.setattr(joining.os, "geteuid", lambda: 7)
    monkeypatch.setattr(joining.pwd, "getpwuid", lambda _: pwd.struct_passwd(("jo", "x", 7, 7, "", "/", "/bin/sh")))
    monkeypatch.setattr(joining, "LINGERS", tmp_path)
    (tmp_path / "jo").touch()  # it goes on after they sign out already, so nothing is asked of systemd
    before = len(ran)
    assert joining.keep_running("mesa", Path("/o/ops_os.py"), Path("/s/the mesa"), Path("/x"), True) is None
    assert not [x for x in ran[before:] if x[0] == "loginctl"]
    (tmp_path / "jo").unlink()
    no = {"loginctl": 1}
    monkeypatch.setattr(subprocess, "run", lambda line, **_: subprocess.CompletedProcess(line, no.get(line[0], 0), "", ""))
    said = joining.keep_running("mesa", Path("/o/ops_os.py"), Path("/s/the mesa"), Path("/x"), True)
    assert said and "until jo signs out" in said and said.endswith("sudo loginctl enable-linger jo")
    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setattr(joining.shutil, "which", lambda x: None if x == "uv" else f"/bin/{x}")
    joining.keep_running("mesa", Path("/o/ops_os.py"), Path("/s/the mesa"), Path("/x"), True)  # no uv to start it with
    assert f'ExecStart="{sys.executable}" "/o/ops_os.py" "let-in"' in file.read_text()
    joining.keep_running("mesa", Path("/o/ops_os.py"), Path("/s/the mesa"), Path("/home/a b/100%"), False)
    assert not file.exists() and "disable" in ran[-1]


def test_what_a_hub_told_isnt_asked_again(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    asked: list[str] = []
    answers = iter(["1", "2", "zigbee2mqtt", "", "", ""])
    monkeypatch.setattr("builtins.input", lambda q="": (asked.append(q), next(answers))[1])
    told = {"site": "barn", "project": "farm", "lattice": "http://mesa:8095", "hub": {"site": "mesa", "address": "mesa-hub"}}
    got = ops_os.questions(tmp_path / "barn", {}, told)
    assert {k: got[k] for k in told} == told and got["size"] == "relay"
    assert not any("hub" in q.lower() and "address" in q.lower() for q in asked)


def test_the_line_gets_the_installer_of_the_hubs_release() -> None:
    folder = Path(joining.__file__).parent
    flow = yaml.safe_load((folder.parents[1] / ".github/workflows/release.yml").read_text())
    assert "join.sh" in str(flow) and "release='@RELEASE@'" in (folder / "join.sh").read_text()
    assert subprocess.run(["sh", "-n", str(folder / "join.sh")]).returncode == 0


def test_a_release_without_it_says_so_before_anything_changes() -> None:
    had = {"release": "2027.01.01", "nats": {"image": "n"}, "influxdb": {"image": "i"}}
    had["pieces"] = {x: {"image": x} for x in ops_os.runs(TAKES)}
    bundle = {k: v for k, v in TAKES.items() if k != "images"}
    with pytest.raises(joining.Failed, match="can't take new sites"):
        ops_os.images_of(had, bundle)
    assert ops_os.images_of(had | {"takes": ["joins"]}, bundle) and ops_os.images_of(had, CENTER | {"images": {}})


def test_two_dont_change_a_site_at_once(home: Path, capsys: Any) -> None:  # noqa: F811
    (home / "mesa").mkdir(parents=True)
    with ops_os.changing("mesa"), ops_os.changing("mesa"):  # the same one may go on
        code = "import sys; sys.path.insert(0, sys.argv[1]); import ops_os\nwith ops_os.changing('mesa'): print('in')"
        run = [sys.executable, "-c", code, str(Path(ops_os.__file__).parent)]
        other = subprocess.Popen(run, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        assert other.stdout and other.stderr and "Something else is changing mesa" in other.stderr.readline()
    assert other.stdout.read() == "in\n" and other.wait(10) == 0


def test_the_line_needs_a_terminal_and_takes_nobodys_folder(tmp_path: Path) -> None:
    (tmp_path / "ops-os/relay/sites").mkdir(parents=True)
    script = Path(joining.__file__).parent / "join.sh"
    got = subprocess.run(["setsid", "sh", str(script), "hub", "code"], env={"HOME": str(tmp_path), "PATH": "/usr/bin:/bin"},
                         capture_output=True, text=True)  # fmt: skip
    assert got.returncode == 1 and "at a terminal" in got.stderr and (tmp_path / "ops-os/relay/sites").is_dir()
    assert "$at/relay" not in script.read_text()


def test_a_no_to_tailscale_keeps_the_other_answers(monkeypatch: pytest.MonkeyPatch, capsys: Any) -> None:
    monkeypatch.setattr(joining.tailnet.shutil, "which", lambda _: None)
    said = iter(["no", "100.64.0.1"])
    got = joining.question({}, ["jo"], lambda *_: next(said), lambda *_: "2")
    assert got == {"joins": {"address": "100.64.0.1", "tailscale": True}} and "before you add a site" in capsys.readouterr().out


# A hub that was set up by hand (#887)

LAKE = {"compose": ["/usr/bin/docker", "compose", "-f", "/x/docker-compose.hub.yml"]}
DOOR = {"address": "192.168.4.46", "people": ["adam"]}


@pytest.fixture(params=["hub.conf", "hub.sitekeys.conf", "hub.twolinks.conf"])
def lake(request: pytest.FixtureRequest, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, Path, Path]:
    """A folder for it, and the files that the checkout has."""
    nats, relay = ops_os.links.NATS / request.param, ops_os.links.NATS.parent / "relay.hub.yaml"
    config = {"services": {"relay": {"environment": {"RELAY_CONFIG": "/etc/relay/relay.yaml", "RELAY_TOKEN": "t"}}}}
    monkeypatch.setattr(ops_os, "hub_files", lambda _: (nats, relay, "/etc/nats/hub.conf", config))
    monkeypatch.delenv(ops_os.MAKING, raising=False)
    monkeypatch.setattr(ops_os, "UV", "uv")
    (tmp_path / "hub.yaml").write_text(yaml.safe_dump(LAKE))
    return tmp_path, nats, relay


def remake(folder: Path) -> None:
    ops_os.os.environ.pop(ops_os.MAKING, None)
    ops_os.remake(folder)


def listing(folder: Path, **more: Any) -> None:
    (folder / "hub.yaml").write_text(yaml.safe_dump(LAKE | more))


def test_without_a_list_the_hub_gets_exactly_the_checkouts_files(lake: tuple[Path, Path, Path]) -> None:
    folder, nats, relay = lake
    remake(folder)
    assert (folder / "nats.conf").read_bytes() == nats.read_bytes() and (folder / "relay.yaml").read_bytes() == relay.read_bytes()
    assert ops_os.json.loads((folder / "compose.json").read_text()) == {"services": {
        "nats": {"volumes": [f"{folder}/nats.conf:/etc/nats/hub.conf:ro"]},
        "relay": {"volumes": [f"{folder}/relay.yaml:/etc/relay/relay.yaml:ro"]}}}  # fmt: skip


def test_a_hub_set_up_by_hand_has_its_sites_and_its_door_beside_the_checkout(
    lake: tuple[Path, Path, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    folder, nats, relay = lake
    barn = {"site": "barn", "key": PUBLIC[0], "readings_key": PUBLIC[1], "domains": ["ha"], "alone": False}
    (folder / "sites.json").write_text(ops_os.json.dumps([barn]))
    listing(folder, joins=DOOR)
    if nats.name == "hub.conf":  # every site has one password there, so none has limits
        with pytest.raises(joining.Failed, match="no site an account"):
            remake(folder)
        return
    remake(folder)
    made = (folder / "nats.conf").read_text()
    assert ops_os.links.keys(made, "barn") == (PUBLIC[0], PUBLIC[1]) and ops_os.links.block(nats.read_text(), "HEWIE") in made
    was, now = (yaml.safe_load(f.read_text()) for f in (relay, folder / "relay.yaml"))
    assert now["topology"].pop("sites") == [*was["topology"].pop("sites"), "barn"]
    joins = now.pop("joins")
    assert now == was and joins["people"] == ["adam"] and joins["tell"]["project"] == "home"
    assert Config.model_validate(was | {"topology": {"role": "hub", "sites": ["lake"], "domains": {}}, "joins": joins,
                                        "bridges": [], "http": {}, "space": {}, "pieces": {}}).joins  # fmt: skip
    assert ops_os.json.loads((folder / "compose.json").read_text())["services"]["relay"]["ports"] == ["8097:8097"]
    then = (folder / "nats.conf").stat().st_ctime_ns
    remake(folder)  # nothing changed, so NATS goes on with a file that it has read
    assert (folder / "nats.conf").stat().st_ctime_ns == then
    assert not (folder / "compose").exists()  # ``up`` makes it, where uv is known to be. An updater's PATH may not have it
    monkeypatch.setattr(ops_os, "UV", "/root/.local/bin/uv")
    ops_os.script(folder)
    script = (folder / "compose").read_text()
    assert "\n/root/.local/bin/uv run" in script and script.index("hub-files") < script.index("exec /usr/bin/docker compose")
    assert subprocess.run(["sh", "-n", str(folder / "compose")]).returncode == 0


@pytest.mark.parametrize(("own", "says"), [
    ({}, "compose has to be a list"), ({"compose": ["docker", "compose"]}, "a whole path"), (LAKE | {"x": 1}, "nothing else"),
    (LAKE | {"joins": {"address": "lake"}}, "joins.people"), (LAKE | {"joins": {"people": ["jo"]}}, "joins.address"),
])  # fmt: skip
def test_what_hub_yaml_has_to_say(own: Any, says: str, tmp_path: Path) -> None:
    (tmp_path / "hub.yaml").write_text(yaml.safe_dump(own))
    with pytest.raises(joining.Failed, match=says):
        ops_os.by_hand(tmp_path)


def test_other_keys_take_a_word(lake: tuple[Path, Path, Path], monkeypatch: pytest.MonkeyPatch) -> None:
    folder, nats, _ = lake
    if nats.name == "hub.conf":
        return
    monkeypatch.setattr(ops_os, "new_enough", lambda _: None)
    swaps: list[dict[Path, str]] = []

    def swap(a: Any, base: Any, conf: Any, was: Any, new: dict[Path, str], keep: Any) -> None:
        keep(True)
        swaps.append(new)

    monkeypatch.setattr(ops_os, "swap", swap)
    on = {"Mounts": [{"Type": "volume", "Source": "/nobody/may/look"}]}
    monkeypatch.setattr(ops_os, "runs_on", lambda *_: on)
    a = ops_os.argparse.Namespace(site="barn", key=PUBLIC[0], readings_key=PUBLIC[1], domains="ha", works_alone=False,
                                  replace=False, yes=True, compose=None, env_file=None, folder=folder)  # fmt: skip
    with pytest.raises(joining.Failed, match="doesn't run on the files"):
        ops_os.add_site(a)
    remake(folder)
    with pytest.raises(joining.Failed, match="doesn't run on the files"):  # a first ``up`` may have failed, and left some
        ops_os.add_site(a)
    on["Mounts"] += [{"Type": "bind", "Source": str(folder / x)} for x in ("nats.conf", "relay.yaml")]
    monkeypatch.setattr(ops_os, "loaded", lambda *_: True)
    ops_os.add_site(a)
    assert [x["site"] for x in ops_os.listed(folder)] == ["barn"]
    for site in ("barn", "hewie"):  # one of this folder's, and one of the checkout's
        other = ops_os.argparse.Namespace(**vars(a) | {"site": site, "key": PUBLIC[2]})
        with pytest.raises(joining.Failed, match="by other keys|no account HEWIE_READINGS"):
            ops_os.add_site(other)
    a.replace, a.key = True, PUBLIC[2]
    ops_os.add_site(a)
    assert ops_os.links.keys(swaps[-1][folder / "nats.conf"], "barn") == (PUBLIC[2], PUBLIC[1])
    assert len(ops_os.listed(folder)) == 1


def test_a_hub_whose_compose_leads_back_says_so(lake: tuple[Path, Path, Path]) -> None:
    remake(lake[0])
    with pytest.raises(joining.Failed, match="go round for good"):  # as the one that the first one started
        ops_os.remake(lake[0])


def test_it_goes_back_to_what_it_ran_on(lake: tuple[Path, Path, Path], monkeypatch: pytest.MonkeyPatch) -> None:
    folder, lines = lake[0], list[tuple[str, ...]]()
    monkeypatch.setattr(ops_os, "docker", lambda *x, **_: lines.append(x))
    remake(folder)
    said = ops_os.as_it_was(folder, [], {}, ["/hub"], ["relay"])  # the first time: the checkout's
    assert said == "It runs on what it had." and lines[-1][:2] == ("/hub", "up") and not (folder / "nats.conf").exists()
    remake(folder)
    good = {f: f.read_text() for f in folder.glob("*") if f.name in ("nats.conf", "relay.yaml", "compose.json")}
    (folder / "relay.yaml").write_text("what nobody tried")
    ops_os.as_it_was(folder, ["relay"], good, ["/hub"], ["nats", "relay"])  # somebody put only NATS back on the checkout
    assert (folder / "relay.yaml").read_text() == good[folder / "relay.yaml"]
    assert lines[-2][:2] == ("/hub", "up") and str(folder / "compose.json") in lines[-1]


def test_what_an_update_started_is_what_it_goes_back_to(lake: tuple[Path, Path, Path], monkeypatch: pytest.MonkeyPatch) -> None:
    folder, well = lake[0], [True]
    monkeypatch.setattr(ops_os, "loaded", lambda *_: well[0])
    remake(folder)
    ops_os.well(folder)
    (folder / "relay.yaml").write_text("an update, which Relay runs on")
    assert ops_os.ran(folder)[folder / "relay.yaml"] == "an update, which Relay runs on"
    well[0] = False
    (folder / "relay.yaml").write_text("the next, which nobody has started")
    assert ops_os.ran(folder)[folder / "relay.yaml"] == "an update, which Relay runs on"


def test_a_full_disk_doesnt_keep_the_hub_from_going_back(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    nats, relay = tmp_path / "n", tmp_path / "r"
    nats.write_text("old")
    relay.write_text("old")
    monkeypatch.setattr(ops_os, "loaded", lambda *_: True)
    monkeypatch.setattr(ops_os, "stop_on_signals", lambda: None)
    monkeypatch.setattr(ops_os.signal, "signal", lambda *_: None)

    def tried(*_: Any) -> None:
        raise joining.Failed("no")

    def keep(takes: bool) -> None:
        if not takes:
            raise OSError("No space left")

    monkeypatch.setattr(ops_os, "tried", tried)
    a = ops_os.argparse.Namespace(site="barn", yes=True, works_alone=False)
    with pytest.raises(joining.Failed, match="list of sites could NOT be put back"):
        ops_os.swap(a, [], "", {nats: "old", relay: "old"}, {nats: "new", relay: "new"}, keep)
    assert nats.read_text() == relay.read_text() == "old"


def test_a_start_in_the_second_of_a_change_is_told_apart(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    file = tmp_path.resolve() / "relay.yaml"
    file.touch()
    wrote = file.stat().st_ctime

    def runs_since(at: float) -> bool:
        said = time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(at)) + f"{at % 1:.9f}"[1:] + "Z"
        has = json.dumps([{"State": {"StartedAt": said, "Running": True}, "Mounts": [{"Source": str(file)}]}])
        monkeypatch.setattr(ops_os, "docker", lambda *a: subprocess.CompletedProcess(a, 0, "c1" if "ps" in a else has))
        return bool(ops_os.loaded([], "relay", file))

    assert runs_since(wrote + 0.01) and not runs_since(wrote - 0.01)
