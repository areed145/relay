"""How people sign in at a hub with passkeys: with the Pocket ID that comes with Badge, or with one the site has already.

Without ``sign_in`` in the bundle each person has a word of their own, and none of this runs. Badge keeps the list of who acts in
both cases. Nobody's sign-in goes through it, so people get in while it is stopped.
"""

from __future__ import annotations

import hashlib
import json
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from typing import Any

from links import Failed

Bundle = dict[str, Any]
Given = Callable[..., dict[str, str]]
# What comes with a sign-in: its port, and what it does
PIECES = {"badge": (8112, "knows who acts here"), "pocket-id": (1411, "signs people in with passkeys")}
TOKENS = ["BADGE_TOKEN", "DISPATCH_BADGE_TOKEN"]
PEOPLE = "BADGE_PEOPLE_TOKEN"  # with which a sign-in sends its people, and the one before it can't any more
OWN = ["POCKET_ID_KEY", "POCKET_ID_API_KEY", "POCKET_ID_CONN_SECRET"]  # made here only for a Pocket ID of its own
THEIRS = "CONN_CLIENT_SECRET"  # and which sign-in gave it, so that another one's is asked for
NAMED = re.compile(r"[A-Za-z0-9]([A-Za-z0-9_.@-]{0,48}[A-Za-z0-9])?")  # what Pocket ID takes for a name
CLIENT = "conn"  # Conn's name at the Pocket ID of its own
HTTPS = re.compile(r"https://[^\s/]+/?")
LASTS = "1h"  # how long the link for somebody's first passkey works


def own(bundle: Bundle) -> bool:
    """Whether it has a Pocket ID of its own."""
    return "pocket_id" in bundle.get("sign_in", {})


def of(bundle: Bundle) -> list[str]:
    return [p for p in PIECES if "sign_in" in bundle and (p == "badge" or own(bundle))]


def address(bundle: Bundle) -> str:
    """Where people sign in, by which the pieces know it too."""
    said = bundle["sign_in"]
    return str(said.get("pocket_id") or said["issuer"]).rstrip("/") if own(bundle) else str(said["issuer"])


def which(bundle: Bundle) -> str:
    """Names the sign-in. Badge knows people by what theirs calls them, so each sign-in has a list of its own there."""
    if own(bundle):
        return "own"
    return hashlib.sha256(f"{bundle['sign_in']['issuer'].rstrip('/')} {bundle['sign_in']['client']}".encode()).hexdigest()[:8]


def secret(bundle: Bundle) -> str:
    """What the secret is called with which Conn asks the sign-in."""
    return OWN[-1] if own(bundle) else f"{THEIRS}_{which(bundle).upper()}"


def people(bundle: Bundle) -> str:
    return PEOPLE if own(bundle) else f"{PEOPLE}_{which(bundle).upper()}"


def store(bundle: Bundle) -> str:
    return f"sqlite:////var/lib/badge/{which(bundle)}.db"


def made(bundle: Bundle) -> list[str]:
    """The secrets that are made here for it."""
    return [*TOKENS, people(bundle), *(OWN if own(bundle) else [])] if "sign_in" in bundle else []


def given_by_a_person(bundle: Bundle) -> dict[str, str]:
    if "sign_in" not in bundle or own(bundle):
        return {}
    return {secret(bundle): f"the secret that the sign-in at {address(bundle)} gave Conn"}


