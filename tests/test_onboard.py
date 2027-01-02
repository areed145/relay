"""``tools/onboard.py``: a site's folder, sent to each piece over its own API."""

from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path
from typing import Any

import httpx
import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import onboard  # noqa: E402
from onboard import OnboardError, Onboarding, Site  # noqa: E402

URLS = {p: f"http://{p}" for p in onboard.PIECES}


class Pieces:
    """Every piece's onboarding routes, as each answers them."""

    def __init__(self) -> None:
        self.calls: list[tuple[str, str, str]] = []
        self.sent: dict[str, Any] = {}
        self.lessons: list[dict[str, Any]] = []
        self.refuse: dict[str, tuple[int, str]] = {}
        self.warn: list[str] = []
        self.asks: dict[str, str] = {}  # the pieces where a setup waits for a second person, and the title each gives it
        self.asked: dict[str, set[str]] = {}  # each piece's query parameters
        self.names: dict[str, str] = {}  # the pieces that know the caller by the token, which then can't give another name
        self.whys: dict[str, str | None] = {}
        self.unwell = False
        self.records = 0  # how many Lattice has from the register
        self.headers: dict[str, httpx.Headers] = {}

    def __call__(self, r: httpx.Request) -> httpx.Response:
        piece, path, dry = r.url.host, r.url.path, r.url.params.get("dry_run") == "true"
        self.headers[piece] = r.headers
        self.asked[piece] = self.asked.get(piece, set()) | set(r.url.params)
        if r.method != "GET" and not dry:
            self.calls.append((piece, r.method, path))
        if path in ("/health", "/healthz"):
            if piece == "lattice":
                return httpx.Response(200, text="ok")
            sick = self.unwell and piece == "dispatch"
            return httpx.Response(200, json={"ok": not sick} | ({"detail": "hewie's setup is left out"} if sick else {}))
        if piece in self.refuse:
            code, why = self.refuse[piece]
            return httpx.Response(code, json={"detail": why})
        body = json.loads(r.content) if r.content else None
        if piece == "lattice" and path == "/api/ns/airfield" and r.method == "GET":
            if not self.records:
                return httpx.Response(404, json={"error": "no namespace airfield"})
            return httpx.Response(200, json={"sources": [{"source": "register_harbor", "records": self.records}]})
        if piece == "lattice" and path.endswith("/lookup"):
            return httpx.Response(200, json={"entities": [f"lt-{r.url.params['ref']}"]})
        if path.endswith("/sync"):
            self.forced = body["force"]
        if "/setups/" in path:
            changed = self.sent.get(piece) != body
            by = r.url.params.get("by")
            if piece in self.names and by:
                return httpx.Response(403, json={"detail": f"this token is {self.names[piece]}'s, so it can't act as {by}"})
            if not dry and piece in self.asks and not (by or piece in self.names):
                return httpx.Response(409, json={"detail": "this takes two people, so say who asks for it"})
            if not dry:
                self.whys[piece] = r.url.params.get("why")
            if not dry and piece in self.asks:
                waiting = {"id": "ch-1", "needs": 2} | ({"title": self.asks[piece]} if self.asks[piece] else {})
                return httpx.Response(202, json={"asked": True, "waiting": waiting})
            if not dry:
                self.sent[piece] = body
            if piece == "sigint":
                rows = [{"asset": a["id"], "entity": "lt-1", "result": "added"} for a in body["assets"]]
                out = {"records": [x["id"] for x in body["records"]], "assets": rows}
            else:
                out = {"names": {"people": sorted(body.get("roles", []))}}
            return httpx.Response(200, json={"changed": changed, "warnings": self.warn if piece == "dispatch" else [], **out})
        if piece == "seer":
            if r.method == "GET":
                return httpx.Response(200, json=self.lessons)
            if r.method == "POST":
                self.lessons.append({"id": f"le-{len(self.lessons)}", **body})
                return httpx.Response(201, json=self.lessons[-1])
            old = next(x for x in self.lessons if path.endswith(x["id"]))
            old.update(body)
            return httpx.Response(200, json=old)
        return httpx.Response(200, json={})


