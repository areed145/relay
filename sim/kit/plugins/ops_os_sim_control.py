"""Helm's way to the control system of a synthetic site: a plug-in under ``helm.adapters``.

It is not in Helm, because it reaches nothing real. Helm finds it when this folder is on its ``PYTHONPATH``::

    adapters:
      toyfield: {type: sim_control, url: "http://127.0.0.1:8730", token: "${SIM_TOKEN}",
                 lattice: "http://127.0.0.1:8795", namespace: toy, site: toyfield}

A target is a Lattice id. What the control system calls it is its ``element`` there, ``toyfield/W-1``, without the site. One at
another site is refused, so a command can't leave the exercise by this door.
"""

from __future__ import annotations

import os
import re
from typing import Any

import httpx
from helm.adapters import AdapterError
from helm.models import Command, Offer


def _env(text: str) -> str:
    return re.sub(r"\$\{(\w+)\}", lambda m: os.environ.get(m[1], ""), text)


class SimControl:
    def __init__(
        self, name: str, url: str, lattice: str, namespace: str, site: str, token: str = "", lattice_token: str = ""
    ) -> None:
        self.name, self.url, self.site = name, _env(url).rstrip("/"), site
        self.entities = f"{_env(lattice).rstrip('/')}/api/ns/{namespace}/entities"
        self.token, self.lattice_token = _env(token), _env(lattice_token)

    async def _call(self, method: str, url: str, token: str, **kw: Any) -> Any:
        headers = {"Authorization": f"Bearer {token}"} if token else {}
        try:
            async with httpx.AsyncClient(timeout=10, headers=headers) as http:
                r = await http.request(method, url, **kw)
        except httpx.HTTPError as e:
            raise AdapterError(f"{url} doesn't answer: {type(e).__name__}") from e
        if r.status_code >= 400:
            raise AdapterError(f"{r.status_code}: {r.text[:300]}")
        return r.json()

    async def _thing(self, target: str) -> str:
        records = (await self._call("GET", f"{self.entities}/{target}", self.lattice_token))["members"]
        said = {value for r in records for scheme, value in r["identifiers"] if scheme == "element"}
        here = [name.removeprefix(f"{self.site}/") for name in said if name.startswith(f"{self.site}/")]
        if len(here) != 1:
            raise AdapterError(f"{target} isn't one thing at {self.site}")
        return here[0]

    async def _order(self, cmd: Command, only_try: bool) -> dict[str, Any]:
        thing = await self._thing(cmd.target)
        if cmd.acts_on not in (None, thing):
            raise AdapterError(f"{cmd.target} was {cmd.acts_on} when this was asked for and is {thing} now, so ask again")
        body = {"action": cmd.action, "thing": thing, "params": cmd.params, "try": only_try}
        out: dict[str, Any] = await self._call("POST", f"{self.url}/orders", self.token, json=body)
        return out

    async def offers(self, target: str) -> list[Offer]:
        """What can be asked of a thing, for a button on its page."""
        said = await self._call("GET", f"{self.url}/orders", self.token, params={"thing": await self._thing(target)})
        return [Offer(action=x["action"], why_not=x["why_not"]) for x in said]

    async def dry_run(self, cmd: Command) -> dict[str, Any]:
        said = await self._order(cmd, only_try=True)
        [(tag, value), *_] = said["shows"].items()
        return {"would": f"{cmd.action} {said['thing']}", "acts_on": said["thing"], "expected": {"ref": tag, "value": value}}

    async def execute(self, cmd: Command) -> dict[str, Any]:
        return await self._order(cmd, only_try=False)
