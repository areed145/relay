"""The HTTP API and the console, served by ``relay serve`` (default port 8096).

The terminal console is served at ``/`` (:mod:`relay.terminal`) and the web page at ``/web``. Every route except those,
``/healthz`` and ``/hooks/*`` needs ``Authorization: Bearer <RELAY_TOKEN>`` when a token is set, or a person's own sign-in when
``sign_in`` is set (:mod:`relay.signin`).
Webhooks carry their own tokens, and the terminal console signs a browser in with the same one.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import sys
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from datetime import datetime
from importlib.resources import files
from typing import Annotated, Any

import httpx
from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response, StreamingResponse
from pydantic import BaseModel, Field

from . import __version__
from .bridges import Bridge, build
from .bridges.notify import NotifyBridge
from .bridges.webhook import WebhookBridge
from .client import RelayError
from .config import Config, May
from .envelope import Envelope
from .reach import Changed, NoAnswer, TooSoon
from .registry import ValidationFailed
from .service import RelayService
from .signin import Adder, Caller, Door, Watcher, needs, only_shared
from .subjects import SubjectError, check_pattern

log = logging.getLogger("relay.app")

# The console's brand files, served at /static/<name>.
_STATIC = {"logo.svg": "image/svg+xml", "favicon.svg": "image/svg+xml"}


Project = Annotated[str | None, Query(min_length=1, description="Only of this project, as GET /api/projects names it")]


class PublishIn(BaseModel):
    kind: str = Field(examples=["demo.reading.taken"])
    data: Any = Field(default=None, examples=[{"sensor": "t1", "value": 21.5}])
    service: str = "http"
    entities: list[str] = Field(default_factory=list)
    correlation: str | None = None
    causation: str | None = Field(default=None, description="The id of the message that directly caused this one")
    time: datetime | None = None
    schema_version: int | None = Field(default=None, alias="schema")
    durable: bool = True


class KindIn(BaseModel):
    version: int = Field(ge=1)
    schema_: dict[str, Any] = Field(alias="schema")
    description: str = ""


class ValidateIn(BaseModel):
    kind: str
    data: Any = None
    schema_version: int | None = Field(default=None, alias="schema")


class WayIn(BaseModel):
    channel: str = Field(examples=["ntfy"])
    address: str = Field(max_length=1500, examples=["northfield-jo"])
    when: str = Field("always", description="`always`, `failed` (no way above took it) or `unanswered` (nobody answered)")


class WaysIn(BaseModel):
    ways: list[WayIn]


class ReachTestIn(BaseModel):
    by: str | None = None
    channel: str
    address: str


class ArrivedIn(BaseModel):
    by: str | None = None
    test: str


class PieceChangeIn(BaseModel):
    on: bool = Field(True, description="Whether anyone is told when it stops")
    after_s: float | None = Field(None, description="Seconds it may give no good answer: 30 to 86400. Left out: the config's")


class InviteIn(BaseModel):
    site: str = Field(examples=["barn"], description="The new site's name, for good: it is in every message from there")


class ApproveIn(BaseModel):
    check: str = Field(description="The `check` beside what the person saw: 409 if it asks for something else by now")


class RefuseIn(BaseModel):
    reason: str = Field("", description="The new machine shows it")


class DoneIn(BaseModel):
    problem: str | None = Field(None, description="Why the hub didn't take the site. Left out: it did")


class Runtime:
    """What a running node holds: the service, its bridges and their tasks."""

    def __init__(self, cfg: Config, service: RelayService | None = None) -> None:
        self.cfg = cfg
        self.service = service or RelayService(cfg)
        self.bridges: dict[str, Bridge] = {}
        self.tasks: list[asyncio.Task[None]] = []

    async def start(self, *, bridges: bool = True, streams: bool = True, guard: bool = True) -> None:
        await self.service.start(streams=streams, guard=guard)
        for bc in self.cfg.bridges:
            if not bc.enabled or not bridges:
                continue
            b = build(self.service.relay, bc)
            b.liveness = self._liveness
            b.store = self.service.registry.store
            if isinstance(b, NotifyBridge) and self.service.pager is None and (not b.routes or any(r.page for r in b.routes)):
                self.service.pager = b
            self.bridges[bc.name] = b
            self.tasks.append(asyncio.create_task(self._run(b), name=f"bridge-{bc.name}"))
        if self.service.pager is not None and self.service.pager.from_hub:
            self.tasks.append(asyncio.create_task(self.service.reach().follow(self.service.relay), name="reach-from-hub"))
        if self.bridges and self.cfg.state.enabled:
            self.tasks.append(asyncio.create_task(self._heartbeat(), name="bridge-heartbeat"))

    async def _liveness(self, service: str, status: str, reason: str | None) -> None:
        try:
            await self.service.report_source(service, status, reason)
        except Exception as e:  # liveness must never stop a bridge
            log.warning("could not record %s as %s: %s", service, status, e)

    async def _heartbeat(self) -> None:
        """Refresh every online bridge's heartbeat; a source that stops being refreshed reads as offline."""
        while True:
            await asyncio.sleep(self.service.heartbeat)
            for b in self.bridges.values():
                if b.status == "online":
                    await self._liveness(b.service, "online", None)

    async def _run(self, b: Bridge) -> None:
        if not b.reports_liveness:
            await b.online()
        try:
            await b.run()
        except asyncio.CancelledError:
            raise
        except Exception as e:
            log.exception("bridge %s stopped", b.name)
            await b.offline(f"stopped: {e}"[:200])

    async def stop(self) -> None:
        for b in self.bridges.values():
            if b.status == "online":
                await b.offline("relay stopped")
        for t in self.tasks:
            t.cancel()
        for t in self.tasks:
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await t
        try:
            await self.service.stop()  # lets a page that is being sent finish
        finally:
            for b in self.bridges.values():
                if isinstance(b, NotifyBridge):
                    b.close()