def faults(said: Bundle) -> list[str]:
    if "sign_in" not in said:
        return []
    one = said["sign_in"]
    if not isinstance(one, dict) or set(one) not in ({"pocket_id"}, {"issuer", "client"}):
        return ["sign_in: has to be pocket_id, with the address that the one that comes with Badge will have, or the issuer and "
                "client of a sign-in that the site has. Leave it out for a word each"]  # fmt: skip
    out = []
    if "pocket_id" in one and not HTTPS.fullmatch(str(one["pocket_id"])):
        out.append("sign_in.pocket_id: has to be an address such as https://id.example.net. Passkeys need HTTPS")
    if "issuer" in one and not re.fullmatch(r"https://\S+", str(one["issuer"])):
        out.append("sign_in.issuer: has to be the address of the site's sign-in, such as https://id.example.net")
    if "client" in one and not re.fullmatch(r"[A-Za-z0-9._~-]+", str(one["client"])):
        out.append("sign_in.client: has to be the client id that the site's sign-in gave Conn")
    if not HTTPS.fullmatch(str(said.get("address", ""))):
        out.append("address: has to start with https:// where people sign in, such as https://conn.example.net")
    if str(one.get("pocket_id", "")).rstrip("/") == str(said.get("address", "")).rstrip("/"):
        out.append("sign_in.pocket_id: has to be another address than Conn's")
    if "pocket_id" in one and (bad := [str(p) for p in said.get("people") or [] if not NAMED.fullmatch(str(p))]):
        out.append(f"people: Pocket ID can't take {', '.join(bad)}. Use at most 50 characters, with a letter or digit at the end")
    return out


def configs(bundle: Bundle, listed: bool = False) -> dict[str, dict[str, Any]]:
    """Badge's file, and what Conn's and Dispatch's get. ``listed`` is whether Badge has everybody here."""
    if "sign_in" not in bundle:
        return {"conn": {}, "dispatch": {}}
    site = bundle["site"]
    return {
        "badge": {
            "site": site, "service": "badge", "store": store(bundle),
            "people": {"token": f"${{{people(bundle)}}}", "project": bundle["project"]},
            "http": {"host": "0.0.0.0", "port": 8112, "token": "${BADGE_TOKEN}",
                     "callers": [{"name": "service:dispatch", "token": "${DISPATCH_BADGE_TOKEN}", "sites": [site]}]},
        },
        "conn": {"sign_in": {"issuer": address(bundle), "client_id": CLIENT if own(bundle) else bundle["sign_in"]["client"],
                             "client_secret": f"${{{secret(bundle)}}}", "url": bundle["address"].rstrip("/")}},
        "dispatch": {"badge": {"url": "http://badge:8112", "token": "${DISPATCH_BADGE_TOKEN}", "sites": [site]}}
        if listed else {},
    }  # fmt: skip


def containers(
    bundle: Bundle, images: dict[str, str], given: Given, files: dict[str, str], mark: Callable[[str], Any],
    opened: bool = False,
) -> dict[str, Any]:
    out: dict[str, Any] = {}
    if "sign_in" in bundle:
        out["badge"] = {
            "image": images["badge"],
            "labels": mark(files["badge"]),
            # its image names a store in the environment, which goes before the one in its file
            "environment": given(*TOKENS, people(bundle)) | {"BADGE_STORE": store(bundle)},
            # a sign-in elsewhere on the network sends its people here. The one beside it needs no port
            "ports": ["127.0.0.1:8112:8112" if own(bundle) else "8112:8112"],
            "volumes": ["./badge.yaml:/etc/badge/badge.yaml:ro", "badge-data:/var/lib/badge"],
            "restart": "unless-stopped",
        }
    if own(bundle):
        out["pocket-id"] = {
            "image": images["pocket-id"],
            "environment": {"APP_URL": address(bundle), "ENCRYPTION_KEY": "${POCKET_ID_KEY:?}",
                            "STATIC_API_KEY": "${POCKET_ID_API_KEY:?}", "ANALYTICS_DISABLED": "true"},
            # whoever gets to one without accounts first runs it, so it opens once it has them
            "ports": ["1411:1411" if opened else "127.0.0.1:1411:1411"],
            "volumes": ["pocket-id-data:/app/data"],
            "healthcheck": {"test": ["CMD", "/app/pocket-id", "healthcheck"], "interval": "5s", "timeout": "5s", "retries": 24},
            "restart": "unless-stopped",
        }  # fmt: skip
    return out


