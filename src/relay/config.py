"""Configuration: one YAML file per node, with environment overrides.

Every deployment defines its own sites and domains here, the way a Lattice namespace defines its ontology. See
``deploy/relay.example.yaml`` and ``docs/reference/configuration.md``.
"""

from __future__ import annotations

import os
import re
from datetime import timedelta
from enum import StrEnum
from fnmatch import fnmatchcase
from pathlib import Path
from typing import Any

import httpx
import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from .registry import Mode
from .subjects import RESERVED_DOMAINS, check_pattern, check_token

# What a client of another piece keeps open. An idle connection goes before the 5 seconds a piece keeps its end (uvicorn's
# default), or a request can go out as the piece hangs up, and is lost.
KEPT = httpx.Limits(max_connections=100, max_keepalive_connections=20, keepalive_expiry=2.0)
_DURATION = re.compile(r"^(\d+)([smhdw])$")
_UNITS = {"s": "seconds", "m": "minutes", "h": "hours", "d": "days", "w": "weeks"}


def parse_duration(text: str | int | float) -> timedelta:
    """``30s``, ``15m``, ``12h``, ``7d``, ``2w``, or a number of seconds."""
    if isinstance(text, int | float):
        return timedelta(seconds=text)
    m = _DURATION.match(text.strip())
    if not m:
        raise ValueError(f"duration {text!r} must look like 30s, 15m, 12h, 7d or 2w")
    return timedelta(**{_UNITS[m.group(2)]: int(m.group(1))})


_SIZE = re.compile(r"^(\d+(?:\.\d+)?)\s*(B|K|KB|KIB|M|MB|MIB|G|GB|GIB|T|TB|TIB)?$")


def parse_size(text: object) -> int:
    """``500MB``, ``3GB``, ``1.5G`` (thousands, as NATS's own ``G``), ``2GiB`` (1024s), or a number of bytes."""
    if isinstance(text, int):
        return text
    if not isinstance(text, str):
        raise ValueError(f"size {text!r} must look like 500MB, 3GB or 2GiB, or be a number of bytes")
    if text.strip() == "-1":  # no limit
        return -1
    m = _SIZE.match(text.strip().upper())
    if not m:
        raise ValueError(f"size {text!r} must look like 500MB, 3GB or 2GiB, or be a number of bytes")
    unit = m.group(2) or "B"
    base = 1024 if unit.endswith("IB") else 1000
    return int(float(m.group(1)) * float(base ** "BKMGT".index(unit[0])))


class Role(StrEnum):
    HUB = "hub"
    LEAF = "leaf"
    STANDALONE = "standalone"


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class NatsConfig(Model):
    servers: list[str] = Field(default_factory=lambda: ["nats://127.0.0.1:4222"])
    creds: str | None = None
    user: str | None = None
    password: str | None = None
    token: str | None = None
    name: str | None = None


class Retention(Model):
    max_age: str = "7d"
    max_bytes: int = -1  # no limit; past it the stream drops its own oldest messages. A size such as 3GB is fine
    # Messages kept of each subject, which is one kind of one site: past it, that site's own oldest go and nobody else's
    max_msgs_per_subject: int = -1
    replicas: int = 1

    @field_validator("max_msgs_per_subject")
    @classmethod
    def _count(cls, v: int) -> int:
        if v < 1 and v != -1:
            raise ValueError("max_msgs_per_subject must be more than zero, or -1 for no limit")
        return v

    @field_validator("max_bytes", mode="before")
    @classmethod
    def _size(cls, v: object) -> int:
        n = parse_size(v)
        if n < 1 and n != -1:
            raise ValueError("max_bytes must be more than zero, or -1 for no limit")
        return n

    @field_validator("max_age")
    @classmethod
    def _age(cls, v: str) -> str:
        parse_duration(v)
        return v


