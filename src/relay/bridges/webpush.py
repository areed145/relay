"""Web push: a page straight to a browser, or to Conn on a phone's Home Screen, with no app of its own.

The browser's maker carries it (Apple, Google, Mozilla, Microsoft), and can't read it: the words are encrypted for that one
browser (RFC 8291), and signed so nobody else can send there (RFC 8292). What the maker sees is which browser, when, how
long the message is, and how urgent.

An address is the browser's subscription as Conn got it, in one line::

    https://web.push.apple.com/QGuQ...#k=<the browser's key>&a=<its secret>&n=iPhone

so it is kept, changed and removed like any other address. Whoever has it, and Relay's key, can send to that browser.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import struct
import time
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx

from .channels import HttpChannel, Page, Undelivered

# Who browsers get their pushes from. An address comes from a person, so Relay sends nowhere else.
SERVICES = (
    "web.push.apple.com",
    ".push.apple.com",
    "fcm.googleapis.com",
    ".push.services.mozilla.com",
    ".notify.windows.com",
)
KEPT_S = 24 * 3600  # how long the maker holds a page for a phone that is off
SIGNED_S = 12 * 3600  # how long a signature lasts: a day at most, and Apple wants the same one for an hour
MOST_TITLE, MOST_WORDS = 300, 2400  # bytes; the makers take 4 kB in all
N = 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551  # the order of P-256


def b64(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


class WebPush(HttpChannel):
    type = "webpush"
    quiets = replaces = True  # a browser may not take one away unseen: each push has to show something
    address_is = "This device"

    def __init__(self, name: str, options: dict[str, Any], client: httpx.AsyncClient | None = None) -> None:
        super().__init__(name, options, client)
        try:
            from cryptography.hazmat.primitives.asymmetric import ec
        except ImportError as e:
            raise ValueError(f"channel {name!r}: webpush needs the webpush extra ({e})") from None
        secret = self.secret("key_env", "key", "WEBPUSH_KEY")
        if secret and len(secret) < 32:
            raise ValueError(f"channel {name!r}: its key is too short: use openssl rand -hex 32")
        self.private: ec.EllipticCurvePrivateKey | None = None
        self.public = ""
        if secret:  # any long secret makes the same key pair each time, so there is nothing else to keep
            number = int.from_bytes(hashlib.sha512(b"relay webpush " + secret.encode()).digest(), "big") % (N - 1) + 1
            self.private = ec.derive_private_key(number, ec.SECP256R1())
            self.public = b64(_point(self.private.public_key()))
        self.contact = str(options.get("contact") or "https://areed145.github.io/relay/")
        if not self.contact.startswith(("https://", "mailto:")):
            raise ValueError(f"channel {name!r}: contact is an https: or mailto: address for the push services")
        self._salted = hashlib.sha256(b"relay topic " + secret.encode()).digest()
        self._signed: dict[str, tuple[float, str]] = {}

    @property
    def open(self) -> bool:
        return self.private is not None and super().open

    def offer(self) -> dict[str, str]:
        return {"key": self.public}

    def check(self, address: str) -> None:
        self._read(address)

    def check_chosen(self, address: str) -> None:
        if len(address) > 1500 or not address.isascii() or not address.isprintable() or " " in address:
            raise ValueError(f"that isn't a browser {self.name} can send to: turn notifications on there again")
        self._read(address)

    def named(self, address: str) -> str:
        return parse_qs(urlsplit(address).fragment).get("n", ["A browser"])[0][:60]

    def _read(self, address: str) -> tuple[str, bytes, bytes]:
        """The push service's URL for the browser, the browser's public key and its secret."""
        from cryptography.hazmat.primitives.asymmetric import ec

        try:
            url = urlsplit(address)
            host, port = url.hostname or "", url.port
            q = parse_qs(url.fragment)
            key, secret = unb64(q["k"][0]), unb64(q["a"][0])
            ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), key)
            known = any(host == s or (s[0] == "." and host.endswith(s)) for s in SERVICES)
            if (
                url.scheme != "https"
                or port not in (None, 443)
                or url.username
                or not known
                or len(key) != 65
                or len(secret) != 16
            ):
                raise ValueError(host)
        except (KeyError, ValueError):  # never with the address: whoever has it may send there
            raise ValueError(f"that isn't a browser {self.name} can send to: turn notifications on there again") from None
        return address.partition("#")[0], key, secret

    async def send(self, page: Page, address: str) -> None:
        if self.private is None:
            raise Undelivered(f"{self.name} has no key: set WEBPUSH_KEY for Relay")
        try:
            url, key, secret = self._read(address)
        except ValueError as e:
            raise Undelivered(str(e)) from None
        said = {
            "title": _cut(page.title, MOST_TITLE),
            "body": _cut(page.message or page.title, MOST_WORDS),
            "link": page.link,
            "tag": page.tag,
            "quiet": page.quiet,
            # a case somebody has to answer: a browser that can puts the answers on the notification
            "ask": bool(page.to) and not (page.quiet or page.cleared),
        }
        headers = {
            "Authorization": f"vapid t={self._token(url)}, k={self.public}",
            "Content-Encoding": "aes128gcm",
            "Content-Type": "application/octet-stream",
            "TTL": str(KEPT_S),
            "Urgency": "normal" if page.quiet else "high",
        }
        if not page.update:  # of what waits for a phone that is off, only the newest about a tag; an update isn't the page
            headers["Topic"] = b64(hashlib.sha256(self._salted + page.tag.encode()).digest())[:32]
        body = encrypt(json.dumps(said, ensure_ascii=False).encode(), key, secret)
        try:
            r = await self.client.post(url, content=body, headers=headers)
        except (httpx.HTTPError, httpx.InvalidURL) as e:
            raise Undelivered(f"{self.name} can't reach the push service ({type(e).__name__})") from None
        if r.status_code in (404, 410):
            raise Undelivered("notifications were turned off there: turn them on again on that device")
        if not r.is_success:
            raise Undelivered(f"the push service answered {r.status_code}")

    def _token(self, url: str) -> str:
        """Who is sending, signed for one push service."""
        from cryptography.hazmat.primitives import hashes
        from cryptography.hazmat.primitives.asymmetric import ec
        from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature

        assert self.private is not None
        origin = f"https://{urlsplit(url).netloc}"
        now = time.time()
        until, token = self._signed.get(origin, (0.0, ""))
        if until - now < SIGNED_S / 2:
            until = now + SIGNED_S
            claims = {"aud": origin, "exp": int(until), "sub": self.contact}
            token = ".".join(b64(json.dumps(x).encode()) for x in ({"typ": "JWT", "alg": "ES256"}, claims))
            r, s = decode_dss_signature(self.private.sign(token.encode(), ec.ECDSA(hashes.SHA256())))
            token += "." + b64(r.to_bytes(32, "big") + s.to_bytes(32, "big"))
            self._signed[origin] = until, token
        return token


def encrypt(words: bytes, key: bytes, secret: bytes, *, ours: Any = None, salt: bytes | None = None) -> bytes:
    """``words`` for the one browser that has the private half of ``key`` (RFC 8291). Tests give ``ours`` and ``salt``."""
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF

    def derive(material: bytes, salt: bytes, info: bytes, length: int) -> bytes:
        return HKDF(algorithm=hashes.SHA256(), length=length, salt=salt, info=info).derive(material)

    ours, salt = ours or ec.generate_private_key(ec.SECP256R1()), salt or os.urandom(16)
    point = _point(ours.public_key())
    shared = ours.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), key))
    material = derive(shared, secret, b"WebPush: info\0" + key + point, 32)
    aes = AESGCM(derive(material, salt, b"Content-Encoding: aes128gcm\0", 16))
    nonce = derive(material, salt, b"Content-Encoding: nonce\0", 12)
    head = salt + struct.pack("!IB", 4096, len(point)) + point
    return head + aes.encrypt(nonce, words + b"\x02", None)


def _cut(text: str, most: int) -> str:
    return text.encode()[:most].decode(errors="ignore")


def _point(key: Any) -> bytes:
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

    raw: bytes = key.public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)
    return raw
