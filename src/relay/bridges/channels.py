"""Channels: the ways the notify bridge can get a page to a person.

A channel knows one service and nothing about who is on call or what a page means. Each says what it can do with a
page, so the bridge can leave out what would only be noise there:

============== ======= ========= ==========
type           quiet   replaces  withdraws
============== ======= ========= ==========
homeassistant  yes     yes       yes
ntfy           yes     yes       yes
teams          no      no        no
email          no      no        no
webpush        yes     yes       no
webhook        ``body``'s to say
neighbor       its channels' to say
============== ======= ========= ==========

No channel can say that a person saw a page, only that the service took it. And none carries a way to accept: a tap
opens Conn, which knows who is asking. A button that acted by itself would put a credential in every page.
"""

from __future__ import annotations

import abc
import asyncio
import contextlib
import hashlib
import html
import json
import logging
import os
import re
import smtplib
import ssl
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from email.message import EmailMessage
from email.utils import formatdate, make_msgid, parseaddr
from typing import Any, ClassVar

import httpx
from nats.errors import Error as NatsError
from pydantic import TypeAdapter, ValidationError

from ..client import Relay, RelayError, RemoteError
from .templating import fill

log = logging.getLogger("relay.bridges.channels")

AT_ONCE = 8  # pages one channel is sent at the same time
CONNECT_S = 5.0  # a service that isn't there is known soon, so a fallback isn't kept waiting
PAGE_SEND = "relay.page.send"  # what a site asks a neighbor
ANSWER_S = 60.0  # one that has the page may take a while to say so; giving up on it early sends the page twice

NEIGHBOR_S = ANSWER_S + 15  # a neighbor's own channel may take that long


class Undelivered(Exception):
    """A channel's service didn't take a page. Its text is safe to log and to show: never an address with a secret."""


@dataclass(frozen=True, slots=True)
class Page:
    title: str
    message: str
    link: str
    tag: str
    to: str = ""  # the person; empty for a page that goes to everyone
    priority: str = "normal"
    quiet: bool = False
    withdraw: bool = False
    unanswered: bool = False  # nobody answered the page before it, or the work ran late
    update: bool = False  # says more about a page that is still open
    cleared: bool = False  # ends a page nobody answered
    exercise: bool = False  # about a project that isn't real: only for whoever it names, never for everyone
    asked: bool = False  # by a neighbor, which couldn't send it: it isn't passed on again
    id: str = ""  # of the message it is from, by which a neighbor knows that it was asked before


class Channel(abc.ABC):
    """One service pages can go through. Subclasses set ``type`` and what they can do, and implement ``send``."""

    type: ClassVar[str]
    quiets: bool = False  # can arrive without a sound
    replaces: bool = False  # a page with the same tag takes the place of the one before it
    withdraws: bool = False  # can take a page away
    chosen: ClassVar[bool] = True  # people may put themselves on it, unless its ``choose`` says otherwise
    address_is: ClassVar[str] = "The address there"  # what someone who puts themselves on it has to give

    def __init__(self, name: str, options: dict[str, Any], client: httpx.AsyncClient | None = None) -> None:
        self.name = name
        self.options = options
        choose = options.get("choose")
        try:  # from the environment it comes as text, and "false" has to mean it
            self._choose = None if choose is None else TypeAdapter(bool).validate_python(choose)
        except ValidationError:
            raise ValueError(f"channel {name!r}: choose is true or false") from None

    @abc.abstractmethod
    async def send(self, page: Page, address: str) -> None:
        """Hand the page to the service, or raise :class:`Undelivered`."""

    def shows(self, page: Page) -> bool:
        """Whether the page says anything here. Where nothing can be replaced or taken away, an update would be one
        more page about the same thing, and a withdrawal would look like a new one."""
        if page.withdraw:
            return self.withdraws
        return self.replaces or not page.update

    def required(self, key: str) -> str:
        if not self.options.get(key):
            raise ValueError(f"channel {self.name!r}: a {self.type} channel needs {key!r}")
        return str(self.options[key])

    def secret(self, env_key: str, key: str, default_env: str = "") -> str:
        """A token or password: from the environment variable the config names, or in the config itself."""
        env = str(self.options.get(env_key) or default_env)
        found = os.environ.get(env) if env else None
        if self.options.get(env_key) and not found:
            log.warning("channel %r: %s isn't set in the environment", self.name, env)
        return str(found or self.options.get(key) or "")

    def check(self, address: str) -> None:  # noqa: B027 - most channels take any address
        """Raise ``ValueError`` for an address that can never work, so the config is refused rather than a page lost."""

    @property
    def open(self) -> bool:
        """Whether a person may put themselves on this channel."""
        return self.chosen if self._choose is None else self._choose

    def check_chosen(self, address: str) -> None:
        """As :meth:`check`, for an address a person typed: nothing but one plain address."""
        if not address or address != address.strip() or len(address) > 200 or not address.isprintable():
            raise ValueError(f"that isn't one address on {self.name}")
        self.check(address)

    async def addresses(self) -> list[str]:
        """The addresses there are to pick from, when the service has a list of them."""
        return []

    def named(self, address: str) -> str:
        """What a person knows an address by."""
        return address

    def offer(self) -> dict[str, str]:
        """What someone needs to put themselves on it, beside the address."""
        return {}

    def can(self) -> dict[str, bool]:
        return {"quiet": self.quiets, "replace": self.replaces, "withdraw": self.withdraws}