class Topology(Model):
    """Where this node sits. A hub keeps one stream per domain, sourced from every site's local stream."""

    role: Role = Role.STANDALONE
    hub_site: str | None = None
    sites: list[str] = Field(default_factory=list)
    domains: dict[str, Retention] = Field(default_factory=dict)
    defaults: Retention = Field(default_factory=Retention)
    site_buffer: Retention = Field(default_factory=lambda: Retention(max_age="14d"))
    # Dead letters, at a site and at the hub; without it they keep the site buffer's and the defaults' limits
    dead_letters: Retention | None = None
    # A hub only: the domains that carry readings. A site can have a second link for the hub's copies of them, so that after
    # an outage what happens now doesn't wait behind them
    readings: list[str] = Field(default_factory=list)
    # A leaf only: what it also keeps from the hub, as ``<domain>.*.<kind>.<event>`` patterns
    from_hub: list[str] = Field(default_factory=list)

    @field_validator("from_hub")
    @classmethod
    def _from_hub(cls, v: list[str]) -> list[str]:
        for p in v:
            check_pattern(p)
            parts = p.split(".")
            if len(parts) != 4 or parts[0] == "*" or parts[1] != "*" or ">" in parts:
                raise ValueError(f"from_hub pattern {p!r} must be <domain>.*.<kind>.<event>")
        return v

    @field_validator("sites")
    @classmethod
    def _sites(cls, v: list[str]) -> list[str]:
        return [check_token(s, "site") for s in v]

    @field_validator("domains")
    @classmethod
    def _domains(cls, v: dict[str, Retention]) -> dict[str, Retention]:
        for d in v:
            check_token(d, "domain")
            if d in RESERVED_DOMAINS:
                raise ValueError(f"domain {d!r} is reserved")
        return v

    def retention(self, domain: str) -> Retention:
        return self.domains.get(domain, self.defaults)


class RegistryConfig(Model):
    mode: Mode = Mode.STRICT
    paths: list[str] = Field(default_factory=list)


class HttpConfig(Model):
    host: str = "0.0.0.0"
    port: int = 8096
    token: str | None = None
    console: bool = True  # serve the terminal console at /; without it, / is the web page
    console_sign_in: bool = True  # ask a browser for the token before it opens the console, when there is one
    consoles: int = Field(8, ge=1)  # how many can be open at once: each is a process of its own


class May(StrEnum):
    """What ``sign_in.roles`` can let a group change. Anyone who signed in may read, and change how they are reached."""

    WATCH = "watch"  # which pieces Relay watches, and how long each may be quiet
    KINDS = "kinds"  # the kinds of message and their schemas
    SEND = "send"  # send a message in the name of a service
    SITES = "sites"  # get a code for a new site, and let it in


class SignInConfig(Model):
    """The OpenID Connect provider that people sign in with. Badge's door at the gateway passes their token on."""

    issuer: str
    audience: list[str] = Field(min_length=1)  # the client id that Ops OS has there
    roles: dict[str, list[May]] = Field(default_factory=dict)  # group -> what it may change. A group not listed changes nothing
    name_claim: str = "preferred_username"
    roles_claim: str = "groups"
    timeout: float = Field(5.0, gt=0)


class ComponentLimits(Model):
    stale_after: str = "1h"
    expire_after: str = "6h"

    @field_validator("stale_after", "expire_after")
    @classmethod
    def _dur(cls, v: str) -> str:
        parse_duration(v)
        return v


class StateRoute(Model):
    """Which messages set components, and where in the payload each part is (dotted paths)."""

    match: str = "ha.*.state.changed"
    ref: str = "entity_id"
    value: str = "new_state.state"
    component: str = "component"
    quality: str = "quality"
    attributes: str | None = "new_state.attributes"
    changed: str | None = "new_state.last_changed"
    default_component: str = "state"
    stale_after: str = "1h"
    expire_after: str = "6h"
    components: dict[str, ComponentLimits] = Field(default_factory=dict)

    @field_validator("stale_after", "expire_after")
    @classmethod
    def _dur(cls, v: str) -> str:
        parse_duration(v)
        return v

    def limits(self, component: str) -> tuple[float, float]:
        """``(stale_after, expire_after)`` in seconds for one component."""
        c = self.components.get(component)
        stale, expire = (c.stale_after, c.expire_after) if c else (self.stale_after, self.expire_after)
        return parse_duration(stale).total_seconds(), parse_duration(expire).total_seconds()


class StateConfig(Model):
    """The last-value view (``RELAY_STATE``) and source liveness (``RELAY_SOURCES``)."""

    enabled: bool = True
    routes: list[StateRoute] = Field(default_factory=lambda: [StateRoute()])
    heartbeat: str = "30s"

    @field_validator("heartbeat")
    @classmethod
    def _dur(cls, v: str) -> str:
        parse_duration(v)
        return v