@pytest.fixture
def folder(tmp_path: Path) -> Path:
    """The tower drill's site, to change."""
    for part in ("site.yaml", "lattice", "register", "setup", "sigint", "seer"):
        src = ROOT / "drill" / "tower" / part
        (shutil.copytree if src.is_dir() else shutil.copy)(src, tmp_path / part)
    return tmp_path


@pytest.fixture(autouse=True)
def kinds(monkeypatch: pytest.MonkeyPatch) -> list[tuple[str, str | None]]:
    """Relay's part goes through ``relay.registry``, which has tests of its own."""
    pushed: list[tuple[str, str | None]] = []

    def push(url: str, paths: Any, *, token: str | None = None) -> list[str]:
        pushed.append((url, token))
        return ["work.case.opened v1"]

    monkeypatch.setattr(onboard, "push_kinds", push)
    return pushed


def _edit(path: Path, **change: Any) -> None:
    path.write_text(yaml.safe_dump(yaml.safe_load(path.read_text()) | change))


def _at(folder: Path, pieces: Pieces, urls: dict[str, str] = URLS, **tokens: str) -> Onboarding:
    return Onboarding(Site(folder), urls, tokens, say=lambda line: None, transport=httpx.MockTransport(pieces))


def test_each_piece_gets_its_part_in_order(folder: Path, kinds: list[Any]) -> None:
    p = Pieces()
    done = _at(folder, p, URLS | {"relay": "http://hub, http://leaf/"}, relay="r", helm="h", sigint="s").run()
    assert kinds == [("http://hub", "r"), ("http://leaf", "r")]
    assert p.calls == [
        ("lattice", "PUT", "/api/ns/airfield"),
        ("lattice", "POST", "/api/ns/airfield/sync"),
        ("dispatch", "PUT", "/api/setups/harbor"),
        ("helm", "PUT", "/api/setups/harbor"),
        ("sigint", "PUT", "/ops/setups/harbor"),
        ("seer", "POST", "/lessons"),
    ]
    assert p.headers["helm"]["authorization"] == "Bearer h" and p.headers["sigint"]["x-api-key"] == "s"
    assert "authorization" not in p.headers["dispatch"]
    assert p.sent["sigint"]["namespace"] == "airfield" and not {"lattice", "targets"} & set(p.sent["sigint"])
    assert p.lessons[0]["entities"][0].startswith("lt-element=harbor/") and list(done.lessons) == ["gs-rain"]


def test_sigint_hears_which_historian_the_site_is_in(folder: Path) -> None:
    p = Pieces()
    _at(folder, p).run()
    assert "historian" not in p.sent["sigint"]  # the node's: a Sigint that has only one takes the setup too
    parts = yaml.safe_load((folder / "site.yaml").read_text())["sigint"]
    _edit(folder / "site.yaml", sigint=parts | {"historian": "exercise"})
    _at(folder, p).run()
    assert p.sent["sigint"]["historian"] == "exercise"


def test_sigint_hears_which_alarms_take_two_people(folder: Path) -> None:
    p = Pieces()
    _at(folder, p).run()
    assert "second_person" not in p.sent["sigint"]  # nothing is listed unless the site says so
    two = {"alarms": ["storm"], "longest": "12h"}
    _edit(folder / "sigint" / "alarms.yaml", second_person=two)
    _at(folder, p).run()
    assert p.sent["sigint"]["second_person"] == two


def test_a_setup_that_waits_for_a_second_person_is_said_and_the_rest_goes_on(folder: Path) -> None:
    p = Pieces()
    p.asks = {"dispatch": "Shelve less", "sigint": ""}
    p.names = {"dispatch": "service:install"}
    done = _at(folder, p).run()
    assert {"dispatch", "sigint"}.isdisjoint(p.sent) and "helm" in p.sent and p.lessons
    assert [line.split(":")[0] for line in done.lines if "waits for a second person" in line] == ["Dispatch", "Sigint"]
    waits = [w for w in done.warnings if "takes two people" in w]
    assert len(waits) == 2 and "Shelve less. It is made when two more people agree" in waits[0]
    assert set(p.whys.values()) == {"harbor's files changed"}  # whoever has to agree reads it