def watched(bundle: Bundle) -> dict[str, Any]:
    out = {}
    if "sign_in" in bundle:
        out["badge"] = {"url": "http://badge:8112", "means": "changes to people wait. Everybody still gets in and is paged"}
    if own(bundle):
        out["pocket-id"] = {"url": "http://pocket-id:1411", "means": "nobody can sign in to Conn. Pages still come"}
    return out


def question(was: Bundle, ask: Callable[..., str], choose: Callable[..., str]) -> Bundle:
    had = was.get("sign_in")
    had = had if isinstance(had, dict) else {}
    before = "3" if "issuer" in had else "2" if had else "1"
    said = ""
    while said not in ("1", "2", "3"):
        said = choose("How do people sign in to Conn?", [
            "With a word each, which this makes",
            "With a passkey, such as Face ID or a fingerprint. Badge comes with Pocket ID for that, which needs an address of "
            "its own with HTTPS",
            "With a sign-in that the site has already, such as a Pocket ID. It stays as it is",
        ], before).strip()  # fmt: skip
    if said == "1":
        return {}
    if said == "2":
        at = ask("  Where will people sign in? A passkey belongs to this address, so it can't be changed later",
                 had.get("pocket_id", ""), HTTPS.pattern)  # fmt: skip
        return {"sign_in": {"pocket_id": at.rstrip("/")}}
    out = {"sign_in": {"issuer": ask("  Its address, such as https://id.example.net", had.get("issuer", ""), r"https://\S+"),
                        "client": ask(f"  Add Conn there, with {was['address'].rstrip('/')}/login/callback to come back to. "
                                      "The client id it gives Conn", had.get("client", ""), r"[A-Za-z0-9._~-]+")}}  # fmt: skip
    ask("  Whoever that client lets in can answer in Conn. Let it have only this site's people, with the same usernames as here, "
        "which they can't change themselves. Type yes once it is so", "yes" if had == out["sign_in"] else "", "yes")  # fmt: skip
    return out


class Api:
    """A piece's own API on this machine."""

    def __init__(self, url: str, **headers: str) -> None:
        self.url, self.headers = url, headers
        self.open = urllib.request.build_opener(urllib.request.ProxyHandler({})).open  # never through a proxy

    def __call__(self, way: str, path: str, body: Any = None, or_none: bool = False) -> Any:
        ask = urllib.request.Request(self.url + path, None if body is None else json.dumps(body).encode(),
                                     {"Content-Type": "application/json", **self.headers}, method=way)  # fmt: skip
        try:
            with self.open(ask, timeout=30) as r:
                said = r.read()
        except urllib.error.HTTPError as e:
            if or_none and e.code == 404:
                return None
            why = e.read().decode(errors="replace")[:300]
            raise Failed(f"{way} {path} at {self.url} didn't work ({e.code}): {why}") from None
        except OSError as e:
            raise Failed(f"{self.url} doesn't answer: {e}") from None
        return json.loads(said) if said else None


def pocket_id(have: dict[str, str]) -> Api:
    return Api("http://127.0.0.1:1411/api", **{"X-API-Key": have["POCKET_ID_API_KEY"]})


def accounts(at: Api) -> dict[str, dict[str, Any]]:
    """Everybody with an account, by name."""
    out: dict[str, dict[str, Any]] = {}
    page = pages = 1
    while page <= pages:
        got = at("GET", f"/admin/users?pagination[page]={page}&pagination[limit]=100")
        out |= {u["username"]: u for u in got["data"]}
        page, pages = page + 1, got["pagination"]["totalPages"]
    return out