class SiteLiveness(Model):
    """One site's own limits; what is left out comes from ``liveness``."""

    interval: str | None = None
    grace: int | None = Field(None, ge=1)

    @field_validator("interval")
    @classmethod
    def _dur(cls, v: str | None) -> str | None:
        if v is not None:
            _positive(v)
        return v


class LivenessConfig(Model):
    """Site liveness: every node says it is there each ``interval``; the hub calls a site quiet after ``grace``
    heartbeats in a row are missed."""

    enabled: bool = True
    interval: str = "20s"
    grace: int = Field(2, ge=1)
    sites: dict[str, SiteLiveness] = Field(default_factory=dict)

    @field_validator("interval")
    @classmethod
    def _dur(cls, v: str) -> str:
        _positive(v)
        return v

    def limits(self, site: str) -> tuple[float, int]:
        """``(interval in seconds, grace)`` for one site."""
        s = self.sites.get(site) or SiteLiveness()
        return parse_duration(s.interval or self.interval).total_seconds(), s.grace or self.grace


class ThingMode(Model):
    """Which readings are the operating mode of one thing, such as a well or a room (#344)."""

    ref: str  # as a state route finds it; with ``*`` one line covers every well's
    of: str | None = None  # the Lattice id of the thing; left out, the first one that the reading itself names
    options: str = "new_state.attributes.options"  # where in its payload the names it chooses from are
    names: list[str] = Field(default_factory=list)  # those names, for a source that doesn't say them

    @model_validator(mode="after")
    def _one(self) -> ThingMode:
        if self.of and any(c in self.ref for c in "*?["):
            raise ValueError(f"modes: {self.ref!r} may be many readings, so they can't all be the mode of {self.of}")
        return self

    def says(self, ref: object, entity: str) -> bool:
        """Whether the reading ``ref`` is the mode of ``entity``."""
        return fnmatchcase(str(ref), self.ref) and self.of in (None, entity)


class ModeSource(Model):
    """Which reading is a site's operating mode: ``ref`` as a state route finds it (``input_select.house_mode``); and which are
    the modes of single ``things`` there."""

    ref: str | None = None
    options: str = "new_state.attributes.options"  # where in its payload the names it chooses from are
    things: list[ThingMode] = Field(default_factory=list)

    @model_validator(mode="after")
    def _some(self) -> ModeSource:
        if self.ref is None and not self.things:
            raise ValueError("modes: a site needs a ref, the reading that is its mode, or things that have one")
        return self


class SpaceConfig(Model):
    """When this node says it is running out of room, while messages are still being stored."""

    path: str = "."  # any folder on the disk NATS keeps its streams on
    min_free: int = 1_000_000_000  # say so when the disk has less than this left; 0 never does
    max_store: int | None = None  # NATS's max_file_store, which Relay can't read; say so at 80% of it

    @field_validator("min_free", "max_store", mode="before")
    @classmethod
    def _size(cls, v: object) -> int | None:
        if v is None:
            return None
        n = parse_size(v)
        if n < 0:
            raise ValueError("a size can't be less than zero")
        return n


class PieceWatch(Model):
    """One piece of Ops OS to watch: at ``url``, or at a leaf a ``site`` by its heartbeats. With neither it is ``nats``,
    this node's own connection."""

    enabled: bool = True
    url: str | None = None
    path: str = "/healthz"
    site: str | None = None
    after: str | None = None  # how long it may give no good answer, when it isn't ``pieces.after``
    page: list[str] = Field(default_factory=list)  # people Relay pages itself, for what Dispatch can't page about
    title: str | None = None  # its name on a page, when it isn't the key
    means: str = ""  # what doesn't work while it is stopped, said on the page

    @field_validator("after")
    @classmethod
    def _dur(cls, v: str | None) -> str | None:
        if v is not None:
            _positive(v)
        return v