def test_a_token_that_may_not_is_still_refused(folder: Path) -> None:
    p = Pieces()
    p.refuse = {"helm": (403, "may not set a site up")}
    with pytest.raises(OnboardError, match="may not set a site up"):
        _at(folder, p).run()
    with pytest.raises(OnboardError, match="at most 500"):
        Onboarding(Site(folder), URLS, why="x" * 501)


def test_the_command_says_why_and_that_something_waits(
    folder: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    p = Pieces()
    p.asks = {"helm": "A looser limit"}
    made = onboard.Onboarding.__init__

    def init(self: Onboarding, *a: Any, **k: Any) -> None:
        made(self, *a, **k | {"transport": httpx.MockTransport(p)})

    monkeypatch.setattr(onboard.Onboarding, "__init__", init)
    for piece, url in URLS.items():
        monkeypatch.setenv(f"{piece.upper()}_URL", url)
    assert onboard.main([str(folder), "--why", "the new pump"]) == 0
    assert p.whys["helm"] == "the new pump"
    assert "harbor is onboarded, apart from what waits." in capsys.readouterr().out


def test_dispatch_and_helm_hear_which_project_the_site_is_part_of(folder: Path) -> None:
    p = Pieces()
    _at(folder, p).run()
    assert p.sent["dispatch"]["namespace"] == p.sent["helm"]["namespace"] == "airfield"


def test_a_site_that_isnt_real_is_said_to_be_an_exercise(folder: Path) -> None:
    p = Pieces()
    _at(folder, p).run()
    assert not {"exercise", "taking_part"} & {*p.sent["dispatch"], *p.sent["helm"], *p.sent["sigint"]}, "a real site says nothing"
    _edit(folder / "site.yaml", exercise=True, taking_part=["ana"])
    _at(folder, p).run()
    assert p.sent["dispatch"]["exercise"] is True and p.sent["dispatch"]["taking_part"] == ["ana"]
    assert p.sent["helm"]["exercise"] is True and "taking_part" not in p.sent["helm"]
    assert p.sent["sigint"]["exercise"] is True and "taking_part" not in p.sent["sigint"]


def test_a_second_run_adds_no_lesson_twice_and_changes_an_edited_one(folder: Path) -> None:
    p = Pieces()
    _at(folder, p).run()
    p.calls.clear()
    _at(folder, p).run()
    assert not [c for c in p.calls if c[0] == "seer"]
    lessons = yaml.safe_load((folder / "seer" / "lessons.yaml").read_text())["lessons"]
    _edit(folder / "seer" / "lessons.yaml", lessons=[lessons[0] | {"body": "New"}])
    _at(folder, p).run()
    assert len(p.lessons) == 1 and p.lessons[0]["body"] == "New"


def test_a_lesson_from_elsewhere_with_the_same_title_is_left_alone(folder: Path) -> None:
    p = Pieces()
    title = yaml.safe_load((folder / "seer" / "lessons.yaml").read_text())["lessons"][0]["title"]
    p.lessons.append({"id": "le-x", "title": title, "source": "case:1"})
    _at(folder, p).run()
    assert len(p.lessons) == 2 and p.lessons[0] == {"id": "le-x", "title": title, "source": "case:1"}


def test_a_check_changes_nothing_and_passes_on_the_warnings(folder: Path, kinds: list[Any]) -> None:
    p = Pieces()
    p.warn = ["work waiting for 'cic' pages nobody"]
    assert _at(folder, p).check() == ["Dispatch: work waiting for 'cic' pages nobody"]
    assert p.calls == [] and p.sent == {} and kinds == []


def test_one_piece_that_refuses_stops_it_before_any_is_changed(folder: Path, kinds: list[Any]) -> None:
    p = Pieces()
    p.refuse["helm"] = (403, "may not change setups")
    with pytest.raises(OnboardError, match="Helm refused .* may not change setups. ONBOARD_HELM_TOKEN"):
        _at(folder, p).run()
    assert p.calls == [] and kinds == []


def test_a_piece_that_is_unwell_afterwards_is_a_warning(folder: Path) -> None:
    p = Pieces()
    p.unwell = True
    assert _at(folder, p).run().warnings == ["Dispatch says it isn't well: hewie's setup is left out"]


def test_a_piece_that_is_down_or_not_itself_is_named(folder: Path) -> None:
    def down(r: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused")

    with pytest.raises(OnboardError, match="Relay doesn't answer at http://relay"):
        _at(folder, down).check()  # type: ignore[arg-type]
    with pytest.raises(OnboardError, match="is it the right address"):
        _at(folder, lambda r: httpx.Response(200, text="<html>")).check()  # type: ignore[arg-type]


def test_badge_hears_who_is_there_before_dispatch_gives_them_work(folder: Path) -> None:
    (folder / "badge.yaml").write_text("people: {ana: {full_name: Ana}}\n")
    _edit(folder / "site.yaml", badge="badge.yaml", exercise=True)
    p = Pieces()
    without = _at(folder, p, {k: v for k, v in URLS.items() if k != "badge"}).run()
    assert "Badge: left out, BADGE_URL isn't set" in without.lines and "badge" not in p.sent
    p.calls.clear()
    _at(folder, p, badge="b").run()
    order = [piece for piece, _, path in p.calls if "/setups/" in path]
    assert order.index("badge") < order.index("dispatch")
    assert p.sent["badge"] == {"people": {"ana": {"full_name": "Ana"}}, "namespace": "airfield", "exercise": True}
    assert p.headers["badge"]["authorization"] == "Bearer b"
    assert p.asked["badge"] == {"dry_run"} and {"by", "why"} <= p.asked["dispatch"]  # nothing waits for two people in Badge


def test_dossier_gets_its_part_last_and_only_where_it_runs(folder: Path) -> None:
    (folder / "documents.yaml").write_text("names: {patterns: [x], scheme: element}\n")
    _edit(folder / "site.yaml", dossier="documents.yaml", exercise=True)
    p = Pieces()
    without = _at(folder, p, {k: v for k, v in URLS.items() if k != "dossier"}).run()
    assert "Dossier: left out, DOSSIER_URL isn't set" in without.lines and "dossier" not in p.sent
    _at(folder, p).run()
    assert p.calls[-1] == ("dossier", "PUT", "/api/setups/harbor")
    assert p.sent["dossier"] == {"names": {"patterns": ["x"], "scheme": "element"}, "namespace": "airfield", "exercise": True}
    assert p.asked["dossier"] == {"dry_run"}


def test_a_part_left_out_leaves_that_piece_alone(folder: Path) -> None:
    (folder / "site.yaml").write_text("site: harbor\ndispatch: setup/dispatch.yaml\n")
    p = Pieces()
    _at(folder, p, {"relay": "http://relay", "dispatch": "http://dispatch"}).run()
    assert p.calls == [("dispatch", "PUT", "/api/setups/harbor")]
    assert "namespace" not in p.sent["dispatch"], "it is in the node's own project"
    with pytest.raises(OnboardError, match="DISPATCH_URL"):
        _at(folder, p, {"relay": "http://relay"})


@pytest.mark.parametrize(
    ("spec", "why"),
    [
        ("dispatch: x", "needs a site id"),
        ("{site: a, dispach: x}", "no part named dispach"),
        ("{site: a, seer: x}", "which namespace"),
        ("[a]", "must be a mapping"),
        ("{site: a, lattice: airfield}", "lattice takes namespace"),
        ("{site: a, lattice: {namespace: x}, sigint: {alarms: x}}", "sigint takes assets, alarms, historian, and needs assets"),
        ("{site: a, lattice: {namespace: x, register: r}}", "needs its ontology"),
        ("{site: a, dispatch: {file: x}}", "must name a file"),
        ("{site: a, lattice: {namespace: x}, exercise: sure}", "true or false"),
        ("{site: a, lattice: {namespace: x}, taking_part: [ana]}", "say exercise: true"),
        ("{site: a, lattice: {namespace: x}, exercise: true, taking_part: ana}", "a list of people"),
        ("{site: a, exercise: true}", "a namespace of its own"),
    ],
)
def test_a_site_file_that_cant_work_is_refused(tmp_path: Path, spec: str, why: str) -> None:
    (tmp_path / "site.yaml").write_text(spec)
    with pytest.raises(OnboardError, match=why):
        Site(tmp_path)


def test_a_register_its_ontology_doesnt_cover_is_refused_first(folder: Path) -> None:
    _edit(folder / "lattice" / "airfield.yaml", kinds={"site": {}})
    p = Pieces()
    with pytest.raises(OnboardError, match="kinds its ontology doesn't have: .*navaid"):
        _at(folder, p).run()
    assert p.calls == []


def test_a_date_in_a_rota_is_sent_as_text(folder: Path) -> None:
    f = folder / "setup" / "dispatch.yaml"
    f.write_text(f.read_text().replace("{people: [ana]}", "{people: [ana, ben], every: 7d, since: 2026-12-21T09:00:00}"))
    p = Pieces()
    _at(folder, p).run()
    assert p.sent["dispatch"]["on_call"]["rotas"]["local-control"][0]["since"] == "2026-12-21T09:00:00"


@pytest.mark.parametrize("piece", ["lattice", "seer"])
def test_a_token_that_is_refused_is_found_before_anything_changes(folder: Path, piece: str, kinds: list[Any]) -> None:
    p = Pieces()
    p.refuse[piece] = (401, "a valid bearer token is required")
    with pytest.raises(OnboardError, match=f"ONBOARD_{piece.upper()}_TOKEN"):
        _at(folder, p).run()
    assert p.calls == [] and kinds == []


def test_a_lesson_about_something_unknown_is_found_first(folder: Path) -> None:
    lessons = yaml.safe_load((folder / "seer" / "lessons.yaml").read_text())["lessons"]
    _edit(folder / "seer" / "lessons.yaml", lessons=[lessons[0] | {"entities": ["element=harbor/NOPE"]}])
    p = Pieces()
    with pytest.raises(OnboardError, match="NOPE"):
        _at(folder, p).run()
    assert p.calls == []


def test_a_register_that_lost_most_of_itself_needs_a_yes(folder: Path) -> None:
    p = Pieces()
    p.records = 1000
    with pytest.raises(OnboardError, match="--shrink"):
        _at(folder, p).run()
    assert p.calls == []
    o = _at(folder, p)
    o.shrink = True
    o.run()
    assert p.forced is True


def test_the_command_reads_the_environment(
    folder: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    for p in onboard.PIECES:
        monkeypatch.delenv(f"{p.upper()}_URL", raising=False)
    assert onboard.main([str(folder)]) == 1
    assert "set RELAY_URL, LATTICE_URL" in capsys.readouterr().err


def test_only_the_parts_that_are_named_are_sent(folder: Path, kinds: list[Any]) -> None:
    """As at a site that works alone: its own Sigint and Dispatch, while the rest of the folder is the hub's."""
    p = Pieces()
    urls = {"dispatch": URLS["dispatch"], "sigint": URLS["sigint"]}
    send = Onboarding(Site(folder), urls, say=lambda line: None, transport=httpx.MockTransport(p), only=("dispatch", "sigint"))
    send.run()
    assert not kinds and [c[0] for c in p.calls] == ["dispatch", "sigint"]
    with pytest.raises(OnboardError, match="no part for lathe"):
        Onboarding(Site(folder), urls, only=("lathe",))
