"""Notify bridge: chosen messages become pages on people's phones, with a link into Conn.

The first target is Home Assistant's phone app (``notify.mobile_app_<phone>``), because its notifications already
reach every phone in the house; ntfy and Teams are later targets of the same shape::

    - name: pager
      type: notify
      target:
        type: homeassistant
        url: http://homeassistant.local:8123
        token_env: LAKE_HA_TOKEN
        services: [mobile_app_adams_phone]      # notify.<service>; one page per service
      link: "https://conn.lake.home/m/#/case/{case_id}"
      routes:
        - match: work.*.task.created
          when: {step: triage}                  # payload fields that must match (a list: any of them)
          title: "{site}: {title}"
          message: "A new case needs triage"
        - match: work.*.task.escalated
          title: "{site}: overdue"
          message: "Task {step} on case {case_id} is past its due time"
        - match: control.*.command.requested
          when: {state: pending}                # Helm's commands waiting for an approval
          title: "Approve a command at {site}"
          message: "{action} on {target}"
          link: "https://conn.lake.home/m/#/command/{command_id}"

Templates name the payload's top-level fields and ``site``, ``kind``, ``event``, ``correlation`` and ``entity``. A
page is tagged with the message's correlation, so a later page about the same case replaces it on the phone. The
bridge reads through a durable consumer, so a page isn't lost while Relay restarts, and sends each page once.

Sending a notification is delivery, so it is a bridge's job; calling any other Home Assistant service is control and
belongs to Helm.
"""

from __future__ import annotations

import asyncio
import os
from dataclasses import dataclass, field
from typing import Any

import httpx

from ..envelope import Envelope
from ..subjects import check_pattern, matches
from . import Bridge
from .templating import fields, fill, wanted


@dataclass(frozen=True, slots=True)
class Page:
    title: str
    message: str
    link: str
    tag: str


@dataclass(frozen=True, slots=True)
class NotifyRoute:
    match: str
    title: str = "{site}: {kind}"
    message: str = ""
    link: str | None = None
    when: dict[str, Any] = field(default_factory=dict)


class NotifyBridge(Bridge):
    type = "notify"

    def __init__(self, *args: Any, client: httpx.AsyncClient | None = None, **kw: Any) -> None:
        super().__init__(*args, **kw)
        self.routes = [
            NotifyRoute(
                check_pattern(r["match"]),
                r.get("title", "{site}: {kind}"),
                r.get("message", ""),
                r.get("link"),
                dict(r.get("when") or {}),
            )
            for r in self.options.get("routes", [])
        ]
        self.target: dict[str, Any] = dict(self.options.get("target") or {})
        if self.target.get("type", "homeassistant") != "homeassistant":
            raise ValueError(f"bridge {self.name!r}: target type {self.target.get('type')!r} is not supported yet")
        token = os.environ.get(self.target.get("token_env", "HA_TOKEN")) or self.target.get("token")
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        self.client = client or httpx.AsyncClient(
            base_url=str(self.target.get("url", "http://homeassistant.local:8123")), headers=headers, timeout=10.0
        )
        self.services = [str(s) for s in self.target.get("services", [])]
        self.sent: list[Page] = []

    def pages(self, env: Envelope) -> list[Page]:
        subject = str(env.subject)
        values = fields(env)
        out = []
        for r in self.routes:
            if not matches(r.match, subject) or not wanted(r.when, values):
                continue
            link_template = r.link or self.options.get("link") or ""
            out.append(
                Page(fill(r.title, values), fill(r.message, values), fill(str(link_template), values), env.correlation or env.id)
            )
        return out

    async def send(self, page: Page) -> None:
        data: dict[str, Any] = {"tag": page.tag, "group": "ops-os"}
        if page.link:
            data |= {"url": page.link, "clickAction": page.link}  # iOS opens url, Android clickAction
        body = {"title": page.title, "message": page.message or page.title, "data": data}
        for service in self.services:
            r = await self.client.post(f"/api/services/notify/{service}", json=body)
            r.raise_for_status()
        self.sent.append(page)

    async def handle(self, env: Envelope) -> None:
        for page in self.pages(env):
            await self.send(page)

    async def run(self) -> None:
        durable = str(self.options.get("durable", f"relay-{self.name}"))
        for i, route in enumerate(self.routes):
            await self.relay.consume(route.match, f"{durable}-{i}", self.handle, deliver="new")
        await asyncio.Event().wait()