class PiecesConfig(Model):
    """Which pieces this node watches, and how patiently (``pieces.py``)."""

    every: str = "15s"
    after: str = "2m"
    watch: dict[str, PieceWatch] = Field(default_factory=dict)

    @field_validator("every", "after")
    @classmethod
    def _dur(cls, v: str) -> str:
        _positive(v)
        return v

    @field_validator("watch")
    @classmethod
    def _names(cls, v: dict[str, PieceWatch]) -> dict[str, PieceWatch]:
        for name, w in v.items():
            check_token(name, "piece")
            if w.url and w.site:
                raise ValueError(f"{name}: give a url or a site, not both")
            if not w.url and not w.site and name != "nats":
                raise ValueError(f"{name}: needs a url, or at a leaf a site. Only nats is watched without either")
            if name == "nats" and (w.url or w.site):
                raise ValueError("nats is this node's own connection: it takes no url or site")
            if not w.url and not w.page:
                raise ValueError(f"{name}: needs page, the people to tell: no message can say that messages have stopped")
        return v


def _positive(v: str) -> None:
    if parse_duration(v).total_seconds() <= 0:
        raise ValueError(f"duration {v!r} must be more than zero")


class BridgeConfig(BaseModel):
    """One bridge instance. ``type`` names the plug-in; every other key is the plug-in's own."""

    model_config = ConfigDict(extra="allow")

    name: str
    type: str
    enabled: bool = True

    @property
    def options(self) -> dict[str, Any]:
        return dict(self.model_extra or {})

    @property
    def pages(self) -> bool:
        """Whether this Relay can page people through it: one without routes delivers what the node says itself."""
        routes = self.options.get("routes") or []
        return self.enabled and self.type == "notify" and (not routes or any(r.get("page") for r in routes))


class JoinsConfig(Model):
    """A hub only: new sites can join with a code and a person's yes (``joins.py``)."""

    people: list[str] = Field(min_length=1)  # who may ask for a site and let it in, besides a group with ``sites``
    address: str  # how a new machine reaches this one, without a port
    port: int = Field(8097, ge=1, le=65535)
    command: str  # the line to run on a new machine, up to the address and the code
    tell: dict[str, str] = Field(default_factory=dict)  # what a machine with a code is told, for whatever runs there
    code_lasts: str = "24h"

    @field_validator("code_lasts")
    @classmethod
    def _dur(cls, v: str) -> str:
        _positive(v)
        return v

    @field_validator("people")
    @classmethod
    def _only_people(cls, v: list[str]) -> list[str]:
        if bad := [p for p in v if ":" in p or not p.strip()]:
            raise ValueError(f"joins.people has {', '.join(bad) or 'a name that is empty'}: only a person can let a site in")
        return v