def prepare(bundle: Bundle, have: dict[str, str]) -> list[str]:
    """Gives the Pocket ID of its own an account for each person, Conn, and Badge to tell. What is there already stays, so it can
    be done each time. Says what a person has to know."""
    at, conn = pocket_id(have), bundle["address"].rstrip("/")
    back = [f"{conn}/login/callback"]
    there = at("GET", f"/admin/clients/{CLIENT}", or_none=True)
    known, new = accounts(at), []
    if there is None:
        if strange := sorted(set(known) - set(bundle["people"])):
            raise Failed(f"The new Pocket ID has an account already that wasn't made here: {', '.join(strange)}. If that is "
                         f"nobody you know, take {bundle['site']}'s pocket-id container and its volume away, and run up. "
                         "If you do know them, take the accounts away there instead: that volume has everybody's passkeys")
        # by their name here people are paged and approve, so only an administrator changes one. Nobody's address is needed
        at("PATCH", "/admin/application-configuration", {"requireUserEmail": "false", "allowOwnAccountEdit": "false"})
    for i, p in enumerate(bundle["people"]):
        if p not in known:
            at("POST", "/admin/users", {"username": p, "displayName": p, "firstName": p, "isAdmin": i == 0 and not known})
            new.append(p)
    if there is None:
        # Conn is the site's own, so nobody is asked whether it may know who they are
        at("POST", "/admin/clients", {"id": CLIENT, "name": "Conn", "callbackURLs": back, "logoutCallbackURLs": [],
                                      "isPublic": False, "pkceEnabled": True, "skipConsent": True, "launchURL": conn,
                                      })  # fmt: skip
    elif back[0] not in there["callbackURLs"]:
        at("PUT", f"/admin/clients/{CLIENT}", there | {"callbackURLs": [*there["callbackURLs"], *back], "launchURL": conn})
    word = have[secret(bundle)]
    if not any(s["prefix"] and word.startswith(s["prefix"]) for s in at("GET", f"/admin/clients/{CLIENT}/secrets")):
        at("POST", f"/admin/clients/{CLIENT}/secrets", {"secret": word})
    sends = at("GET", f"/admin/clients/{CLIENT}/scim-service-provider", or_none=True)
    where = {"endpoint": "http://badge:8112/scim/v2", "token": have[people(bundle)], "clientId": CLIENT}
    if sends is None:
        sends = at("POST", "/admin/scim/service-provider", where)
    else:  # its token may be a new one
        at("PUT", f"/admin/scim/service-provider/{sends['id']}", where)
    at("POST", f"/admin/scim/service-provider/{sends['id']}/sync")
    out = [f"Made an account for {', '.join(new)}"] if new else []
    now = accounts(at)
    first = [p for p in bundle["people"] if not at("GET", f"/admin/users/{now[p]['id']}/webauthn-credentials")]
    return out + ([f"{', '.join(first)} has no passkey yet"] if first else [])


def invite(bundle: Bundle, have: dict[str, str], person: str) -> str:
    """A link with which somebody gets in once, to make a passkey."""
    at = pocket_id(have)
    one = accounts(at).get(person)
    if one is None:
        raise Failed(f"{person} has no account. Put them in people in bundle.yaml and run up, or add them at {address(bundle)}")
    if one["disabled"]:
        raise Failed(f"{person}'s account is off")
    code = at("POST", f"/admin/users/{one['id']}/one-time-access-token", {"ttl": LASTS})["token"]
    return f"{address(bundle)}/lc/{urllib.parse.quote(code)}?redirect=/settings/account"


def everybody(bundle: Bundle, have: dict[str, str]) -> list[str]:
    """Who of the site's people Badge doesn't have, or has as switched off."""
    at = Api("http://127.0.0.1:8112", Authorization=f"Bearer {have['BADGE_TOKEN']}")
    got = at("GET", f"/api/actors?{urllib.parse.urlencode({'site': bundle['site']})}")["items"]
    on = {a["name"] for a in got if a["active"]}
    return [p for p in bundle["people"] if p not in on]


def arrived(bundle: Bundle, have: dict[str, str], within: float = 30) -> list[str]:
    """The same, once they had the time to come."""
    until = time.monotonic() + within
    while (lacks := everybody(bundle, have)) and time.monotonic() < until:
        time.sleep(1)
    return lacks