class HttpChannel(Channel):
    token_env: ClassVar[str] = ""  # read when the config names none

    def __init__(self, name: str, options: dict[str, Any], client: httpx.AsyncClient | None = None) -> None:
        super().__init__(name, options, client)
        token = self.secret("token_env", "token", self.token_env)
        self.client = client or httpx.AsyncClient(timeout=httpx.Timeout(ANSWER_S, connect=CONNECT_S))
        self.headers = {"Authorization": f"Bearer {token}"} if token else {}
        # httpx logs every address it calls, and a Teams webhook's address is its password
        logging.getLogger("httpx").setLevel(logging.WARNING)

    async def call(self, method: str, url: str, body: Any = None) -> None:
        try:
            r = await self.client.request(method, url, json=body, headers=self.headers)
        except (httpx.HTTPError, httpx.InvalidURL) as e:
            raise Undelivered(f"{self.name} can't be reached ({type(e).__name__})") from None
        if not r.is_success:
            raise Undelivered(f"{self.name} answered {r.status_code}")


class HomeAssistant(HttpChannel):
    """Home Assistant's phone app. An address is a notify service: ``mobile_app_adams_phone``."""

    type = "homeassistant"
    token_env = "HA_TOKEN"
    quiets = replaces = withdraws = True
    address_is = "Your phone's name in Home Assistant, such as mobile_app_adams_phone"

    @property
    def url(self) -> str:
        return str(self.options.get("url", "http://homeassistant.local:8123")).rstrip("/")

    def check_chosen(self, address: str) -> None:
        super().check_chosen(address)
        if not re.fullmatch(r"mobile_app_[A-Za-z0-9_]+", address):  # it becomes part of the URL: a phone, and nothing else there
            raise ValueError(f"{self.name} reaches phones: give the name that starts with mobile_app_ (letters, digits and _)")

    async def addresses(self) -> list[str]:
        """The phones with Home Assistant's app."""
        try:
            r = await self.client.get(f"{self.url}/api/services", headers=self.headers, timeout=CONNECT_S)
            services = next((d.get("services") or {} for d in r.json() if d.get("domain") == "notify"), {})
        except (httpx.HTTPError, ValueError, AttributeError, TypeError):
            return []  # they are only suggestions
        return sorted(s for s in services if str(s).startswith("mobile_app_"))

    async def send(self, page: Page, address: str) -> None:
        await self.call("POST", f"{self.url}/api/services/notify/{address}", self.body(page))

    def body(self, page: Page) -> dict[str, Any]:
        data: dict[str, Any] = {"tag": page.tag, "group": "ops-os"}
        if page.withdraw:
            return {"message": "clear_notification", "data": {"tag": page.tag}}
        if page.link:
            data |= {"url": page.link, "clickAction": page.link}  # iOS opens url, Android clickAction
        if page.quiet:  # iOS reads push, Android the channel and its importance
            data |= {"push": {"interruption-level": "passive"}, "channel": "ops-os-quiet", "importance": "low"}
        elif page.to:  # someone is on call: wake a dozing Android phone, and pass an iPhone's Focus when it is urgent
            level = "time-sensitive" if page.priority in ("high", "urgent") else "active"
            data |= {"push": {"interruption-level": level}, "ttl": 0, "priority": "high"}
        return {"title": page.title, "message": page.message or page.title, "data": data}