class Config(Model):
    deployment: str = "relay"
    site: str = "local"
    service: str = "relay"
    namespace: str | None = None  # the project this site is part of: a namespace in Lattice
    exercise: bool = False  # the site isn't real
    nats: NatsConfig = Field(default_factory=NatsConfig)
    store: str = "sqlite:///relay.db"
    registry: RegistryConfig = Field(default_factory=RegistryConfig)
    topology: Topology = Field(default_factory=Topology)
    http: HttpConfig = Field(default_factory=HttpConfig)
    sign_in: SignInConfig | None = None  # people, by their own sign-in, beside whoever has http.token
    state: StateConfig = Field(default_factory=StateConfig)
    liveness: LivenessConfig = Field(default_factory=LivenessConfig)
    space: SpaceConfig = Field(default_factory=SpaceConfig)
    modes: dict[str, ModeSource] = Field(default_factory=dict)  # a hub's: each site's operating mode
    pieces: PiecesConfig = Field(default_factory=PiecesConfig)
    joins: JoinsConfig | None = None  # a hub's: how new sites get in
    bridges: list[BridgeConfig] = Field(default_factory=list)

    @field_validator("site", "service")
    @classmethod
    def _tok(cls, v: str) -> str:
        return check_token(v)

    def _pager(self) -> BridgeConfig | None:
        return next((b for b in self.bridges if b.pages), None)

    @model_validator(mode="after")
    def _project(self) -> Config:
        """Left out, it is the namespace that the bridges look things up in, when that is one."""
        named = {b.options["entities"].get("namespace") for b in self.bridges if isinstance(b.options.get("entities"), dict)}
        if not self.namespace and len(named - {None, ""}) == 1:
            self.namespace = str((named - {None, ""}).pop())
        return self

    @model_validator(mode="after")
    def _topology(self) -> Config:
        t = self.topology
        if self.site not in t.sites:
            t.sites.insert(0, self.site)
        if t.role is not Role.LEAF and t.hub_site is None:
            t.hub_site = self.site
        if t.from_hub:
            if t.role is not Role.LEAF:
                raise ValueError("topology.from_hub is for a leaf: a hub already has every site's messages")
            if t.hub_site is None:
                raise ValueError("topology.from_hub needs topology.hub_site, the hub to read them from")
            if missing := {p.split(".")[0] for p in t.from_hub} - set(t.domains):
                raise ValueError(f"topology.from_hub names domains not in topology.domains: {sorted(missing)}")
            if t.hub_site not in t.sites:
                t.sites.append(t.hub_site)
        if t.readings:
            if t.role is Role.LEAF:
                raise ValueError("topology.readings is for a hub, which copies every site's messages: a leaf has none to copy")
            if missing := set(t.readings) - set(t.domains):
                raise ValueError(f"topology.readings names domains not in topology.domains: {sorted(missing)}")
        if self.joins and t.role is not Role.HUB:
            raise ValueError("joins is for a hub: a site joins there")
        if unknown := set(self.liveness.sites) - set(t.sites):
            raise ValueError(f"liveness.sites names sites not in topology.sites: {sorted(unknown)}")
        if unknown := set(self.modes) - set(t.sites):
            raise ValueError(f"modes names sites not in topology.sites: {sorted(unknown)}")
        if self.modes and t.role is Role.LEAF:
            raise ValueError("modes is for the hub, which says every site's: a leaf has none")
        if self.modes and not self.state.enabled:
            raise ValueError("modes needs state.enabled: a mode is one of the readings state.routes finds")
        watched = {name: w for name, w in self.pieces.watch.items() if w.enabled}
        for name, w in watched.items():
            if t.role is Role.LEAF and not w.page:
                raise ValueError(f"pieces.watch.{name} needs page: only the hub's word on a piece is stored for Dispatch")
            if w.site and (t.role is not Role.LEAF or w.site != t.hub_site):
                raise ValueError(f"pieces.watch.{name}: a site is watched so by a leaf, and only its hub. A hub uses liveness")
        if any(w.page for w in watched.values()) and not any(b.pages for b in self.bridges):
            raise ValueError("pieces.watch has people to page, and there is no notify bridge that could")
        if any(b.enabled and b.type == "notify" and b.options.get("from_hub") for b in self.bridges) and (
            t.role is not Role.LEAF or t.hub_site is None
        ):
            raise ValueError("from_hub on a notify bridge is for a leaf that names its topology.hub_site")
        if any(b.enabled and b.type == "notify" and b.options.get("from_hub") for b in self.bridges if b is not self._pager()):
            raise ValueError("from_hub is for the first notify bridge with a page route, which is the one that pages people")
        names = [b.name for b in self.bridges]
        if len(names) != len(set(names)):
            raise ValueError("bridge names must be unique")
        return self


ENV = {
    "RELAY_SITE": ("site",),
    "RELAY_SERVICE": ("service",),
    "RELAY_STORE": ("store",),
    "RELAY_TOKEN": ("http", "token"),
    "RELAY_CONSOLE_SIGN_IN": ("http", "console_sign_in"),
    "RELAY_PORT": ("http", "port"),
    "RELAY_NATS_CREDS": ("nats", "creds"),
    "RELAY_NATS_USER": ("nats", "user"),
    "RELAY_NATS_PASSWORD": ("nats", "password"),
}


_ENV_REF = re.compile(r"\$\{([A-Za-z_][A-Za-z0-9_]*)(?::-([^}]*))?\}")


def expand_env(value: Any) -> Any:
    """Replace ``${VAR}`` and ``${VAR:-default}`` in every string of a loaded config with the environment's value.

    As in the shell, ``:-`` uses the default when the variable is unset or empty.
    A ``${VAR}`` that isn't set and has no default is left as written, so the mistake shows where it is used.
    """
    if isinstance(value, str):

        def sub(m: re.Match[str]) -> str:
            name, default = m.group(1), m.group(2)
            if os.environ.get(name):
                return os.environ[name]
            if default is not None:
                return default
            return os.environ.get(name, m.group(0))

        return _ENV_REF.sub(sub, value)
    if isinstance(value, dict):
        return {k: expand_env(v) for k, v in value.items()}
    if isinstance(value, list):
        return [expand_env(v) for v in value]
    return value


