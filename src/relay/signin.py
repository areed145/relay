"""Who a request to the HTTP API is from: a person who signed in, or whoever has the shared token.

A person's token comes from an OpenID Connect provider, such as Pocket ID at home or Microsoft at work, and is checked here
against the provider's published keys. Badge's door signs them in at the gateway and passes it on. They are only themselves,
whatever name the request gives, and change only what ``sign_in.roles`` lets their groups change, besides how they are reached.

The shared token (``http.token``) says nothing about who has it. The pieces and the hub's own scripts use it, and go on naming
who something is for. Without ``sign_in`` all is as it is without this file.
"""

from __future__ import annotations

import hmac
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Annotated, Any

import httpx
from fastapi import Depends, HTTPException, Request

from .config import May, SignInConfig

if TYPE_CHECKING:
    from .id_token import Provider


@dataclass(frozen=True)
class Who:
    """Who a request is from. ``name`` is None when only the shared token, or nothing, vouches for it."""

    name: str | None
    may: frozenset[May]

    def named(self, given: str | None) -> str:
        """The name to record. Somebody who signed in can't act as anyone else."""
        given = (given or "").strip()
        if self.name is None:
            if not given:
                raise HTTPException(422, "by is needed: the request doesn't say who it is from")
            return given
        if given and given != self.name:
            raise HTTPException(403, f"you signed in as {self.name}, so you can't act as {given}")
        return self.name


TRUSTED = Who(None, frozenset(May))


class SignIn:
    """Who a person's token says they are, and what that lets them change here."""

    def __init__(self, cfg: SignInConfig, transport: httpx.AsyncBaseTransport | None = None) -> None:
        from .id_token import Provider  # needs PyJWT, which a node without sign_in may not have

        self.cfg, self._transport = cfg, transport
        self.provider: Provider = Provider(cfg.issuer, cfg.audience, cfg.name_claim, self._get)

    async def _get(self, url: str) -> Any:
        async with httpx.AsyncClient(timeout=self.cfg.timeout, transport=self._transport) as http:
            try:
                return (await http.get(url)).raise_for_status().json()
            except (httpx.HTTPError, httpx.InvalidURL) as e:
                raise ConnectionError(str(e)) from e

    async def person(self, token: str) -> Who:
        from .id_token import ProviderDown, SignInError

        try:
            name, claims = await self.provider.person(token)
        except ProviderDown as e:
            raise HTTPException(503, f"can't check a sign-in: {e}") from e
        except SignInError as e:
            raise HTTPException(401, f"this sign-in was not accepted: {e}") from e
        groups = claims.get(self.cfg.roles_claim) or []
        named = (self.cfg.roles.get(str(g), []) for g in (groups if isinstance(groups, list) else [groups]))
        return Who(name, frozenset(m for some in named for m in some))


class Door:
    """Lets a request in and says who it is from."""

    def __init__(
        self, token: str | None, sign_in: SignInConfig | None, transport: httpx.AsyncBaseTransport | None = None
    ) -> None:
        self.token = token
        self.sign_in = SignIn(sign_in, transport) if sign_in else None

    async def who(self, authorization: str) -> Who:
        if not self.token and self.sign_in is None:
            return TRUSTED
        got = authorization.removeprefix("Bearer ").strip()
        if self.token and same(got, self.token):
            return TRUSTED
        if got and self.sign_in:
            return await self.sign_in.person(got)
        raise HTTPException(401, "a valid bearer token is required")


def same(given: str, secret: str) -> bool:
    return hmac.compare_digest(given.encode(), secret.encode())


def needs(may: May | None = None) -> Callable[[Request], Awaitable[Who]]:
    """What a route asks for: anyone who is let in, or somebody who may change this."""

    async def actor(request: Request) -> Who:
        door: Door = request.app.state.door
        who = await door.who(request.headers.get("authorization", ""))
        if may is not None and may not in who.may:
            raise HTTPException(403, f"{who.name} may not do that: it takes a group that sign_in.roles gives {may.value!r}")
        return who

    return actor


async def only_shared(who: Annotated[Who, Depends(needs())]) -> None:
    """For what a script on the hub's own machine asks: no person answers in its place, whatever their groups."""
    if who.name is not None:
        raise HTTPException(403, "that is for the hub's own machine, and not for a person")


Caller = Annotated[Who, Depends(needs())]
Watcher = Annotated[Who, Depends(needs(May.WATCH))]
Adder = Annotated[Who, Depends(needs(May.SITES))]