def _serve_terminal(app: FastAPI, cfg: Config) -> bool:
    """Serve the terminal console at ``/``, over this node's own API: with the person's own sign-in where the gateway sends one.
    False when it can't be."""
    if not cfg.http.console:
        return False
    try:
        from .terminal import Person, ends, mount
        from .tui import MOVED, TABS
    except ImportError as e:
        log.warning("the terminal console needs the tui extra (%s); serving the web page only", e)
        return False
    host = {"0.0.0.0": "127.0.0.1", "::": "::1"}.get(cfg.http.host, cfg.http.host)
    url = f"http://{f'[{host}]' if ':' in host else host}:{cfg.http.port}"

    async def brought(token: str) -> Person | None:
        who = await app.state.door.who(f"Bearer {token}")
        return Person(who.name, {"RELAY_TOKEN": token}, ends(token)) if who.name else None

    mount(
        app,
        piece="relay",
        command=[sys.executable, "-m", "relay", "--url", url],
        env={"RELAY_TOKEN": cfg.http.token} if cfg.http.token else {},
        token=cfg.http.token,
        sign_in=cfg.http.console_sign_in,
        brought=brought if cfg.sign_in else None,
        tabs=[*TABS, *MOVED],
        limit=cfg.http.consoles,
    )
    return True