class ConfigError(ValueError):
    """A config that doesn't load. It says where, and never what was there: that may be a password."""


def _read(path: Path) -> dict[str, Any]:
    at = ""
    try:
        raw = yaml.safe_load(path.read_text()) or {}
        if isinstance(raw, dict):
            return raw
    except (yaml.YAMLError, ValueError) as e:  # ValueError: a date or number that isn't one, or not UTF-8
        if isinstance(e, yaml.MarkedYAMLError) and e.problem_mark:
            at = f" at line {e.problem_mark.line + 1}, column {e.problem_mark.column + 1}"
        raw = None
    raise ConfigError(f"{path}: this isn't valid YAML{at}" if raw is None else f"{path}: this should be a mapping of settings")


def _check_token(of: Any, at: str, key: str = "token") -> None:
    """A secret whose variable is unset or empty is an error: left as written, or empty, it would let anyone in.

    ``${VAR:-}`` asks for no secret.
    """
    token = of.get(key) if isinstance(of, dict) else None
    if not isinstance(token, str):
        return
    for m in _ENV_REF.finditer(token):
        if m.group(2) is None and not os.environ.get(m.group(1)):
            raise ConfigError(f"{at} is {m.group(0)}, and that variable isn't set")


def load_config(path: str | Path | None = None, **overrides: Any) -> Config:
    """Read ``path`` (or ``$RELAY_CONFIG``), expand ``${VAR}`` in it, apply ``RELAY_*`` variables, then ``overrides``."""
    named = "--config" if path else "$RELAY_CONFIG"
    path = path or os.environ.get("RELAY_CONFIG")
    raw: dict[str, Any] = {}
    if path:
        if not Path(path).exists() or Path(path).is_dir():  # on its defaults it would run without the token the file asks for
            raise ConfigError(
                f"{named} names a config file that isn't there: {path}. Correct the path, or leave {named} empty "
                "to run without a file"
            )
        raw = _read(Path(path))
        if not os.environ.get("RELAY_TOKEN"):  # it wins over the file, whose token isn't used then
            _check_token(raw.get("http"), "http.token")
        if "RELAY_NATS_PASSWORD" not in os.environ:  # it wins over the file too
            _check_token(raw.get("nats"), "nats.password", "password")
        _check_token(raw.get("nats"), "nats.token")
        bridges = raw.get("bridges")
        for b in bridges if isinstance(bridges, list) else []:
            if isinstance(b, dict) and b.get("type") == "webhook" and b.get("enabled", True):
                _check_token(b, f"the token of webhook {b.get('name')}")
        raw = expand_env(raw)
    for var, keys in ENV.items():
        if var in os.environ:
            node = raw
            for k in keys[:-1]:
                node[k] = node.get(k) or {}
                node = node[k]
                if not isinstance(node, dict):
                    raise ConfigError(f"{path}: {k} should be a mapping of settings")
            if var == "RELAY_TOKEN" and not os.environ[var]:
                continue  # empty is the same as unset: it must not turn off the token the file asks for
            node[keys[-1]] = os.environ[var]
    if "RELAY_NATS_URL" in os.environ:
        raw["nats"] = raw.get("nats") or {}
        if not isinstance(raw["nats"], dict):
            raise ConfigError(f"{path}: nats should be a mapping of settings")
        raw["nats"]["servers"] = os.environ["RELAY_NATS_URL"].split(",")
    raw.update({k: v for k, v in overrides.items() if v is not None})
    try:
        return Config.model_validate(raw)
    except ValidationError as e:
        # a key up to its first colon: in ``{password:secret}``, with no space, YAML reads both as the key
        where = [
            (".".join(str(k).split(":")[0] for k in x["loc"]), x["msg"]) for x in e.errors(include_input=False, include_url=False)
        ]
        why = "; ".join(f"{at}: {msg}" if at else msg for at, msg in where)
    raise ConfigError(f"{path or 'the config'}: {why}")