class Ntfy(HttpChannel):
    """`ntfy <https://ntfy.sh>`_, which a site can run itself. An address is a topic the person's phone subscribes to."""

    type = "ntfy"
    quiets = replaces = withdraws = True
    address_is = "The topic your ntfy app is subscribed to"
    PRIORITIES: ClassVar[dict[str, int]] = {"low": 3, "normal": 3, "high": 4, "urgent": 5}  # 2 makes no sound

    def __init__(self, name: str, options: dict[str, Any], client: httpx.AsyncClient | None = None) -> None:
        super().__init__(name, options, client)
        self.url = self.required("url").rstrip("/")

    def check(self, address: str) -> None:
        if not re.fullmatch(r"[-_A-Za-z0-9]{1,64}", address):
            raise ValueError(f"channel {self.name!r}: {address!r} isn't an ntfy topic (letters, digits, - and _, up to 64)")

    async def send(self, page: Page, address: str) -> None:
        if page.withdraw:
            await self.call("DELETE", f"{self.url}/{address}/{sequence(page.tag)}")
            return
        body: dict[str, Any] = {
            "topic": address,
            "title": page.title,
            "message": page.message or page.title,
            "priority": 2 if page.quiet else self.PRIORITIES.get(page.priority, 3),
            "sequence_id": sequence(page.tag),
        }
        await self.call("POST", f"{self.url}/", body | ({"click": page.link} if page.link else {}))


class Teams(HttpChannel):
    """Microsoft Teams, through a Workflows webhook. An address is a name in ``webhooks``, whose URL is a secret."""

    type = "teams"
    address_is = "The Teams channel or chat"

    def __init__(self, name: str, options: dict[str, Any], client: httpx.AsyncClient | None = None) -> None:
        super().__init__(name, options, client)
        self.required("webhooks")
        self.webhooks = {str(k): str(v) for k, v in dict(options["webhooks"]).items()}
        if unset := sorted(k for k, v in self.webhooks.items() if not v.startswith(("https://", "http://"))):
            raise ValueError(f"channel {name!r}: no address for the Teams webhook {', '.join(unset)} (is its variable set?)")

    def check(self, address: str) -> None:
        if address not in self.webhooks:
            # without the address: someone may have put the secret URL here
            raise ValueError(
                f"channel {self.name!r}: a person's address there is a name in webhooks ({', '.join(self.webhooks)})"
            )

    async def addresses(self) -> list[str]:
        return sorted(self.webhooks)

    async def send(self, page: Page, address: str) -> None:
        card = {"contentType": "application/vnd.microsoft.card.adaptive", "contentUrl": None, "content": self.card(page)}
        await self.call("POST", self.webhooks[address], {"type": "message", "attachments": [card]})

    def card(self, page: Page) -> dict[str, Any]:
        def text(words: str, **style: Any) -> dict[str, Any]:  # a TextBlock would read a tag's _ and * as Markdown
            return {"type": "RichTextBlock", "inlines": [{"type": "TextRun", "text": words} | style]}

        color = "Default" if page.quiet else {"urgent": "Attention", "high": "Warning"}.get(page.priority, "Default")
        body = [text(page.title, weight="Bolder", size="Medium", color=color)]
        if page.message:
            body.append(text(page.message))
        if page.to:
            body.append(text(f"For {page.to}", isSubtle=True, size="Small"))
        return adaptive_card("1.4", body, page.link)


