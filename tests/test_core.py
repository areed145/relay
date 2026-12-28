"""Envelope, subjects, registry and config: no NATS needed."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest
import yaml

from relay import Envelope, Kind, Mode, Registry, Source, Subject, SubjectError, ValidationFailed, matches, new_id
from relay.config import Role, load_config, parse_duration
from relay.store import SqliteStore
from relay.subjects import check_pattern, pattern

SRC = Source(service="sigint", site="lake")


# -- subjects --
def test_kind_and_subject_round_trip() -> None:
    k = Kind.parse("sigint.alert.opened")
    s = k.subject("hewie")
    assert str(s) == "sigint.hewie.alert.opened"
    assert Subject.parse(str(s)) == s and s.kind == k
    assert s.rpc == "rpc.sigint.hewie.alert.opened"
    assert Subject.parse(s.rpc) == s
    assert s.dlq == "relay.dlq.sigint.hewie.alert.opened"


@pytest.mark.parametrize("bad", ["sigint.alert", "Sigint.alert.opened", "relay.x.y", "a.b.c.d", "a..b", "a.b.c d"])
def test_bad_kinds(bad: str) -> None:
    with pytest.raises(SubjectError):
        Kind.parse(bad)


def test_patterns() -> None:
    assert pattern("sigint", kind="alert") == "sigint.*.alert.*"
    assert check_pattern("sigint.*.alert.>") == "sigint.*.alert.>"
    with pytest.raises(SubjectError):
        check_pattern("sigint.>.alert")
    assert matches("sigint.*.alert.>", "sigint.lake.alert.opened")
    assert matches(">", "a.b")
    assert not matches("sigint.*.alert.>", "sigint.lake.alert")
    assert not matches("sigint.*", "sigint.lake.alert.opened")


# -- envelope --
def test_ids_sort_by_time() -> None:
    ids = [new_id() for _ in range(50)]
    assert all(len(i) == 26 for i in ids) and len(set(ids)) == 50
    assert ids[0][:10] <= ids[-1][:10]
    assert ids == sorted(ids)  # in creation order, even within one millisecond


def test_envelope_wire_format() -> None:
    env = Envelope(
        source=SRC, kind="sigint.alert.opened", data={"a": 1}, entities=["e1", "e1", "e2", ""], time=datetime(2026, 12, 20, 12, 0)
    )
    assert env.entities == ["e1", "e2"]
    assert env.time.tzinfo is UTC
    assert str(env.subject) == "sigint.lake.alert.opened"
    body = env.encode()
    assert b'"schema":1' in body and b"schema_version" not in body
    assert Envelope.decode(body) == env
    assert env.headers()["Nats-Msg-Id"] == env.id


def test_envelope_rejects_unknown_fields_and_bad_kinds() -> None:
    with pytest.raises(ValueError):
        Envelope.model_validate({"source": {"service": "x", "site": "lake"}, "kind": "a.b.c", "extra": 1})
    with pytest.raises(ValueError):
        Envelope(source=SRC, kind="nope")


def test_reply_carries_correlation_and_entities() -> None:
    alert = Envelope(source=SRC, kind="sigint.alert.opened", entities=["e1"])
    case = alert.reply("dispatch.case.opened", {"case": 1}, Source(service="dispatch", site="lake"))
    assert case.correlation == alert.id and case.entities == ["e1"]
    again = case.reply("helm.command.requested", {}, Source(service="dispatch", site="lake"))
    assert again.correlation == alert.id
    assert (case.causation, again.causation) == (alert.id, case.id)  # each names the one that directly caused it


def test_cloudevents_round_trip() -> None:
    env = Envelope(
        source=SRC,
        kind="sigint.alert.opened",
        schema=2,
        data={"x": 1},
        entities=["e1", "e2"],
        correlation="c1",
        causation="m0",
        sent=datetime.now(UTC),
    )
    ce = env.to_cloudevent()
    assert ce["type"] == "sigint.alert.opened" and ce["source"] == "/relay/lake/sigint"
    assert ce["dataschema"] == "relay:sigint.alert.opened/v2" and ce["relaycausation"] == "m0"
    back = Envelope.from_cloudevent(ce)
    assert back.model_dump() == env.model_dump()


# -- registry --
def test_registry_checks_payloads(registry: Registry) -> None:
    ok = Envelope(source=SRC, kind="demo.reading.taken", schema=1, data={"sensor": "t", "value": 1.5})
    registry.check(ok)
    bad = Envelope(source=SRC, kind="demo.reading.taken", schema=2, data={"sensor": "t", "value": "hot"})
    errs = registry.errors(bad)
    assert any("unit" in e for e in errs) and any(e.startswith("value:") for e in errs)
    with pytest.raises(ValidationFailed):
        registry.check(bad)
    assert registry.latest("demo.reading.taken") == 2


def test_registry_unknown_kinds_and_versions(registry: Registry) -> None:
    unknown = Envelope(source=SRC, kind="mystery.thing.happened", data={})
    assert registry.errors(unknown) == ["kind 'mystery.thing.happened' is not registered"]
    registry.mode = Mode.OPEN
    assert registry.errors(unknown) == []
    v9 = Envelope(source=SRC, kind="demo.reading.taken", schema=9, data={})
    assert "no schema version 9" in registry.errors(v9)[0]


def test_registry_refuses_bad_schemas(registry: Registry) -> None:
    with pytest.raises(ValueError, match="invalid JSON Schema"):
        registry.register("demo.thing.done", 1, {"type": "nonsense"})


def test_registry_persists(tmp_path: Path) -> None:
    db = tmp_path / "r.db"
    r1 = Registry(SqliteStore(db))
    r1.register("demo.thing.done", 1, {"type": "object"}, "a thing")
    r2 = Registry(SqliteStore(db))
    kd = r2.get("demo.thing.done")
    assert kd is not None and kd.description == "a thing" and kd.latest == 1


# -- config --
def test_config_from_file_and_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    f = tmp_path / "relay.yaml"
    f.write_text("""