def create_app(
    cfg: Config, runtime: Runtime | None = None, *, start: bool = True, transport: httpx.AsyncBaseTransport | None = None
) -> FastAPI:
    """``transport`` is how the sign-in provider is asked; tests give their own."""
    rt = runtime or Runtime(cfg)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        if start:
            await rt.start()
        try:
            yield
        finally:
            if start:
                await rt.stop()

    app = FastAPI(
        title="Relay",
        version=__version__,
        lifespan=lifespan,
        description="The messaging layer: envelopes, subjects, schemas and bridges on NATS JetStream.",
    )
    app.state.runtime = rt
    svc = rt.service

    app.state.door = Door(cfg.http.token, cfg.sign_in, transport)
    guarded, own_machine = [Depends(needs())], [Depends(only_shared)]

    @app.get("/healthz", include_in_schema=False)
    async def healthz() -> dict[str, Any]:
        if not svc.relay.connected:
            raise HTTPException(503, "not connected to NATS")
        room = await svc.space.look()  # still 200 when low: it works, and a restart would not help
        return {"ok": not room.low, "site": cfg.site} | ({"detail": room.summary} if room.low else {})

    @app.get("/web", response_class=HTMLResponse, include_in_schema=False)
    async def web() -> str:
        return files("relay").joinpath("static/console.html").read_text()

    if not _serve_terminal(app, cfg):

        @app.get("/", include_in_schema=False)
        async def console() -> Response:
            return RedirectResponse("web")

    @app.get("/static/{name}", include_in_schema=False)
    async def static(name: str) -> Response:
        if name not in _STATIC:
            raise HTTPException(404)
        return Response(files("relay").joinpath(f"static/{name}").read_bytes(), media_type=_STATIC[name])

    @app.get("/api/info", dependencies=guarded)
    async def info() -> dict[str, Any]:
        return svc.info() | {"version": __version__, "bridges": [b.describe() for b in rt.bridges.values()]}

    # -- registry --
    @app.get("/api/kinds", dependencies=guarded)
    async def kinds() -> list[dict[str, Any]]:
        return svc.kinds()

    @app.get("/api/kinds/{kind}", dependencies=guarded)
    async def kind(kind: str) -> dict[str, Any]:
        k = svc.kind(kind)
        if k is None:
            raise HTTPException(404, f"kind {kind!r} is not registered")
        return k

    @app.get("/api/kinds/{kind}/schema", dependencies=guarded)
    async def kind_schema(kind: str, version: int | None = Query(None, ge=1)) -> dict[str, Any]:
        """One version's JSON Schema (default the latest), with ``$id`` ``relay:<kind>/v<n>``."""
        s = svc.schema(kind, version)
        if s is None:
            raise HTTPException(404, f"kind {kind!r} has no schema version {version or 'at all'}")
        return s

    @app.put("/api/kinds/{kind}", dependencies=[Depends(needs(May.KINDS))])
    async def register(kind: str, body: KindIn) -> dict[str, Any]:
        try:
            # off the loop: a store that doesn't answer must not stop the messages
            return await asyncio.to_thread(svc.register_kind, kind, body.version, body.schema_, body.description)
        except (ValueError, SubjectError) as e:
            raise HTTPException(422, str(e)) from e

    @app.post("/api/validate", dependencies=guarded)
    async def validate(body: ValidateIn) -> dict[str, Any]:
        try:
            return svc.validate(body.kind, body.data, body.schema_version)
        except (ValueError, SubjectError) as e:
            raise HTTPException(422, str(e)) from e

    # -- messages --
    @app.post("/api/publish", dependencies=[Depends(needs(May.SEND))])
    async def publish(body: PublishIn) -> dict[str, Any]:
        try:
            env = await svc.publish(
                body.kind,
                body.data,
                service=body.service,
                entities=body.entities,
                correlation=body.correlation,
                causation=body.causation,
                time=body.time,
                schema=body.schema_version,
                durable=body.durable,
            )
        except ValidationFailed as e:
            raise HTTPException(422, {"kind": e.kind, "errors": e.errors}) from e
        except (ValueError, SubjectError) as e:
            raise HTTPException(422, str(e)) from e
        except RelayError as e:
            raise HTTPException(503, str(e)) from e
        return {"id": env.id, "subject": str(env.subject), "schema": env.schema_version}

    @app.get("/api/messages", dependencies=guarded)
    async def messages(
        subject: str = ">",
        since: datetime | None = None,
        limit: int = Query(100, ge=1, le=1000),
        correlation: str | None = Query(None, description="Only one chain, whatever the project: the messages that carry this"),
        project: Project = None,
    ) -> list[dict[str, Any]]:
        try:
            return await svc.messages(subject, since=since, limit=limit, correlation=correlation, project=project)
        except SubjectError as e:
            raise HTTPException(422, str(e)) from e
        except RelayError as e:
            raise HTTPException(503, str(e)) from e

    @app.get("/api/tail", dependencies=guarded)
    async def tail(request: Request, subject: str = ">", project: Project = None) -> StreamingResponse:
        """Live messages as server-sent events. Nothing is stored for the reader."""
        try:
            check_pattern(subject)
        except SubjectError as e:
            raise HTTPException(422, str(e)) from e
        queue: asyncio.Queue[Envelope] = asyncio.Queue(maxsize=1000)

        of = await svc.by_project() if project else None

        async def on(env: Envelope) -> None:
            if of is None or of.of_message(env) == project:
                with contextlib.suppress(asyncio.QueueFull):
                    queue.put_nowait(env)

        sub = await svc.relay.subscribe(subject, on)

        async def events() -> AsyncIterator[str]:
            try:
                yield ": connected\n\n"
                while not await request.is_disconnected():
                    try:
                        env = await asyncio.wait_for(queue.get(), timeout=15)
                    except TimeoutError:
                        yield ": keepalive\n\n"
                        continue
                    body = env.model_dump(mode="json", by_alias=True) | {"subject": str(env.subject)}
                    yield f"data: {json.dumps(body)}\n\n"
            finally:
                with contextlib.suppress(Exception):
                    await sub.unsubscribe()

        return StreamingResponse(
            events(), media_type="text/event-stream", headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"}
        )

    # -- last values and liveness --
    @app.get("/api/projects", dependencies=guarded)
    async def projects() -> list[dict[str, Any]]:
        """The projects whose sites this node hears, its own first. ``open`` counts the sites and sources of it that aren't
        heard or are nearly out of room."""
        return await svc.projects()

    @app.get("/api/state", dependencies=guarded)
    async def state(site: str | None = None, project: Project = None) -> list[dict[str, Any]]:
        """Every entity's live components, with quality, and any that expired (``stale``)."""
        return await svc.entities_state(site, project)

    @app.get("/api/state/{entity}", dependencies=guarded)
    async def entity_state(entity: str, site: str | None = None) -> list[dict[str, Any]]:
        """One entity, by Lattice id or by its source's own name (``sensor.freezer_temperature``)."""
        found = await svc.entity_state(entity, site)
        if not found:
            raise HTTPException(404, f"no state for {entity!r}")
        return found

    @app.get("/api/sources", dependencies=guarded)
    async def sources(site: str | None = None, project: Project = None) -> list[dict[str, Any]]:
        """Every source's liveness."""
        return await svc.sources(site, project)

    @app.get("/api/sites", dependencies=guarded)
    async def sites(project: Project = None) -> list[dict[str, Any]]:
        """Every site's liveness, as this hub hears it: ``online``, ``quiet`` or ``unknown``. Empty at a leaf."""
        return await svc.sites(project)

    @app.get("/api/modes", dependencies=guarded)
    async def modes() -> list[dict[str, Any]]:
        """Each site's operating mode: its name, since when, and the names it chooses from. Empty when none is configured."""
        return await svc.site_modes()

    @app.get("/api/modes/things", dependencies=guarded)
    async def thing_modes() -> list[dict[str, Any]]:
        """The same of each thing with a mode of its own, such as a well in workover: ``entity`` is its Lattice id."""
        return await svc.thing_modes()

    @app.get("/api/pieces", dependencies=guarded)
    async def pieces() -> list[dict[str, Any]]:
        """Every watch on a piece of Ops OS, a leaf's too: whether it is up, and who is told when it stops."""
        return svc.piece_rows()

    # -- how people are reached --
    @contextlib.contextmanager
    def refusals() -> Iterator[None]:
        try:
            yield
        except LookupError as e:
            raise HTTPException(404, str(e)) from e
        except PermissionError as e:
            raise HTTPException(403, str(e)) from e
        except Changed as e:
            raise HTTPException(409, str(e)) from e
        except TooSoon as e:
            raise HTTPException(429, str(e)) from e
        except ValueError as e:
            raise HTTPException(422, str(e)) from e
        except NoAnswer as e:
            raise HTTPException(503, str(e)) from e

    @app.put("/api/pieces/{watch}")
    async def change_piece(
        watch: str, body: PieceChangeIn, who: Watcher, by: str | None = None, version: int = Query(ge=0), dry_run: bool = False
    ) -> dict[str, Any]:
        """Turn a watch off or on, or change how long it waits. ``version`` is the one it changes: 409 if it is an old one."""
        me = who.named(by)
        with refusals():
            return await svc.pieces.change(watch, by=me, version=version, on=body.on, after_s=body.after_s, dry_run=dry_run)

    @app.delete("/api/pieces/{watch}")
    async def restore_piece(watch: str, who: Watcher, by: str | None = None, version: int = Query(ge=0)) -> dict[str, Any]:
        """Back to what the config says."""
        with refusals():
            return await svc.pieces.change(watch, by=who.named(by), version=version)

    # -- new sites --
    @app.get("/api/joins", dependencies=guarded)
    async def joins() -> dict[str, Any]:
        """New sites on their way in, and how the last ones went: `joins`, who may answer (`people`), and what keeps any from
        joining now (`problem`). 404 at a Relay that takes none."""
        with refusals():
            return svc.joins.view()

    @app.post("/api/joins")
    async def invite(body: InviteIn, who: Adder, by: str | None = None) -> dict[str, Any]:
        """A code for a new site. `line` is what to run on its machine, and is shown this once."""
        with refusals():
            return svc.joins.invite(body.site, by=who.named(by), sure=who.name is not None)

    @app.get("/api/joins/approved", dependencies=own_machine)
    async def joins_approved() -> list[dict[str, Any]]:
        """For `ops_os.py let-in` on the hub's machine: the sites to let in now."""
        with refusals():
            return svc.joins.approved()

    @app.post("/api/joins/{join}/approve")
    async def approve_join(join: str, body: ApproveIn, who: Adder, by: str | None = None) -> dict[str, Any]:
        with refusals():
            return svc.joins.approve(join, by=who.named(by), sure=who.name is not None, seen=body.check)

    @app.post("/api/joins/{join}/refuse")
    async def refuse_join(join: str, body: RefuseIn, who: Adder, by: str | None = None) -> dict[str, Any]:
        """Say no to a site that asks, or call off a code that nobody used."""
        with refusals():
            return svc.joins.refuse(join, by=who.named(by), sure=who.name is not None, reason=body.reason)

    @app.post("/api/joins/{join}/done", dependencies=own_machine)
    async def join_done(join: str, body: DoneIn) -> dict[str, Any]:
        """For `ops_os.py let-in`: how letting it in went."""
        with refusals():
            return svc.joins.done(join, body.problem)

    @app.get("/api/reach", dependencies=guarded)
    async def reached(person: Annotated[list[str] | None, Query()] = None) -> list[dict[str, Any]]:
        """Whether each person has a working way to be reached (default: everyone with a way). Never an address."""
        with refusals():
            r = svc.reach()
            return await r.ask(lambda: r.people(person))

    @app.get("/api/reach/{person}", dependencies=guarded)
    async def reach(person: str) -> dict[str, Any]:
        """One person's ways, how each is doing, and the channels they can choose from."""
        with refusals():
            return await svc.reach().person(person)

    @app.put("/api/reach/{person}")
    async def set_reach(
        person: str, body: WaysIn, who: Caller, by: str | None = None, version: int = Query(ge=0)
    ) -> dict[str, Any]:
        """A person's own ways, in place of the site's. ``version`` is the one they change: 409 if it is an old one."""
        with refusals():
            given, me = [w.model_dump() for w in body.ways], who.named(by)
            r = svc.reach()
            return {"person": person, "version": await r.ask(lambda: r.save(person, given, by=me, version=version))}

    @app.delete("/api/reach/{person}")
    async def clear_reach(person: str, who: Caller, by: str | None = None, version: int = Query(ge=0)) -> dict[str, Any]:
        """Back to the site's ways."""
        with refusals():
            r, me = svc.reach(), who.named(by)
            return {"person": person, "version": await r.ask(lambda: r.clear(person, by=me, version=version))}

    @app.post("/api/reach/{person}/test")
    async def test_reach(person: str, body: ReachTestIn, who: Caller) -> dict[str, Any]:
        """Send the person a test page one way. ``sent`` is whether the channel took it, null while it hasn't said."""
        with refusals():
            return await svc.reach().test(person, by=who.named(body.by), channel=body.channel, address=body.address)

    @app.post("/api/reach/{person}/arrived")
    async def arrived(person: str, body: ArrivedIn, who: Caller) -> dict[str, Any]:
        """The person says a test page arrived."""
        with refusals():
            r, me = svc.reach(), who.named(body.by)
            return await r.ask(lambda: r.confirm(person, by=me, test=body.test))

    # -- streams, consumers, dead letters, traffic --
    @app.get("/api/streams", dependencies=guarded)
    async def streams() -> list[dict[str, Any]]:
        return await svc.streams()

    @app.get("/api/consumers", dependencies=guarded)
    async def consumers() -> list[dict[str, Any]]:
        return await svc.consumers()

    @app.get("/api/deadletters", dependencies=guarded)
    async def dead_letters(limit: int = Query(50, ge=1, le=500)) -> list[dict[str, Any]]:
        return await svc.dead_letters(limit)

    @app.get("/api/traffic", dependencies=guarded)
    async def traffic(project: Project = None) -> dict[str, Any]:
        """``project`` picks the publishers at its sites. The rate is the whole node's."""
        sent = svc.traffic.table()
        if project:
            of = await svc.by_project()
            sent = [p for p in sent if of.of_site(p["source"].rpartition("@")[2]) == project]
        return {"rate_per_s": round(svc.traffic.rate(), 3), "publishers": sent}

    @app.get("/api/traffic/history", dependencies=guarded)
    async def traffic_history(project: Project = None) -> dict[str, Any]:
        """Messages per second of each source in each of the last 60 whole minutes, oldest first, ending at ``until``. Only the
        last ``counted`` of them are known, and the ones before are null: the node hadn't started, or was catching up.
        ``project`` picks the sources at its sites."""
        said = svc.traffic.history()
        if project:
            of = await svc.by_project()
            said["sources"] = [s for s in said["sources"] if of.of_site(s["source"].rpartition("@")[2]) == project]
        return said

    # -- webhooks --
    @app.post("/hooks/{name}")
    async def hook(name: str, request: Request, token: str | None = None) -> dict[str, Any]:
        b = rt.bridges.get(name)
        if not isinstance(b, WebhookBridge):
            raise HTTPException(404, f"no webhook named {name!r}")
        header = request.headers.get("authorization", "").removeprefix("Bearer ").strip() or None
        if not (b.authorized(header) or b.authorized(token)):
            raise HTTPException(401, "bad webhook token")
        try:
            body = await request.json()
        except ValueError:
            body = (await request.body()).decode(errors="replace")
        try:
            env = await b.handle(body)
        except ValidationFailed as e:
            raise HTTPException(422, {"kind": e.kind, "errors": e.errors}) from e
        except (ValueError, SubjectError) as e:
            raise HTTPException(422, str(e)) from e
        return {"id": env.id, "subject": str(env.subject)}

    return app