class Email(Channel):
    """Email over SMTP. An address is the person's. With an ``originator``, Outlook shows an Adaptive Card in its place."""

    type = "email"
    address_is = "Your email address"
    PORTS: ClassVar[dict[str, int]] = {"starttls": 587, "tls": 465, "none": 25}

    def __init__(self, name: str, options: dict[str, Any], client: httpx.AsyncClient | None = None) -> None:
        super().__init__(name, options, client)
        self.host, self.sender = self.required("host"), self.required("from")
        self.security = str(options.get("security", "starttls"))
        if self.security not in self.PORTS:
            raise ValueError(f"channel {name!r}: security {self.security!r} is not supported (have: {', '.join(self.PORTS)})")
        self.port = int(options.get("port", self.PORTS[self.security]))
        self.user = str(options.get("user", ""))
        self.password = self.secret("password_env", "password")
        if self.password and self.security == "none":
            raise ValueError(f"channel {name!r}: a password needs security starttls or tls")
        # threads of its own: the shared ones also look up host names for every other channel
        self._threads = ThreadPoolExecutor(AT_ONCE, thread_name_prefix=f"relay-{name}")
        self.originator = str(options.get("originator", ""))

    def check_chosen(self, address: str) -> None:
        super().check_chosen(address)
        if not re.fullmatch(r"[^\s@,;:<>\"()]+@[^\s@,;:<>\"()]+", address):  # one, or a page would go to several people
            raise ValueError(f"{self.name} needs one email address, such as jo@field.example")

    async def send(self, page: Page, address: str) -> None:
        try:
            await asyncio.get_running_loop().run_in_executor(self._threads, self._deliver, self.message(page, address))
        except (smtplib.SMTPException, OSError, ValueError) as e:
            code = getattr(e, "smtp_code", "")
            raise Undelivered(f"{self.name} didn't take it ({type(e).__name__}{f' {code}' if code else ''})") from None

    def _deliver(self, msg: EmailMessage) -> None:
        tls = ssl.create_default_context() if self.security != "none" else None
        smtp: smtplib.SMTP = (
            smtplib.SMTP_SSL(self.host, self.port, timeout=CONNECT_S * 2, context=tls)
            if self.security == "tls"
            else smtplib.SMTP(self.host, self.port, timeout=CONNECT_S * 2)
        )
        try:
            if self.security == "starttls":
                smtp.starttls(context=tls)
            if self.user or self.password:
                smtp.login(self.user, self.password)
            if smtp.sock:
                smtp.sock.settimeout(ANSWER_S)
            smtp.send_message(msg)
            with contextlib.suppress(smtplib.SMTPException, OSError):
                smtp.quit()  # the page is taken by now, however the goodbye goes
        finally:
            smtp.close()

    def message(self, page: Page, address: str) -> EmailMessage:
        domain = parseaddr(self.sender)[1].rpartition("@")[2] or "ops-os"
        msg = EmailMessage()
        msg["Subject"] = " ".join(page.title.split())  # a header is one line
        msg["From"], msg["To"] = self.sender, address
        msg["Date"], msg["Message-ID"] = formatdate(), make_msgid(domain=domain)
        # what was said before about the same thing can't be replaced, so it is kept together: one thread
        thread = f"<{sequence(page.tag)}@{domain}>"
        msg["In-Reply-To"] = msg["References"] = thread
        msg["Auto-Submitted"] = "auto-generated"  # so nobody's out-of-office answers it
        if page.quiet:
            msg["Importance"] = "low"
        elif page.priority in ("high", "urgent"):
            msg["Importance"], msg["X-Priority"] = "high", "1"
        msg.set_content("\n\n".join(x for x in (page.message or page.title, page.link) if x) + "\n")
        msg.add_alternative(self._html(page), subtype="html")
        return msg

    def _html(self, page: Page) -> str:
        e = html.escape
        button = (
            f'<p><a href="{e(page.link)}" style="display:inline-block;padding:12px 20px;background:#0e7490;color:#ffffff;'
            f'text-decoration:none;border-radius:4px">Open in Conn</a></p>'
            if page.link
            else ""
        )
        return (
            f'<html><head><meta charset="utf-8">{self._outlook(page)}</head>'
            f'<body style="font-family:sans-serif;font-size:16px"><p><b>{e(page.title)}</b></p><p>{e(page.message)}</p>'
            f"{button}</body></html>"
        )

    def _outlook(self, page: Page) -> str:
        """The card Outlook shows instead of the body. It drops one from a sender Microsoft hasn't registered."""
        if not self.originator:
            return ""
        title, message = (x.replace("](", "] (") for x in (page.title, page.message))  # a TextBlock would make it a link
        body = [{"type": "TextBlock", "text": title, "weight": "Bolder", "size": "Medium", "wrap": True}]
        if message:
            body.append({"type": "TextBlock", "text": message, "wrap": True})
        card = adaptive_card("1.0", body, page.link) | {"originator": self.originator, "hideOriginalBody": True}
        return f'<script type="application/adaptivecard+json">{json.dumps(card).replace("<", chr(92) + "u003c")}</script>'