site: hewie
topology: {role: leaf, sites: [lake], domains: {ha: {max_age: 30d}}}
bridges:
  - {name: hewie-ha, type: homeassistant, url: "ws://ha:8123/api/websocket"}
""")
    monkeypatch.setenv("RELAY_NATS_URL", "nats://a:4222,nats://b:4222")
    cfg = load_config(f)
    assert cfg.topology.role is Role.LEAF and cfg.topology.sites == ["hewie", "lake"]
    assert cfg.nats.servers == ["nats://a:4222", "nats://b:4222"]
    assert cfg.bridges[0].options == {"url": "ws://ha:8123/api/websocket"}
    assert cfg.topology.retention("ha").max_age == "30d"
    assert cfg.topology.retention("other").max_age == "7d"


def test_config_expands_environment_references(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    f = tmp_path / "relay.yaml"
    f.write_text("""
bridges:
  - name: lake-ha
    type: homeassistant
    url: "ws://${HA_HOST:-homeassistant.local}:8123/api/websocket"
    path: "${UNSET_NO_DEFAULT}"
    tags: ["${HA_HOST}"]
""")
    monkeypatch.delenv("UNSET_NO_DEFAULT", raising=False)
    monkeypatch.setenv("HA_HOST", "")
    assert load_config(f).bridges[0].options["url"] == "ws://homeassistant.local:8123/api/websocket"
    monkeypatch.setenv("HA_HOST", "192.168.4.20")
    opts = load_config(f).bridges[0].options
    assert opts["url"] == "ws://192.168.4.20:8123/api/websocket"
    assert opts["path"] == "${UNSET_NO_DEFAULT}"
    assert opts["tags"] == ["192.168.4.20"]


def test_lake_config_writes_doors_and_the_ups_as_numbers() -> None:
    from relay.bridges.influxdb import InfluxDbBridge, line

    cfg = {b.name: b for b in load_config(Path(__file__).parent.parent / "deploy" / "relay.hub.yaml").bridges}
    [route] = InfluxDbBridge(None, cfg["historian"]).routes  # type: ignore[arg-type]

    def value(state: str) -> str | None:
        data = {"entity_id": "x.y", "component": "door", "quality": "good", "new_state": {"state": state, "attributes": {}}}
        p = line(Envelope(source=Source(service="home-assistant", site="lake"), kind="ha.state.changed", data=data), route)
        return p.split(" ")[1] if p else None

    assert [value(s) for s in ("on", "off", "unlocked", "OL CHRG", "OB DISCHRG")] == [f"value={v}.0" for v in (1, 0, 0, 1, 0)]
    assert value("unavailable") is None and value("unknown") is None
    # NUT puts ALARM first while the battery wants replacing, and its flags come in any order
    for state in ("OB", "OB DISCHRG LB", "ALARM OB DISCHRG RB", "FSD OB", "ALARM FSD OB LB RB", "OB DISCHRG OVER"):
        assert value(state) == "value=0.0", state
    for state in ("OL", "ALARM OL CHRG RB", "OL CHRG LB", "OL DISCHRG", "OL BYPASS", "OL CHRG BOOST"):
        assert value(state) == "value=1.0", state
    for state in ("COOL", "OBSERVED", "ob", "FSD", "off peak"):  # only whole words
        assert value(state) is None, state


def test_lake_config_switches_off_lattice_and_historian(monkeypatch: pytest.MonkeyPatch) -> None:
    from relay.entities import no_entities, resolver_from

    hub = Path(__file__).parent.parent / "deploy" / "relay.hub.yaml"
    monkeypatch.delenv("LAKE_LATTICE", raising=False)
    monkeypatch.delenv("LAKE_HISTORIAN", raising=False)
    cfg = {b.name: b for b in load_config(hub).bridges}
    assert cfg["historian"].enabled and resolver_from(cfg["lake-ha"].options["entities"]) is not no_entities
    monkeypatch.setenv("LAKE_LATTICE", "false")
    monkeypatch.setenv("LAKE_HISTORIAN", "false")
    cfg = {b.name: b for b in load_config(hub).bridges}
    assert not cfg["historian"].enabled
    assert resolver_from(cfg["lake-ha"].options["entities"]) is no_entities
    monkeypatch.setenv("LAKE_HA_RETENTION", "7d")
    topo = load_config(hub).topology
    assert topo.retention("ha").max_age == "7d" and topo.site_buffer.max_age == "14d"


@pytest.mark.parametrize(
    ("env", "offered"),
    [
        ({}, ["homeassistant"]),
        ({"LAKE_NTFY": "true"}, ["homeassistant", "ntfy"]),
        ({"WEBPUSH_KEY": "0" * 64}, ["homeassistant", "conn"]),
    ],
)
async def test_lake_config_pages_through_home_assistant_and_offers_the_rest_only_when_set_up(
    monkeypatch: pytest.MonkeyPatch, env: dict[str, str], offered: list[str]
) -> None:
    from relay.bridges.notify import NotifyBridge, Way

    for name in ("LAKE_NTFY", "WEBPUSH_KEY"):
        monkeypatch.delenv(name, raising=False)
    for name, value in env.items():
        monkeypatch.setenv(name, value)
    hub = Path(__file__).parent.parent / "deploy" / "relay.hub.yaml"
    [cfg] = [b for b in load_config(hub).bridges if b.name == "pager"]
    pager = NotifyBridge(None, cfg)  # type: ignore[arg-type]
    assert pager.people == {"adam": [Way("homeassistant", "mobile_app_adams_phone")]} and pager.everyone == []
    assert [name for name, c in pager.channels.items() if c.open] == offered
    pager.close()


def test_the_lake_starts_no_ntfy_server_unless_asked() -> None:
    compose = Path(__file__).parent.parent / "deploy" / "docker-compose.hub.yml"
    assert yaml.safe_load(compose.read_text())["services"]["ntfy"]["profiles"] == ["ntfy"]


def test_config_refuses_reserved_domains() -> None:
    from relay.config import Config

    with pytest.raises(ValueError):
        Config.model_validate({"topology": {"domains": {"relay": {}}}})


def test_durations() -> None:
    assert parse_duration("30d").days == 30
    assert parse_duration(90).total_seconds() == 90
    with pytest.raises(ValueError):
        parse_duration("soon")


@pytest.mark.parametrize(("role", "house"), [("hub", "lake"), ("leaf", "hewie")])
def test_the_scheduled_loaders_are_the_ones_run_by_hand(role: str, house: str) -> None:
    """The same command as the one-shot, every 10 minutes and without the ontology, and only once somebody asks for it."""
    import yaml

    deploy = Path(__file__).parent.parent / "deploy"
    services = yaml.safe_load((deploy / f"docker-compose.{role}.yml").read_text())["services"]
    names = ["ha-registry", "entity-service"] if role == "hub" else ["ha-registry"]
    assert {f"{n}-sync" for n in names} == {n for n, s in services.items() if s.get("profiles") == ["loaders"]}
    for name in names:
        by_hand, sync = services[name]["entrypoint"], services[f"{name}-sync"]
        if "--ontology" in by_hand:
            at = by_hand.index("--ontology")
            by_hand = by_hand[:at] + by_hand[at + 2 :]
        assert sync["entrypoint"] == [*by_hand, "--every", "10m"]
        assert sync["volumes"] == services[name]["volumes"] and sync["restart"] == "unless-stopped"
        assert sync["healthcheck"] == {"disable": True}  # the image's asks for Relay's API, which isn't there
    example = (deploy / f"{role}.env.example").read_text()
    assert "\nCOMPOSE_PROFILES=\n" in example and "loaders" in example


@pytest.mark.parametrize(("role", "house"), [("hub", "lake"), ("leaf", "hewie")])
def test_registry_loader_uses_its_houses_addresses(role: str, house: str) -> None:
    """The one-shot loader asks the Home Assistant and writes to the Lattice that the house's bridge uses."""
    import yaml

    deploy = Path(__file__).parent.parent / "deploy"
    loader = yaml.safe_load((deploy / f"docker-compose.{role}.yml").read_text())["services"]["ha-registry"]
    bridges = yaml.safe_load((deploy / f"relay.{role}.yaml").read_text())["bridges"]
    bridge = next(b for b in bridges if b["name"] == f"{house}-ha")
    args = loader["entrypoint"]
    assert args[args.index("--house") + 1] == house and bridge["entities"]["ref"] == f"{house}/{{ref}}"
    assert args[args.index("--ha") + 1] == bridge["url"]
    assert args[args.index("--lattice") + 1] == bridge["entities"]["lattice"]
    assert loader["profiles"] == ["tools"]  # never started by a plain `up`
    source, target = loader["volumes"][0].split(":")[:2]
    paths = [args[1]]
    if role == "hub":  # which owns the ontology: a leaf's older checkout must not replace it
        paths.append(args[args.index("--ontology") + 1])
    else:
        assert "--ontology" not in args
    for path in paths:
        assert (deploy / source / Path(path).relative_to(target)).is_file()