class Webhook(HttpChannel):
    """Any other pager with an HTTP API: ``body`` shapes the JSON it gets."""

    type = "webhook"
    chosen = False  # Relay can't know what a pager's address may be, or what a page through it costs

    def __init__(self, name: str, options: dict[str, Any], client: httpx.AsyncClient | None = None) -> None:
        super().__init__(name, options, client)
        self.required("url")
        # what the pager isn't told it can't do: it would show an update or a withdrawal as another page
        told = str(options.get("body") or "{quiet} {tag} {withdraw}")
        self.quiets, self.replaces, self.withdraws = ("{" + x + "}" in told for x in ("quiet", "tag", "withdraw"))

    async def send(self, page: Page, address: str) -> None:
        values = {
            "to": page.to,
            "address": address,
            "title": page.title,
            "message": page.message,
            "link": page.link,
            "tag": page.tag,
            "priority": page.priority,
            "quiet": page.quiet,
            "withdraw": page.withdraw,
        }
        shape = self.options.get("body")
        await self.call("POST", str(self.options["url"]), shaped(shape, values) if shape else values)


class Neighbor(Channel):
    """Another site's pager, asked over Relay to send a page that none of this site's own ways took. It sends it by the ways it
    has for that person, which are most often the same phone."""

    type = "neighbor"
    chosen = False
    # what it can do with a page depends on the neighbor's own channels, which leave out what would be noise there
    quiets = replaces = withdraws = True

    def __init__(self, name: str, site: str, relay: Relay) -> None:
        super().__init__(name, {})
        self.site = site
        self.relay = relay

    async def send(self, page: Page, address: str) -> None:
        data = {k: v for k, v in asdict(page).items() if k != "asked"} | {"to": address}
        try:
            await self.relay.request(PAGE_SEND, data, site=self.site, timeout=NEIGHBOR_S)
        except RemoteError as e:
            raise Undelivered(f"{self.site} didn't send it either: {e}") from None
        except (RelayError, NatsError, TimeoutError) as e:
            raise Undelivered(f"{self.site} didn't answer ({type(e).__name__})") from None


CHANNELS: dict[str, type[Channel]] = {c.type: c for c in (HomeAssistant, Ntfy, Teams, Email, Webhook)}


def build(name: str, options: dict[str, Any], client: httpx.AsyncClient | None = None) -> Channel:
    from .webpush import WebPush  # it builds on this module

    kinds = CHANNELS | {WebPush.type: WebPush}
    kind = str(options.get("type", name))
    if kind not in kinds:
        raise ValueError(f"channel {name!r}: type {kind!r} is not supported (have: {', '.join(kinds)})")
    return kinds[kind](name, options, client)


def adaptive_card(version: str, body: list[dict[str, Any]], link: str) -> dict[str, Any]:
    card: dict[str, Any] = {
        "$schema": "http://adaptivecards.io/schemas/adaptive-card.json",
        "type": "AdaptiveCard",
        "version": version,
        "body": body,
    }
    return card | ({"actions": [{"type": "Action.OpenUrl", "title": "Open in Conn", "url": link}]} if link else {})


def sequence(tag: str) -> str:
    """A page's tag as an id every service takes: 1 to 64 letters, digits, ``-`` and ``_``."""
    return tag if re.fullmatch(r"[-_A-Za-z0-9]{1,64}", tag) else hashlib.sha256(tag.encode()).hexdigest()[:32]


def shaped(template: Any, values: dict[str, Any]) -> Any:
    """A ``body`` template filled in, through nested objects and lists; ``"{quiet}"`` alone keeps its type."""
    if isinstance(template, dict):
        return {k: shaped(v, values) for k, v in template.items()}
    if isinstance(template, list):
        return [shaped(v, values) for v in template]
    if not isinstance(template, str):
        return template
    name = template[1:-1]
    if template == f"{{{name}}}" and name in values:
        return values[name]
    return fill(template, values)
