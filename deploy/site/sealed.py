"""A backup's file: what is in it can be read with one key only, which isn't on the machine that makes it.

The first line says in plain words when the backup was made and of what. After it come parts, each compressed and encrypted
with a key made for this file, which is sealed to the person's half. The machine signs the first line, and the person's half
can tell that signature from another's, so that nobody can put a file of their own in the place of a backup.

    machine's half: where to seal to, and what to sign with. It is in ~/.ops-os/backup.key
    person's half:  what opens it, and how the machine's signature is told. It is kept somewhere else
"""

from __future__ import annotations

import base64
import json
import zlib
from collections.abc import Iterator
from typing import IO, Any

import nacl.bindings as box
import nacl.exceptions
import nacl.public
import nacl.signing

CHUNK = 1 << 20
MACHINE, PERSON = "ops-os-machine-", "ops-os-backup-"
MORE, END, LAST = (
    box.crypto_secretstream_xchacha20poly1305_TAG_MESSAGE,
    box.crypto_secretstream_xchacha20poly1305_TAG_PUSH,  # the end of a part
    box.crypto_secretstream_xchacha20poly1305_TAG_FINAL,
)


class Unreadable(Exception):
    """Another key's, damaged, or cut short."""


def _text(mark: str, *halves: bytes) -> str:
    return mark + base64.urlsafe_b64encode(b"".join(halves)).decode().rstrip("=")


def _bytes(mark: str, said: str) -> tuple[bytes, bytes]:
    said = said.strip()
    try:
        raw = base64.urlsafe_b64decode(said.removeprefix(mark) + "==")
    except ValueError:
        raw = b""
    if not said.startswith(mark) or len(raw) != 64:
        raise Unreadable(f"That isn't a key. It starts with {mark} and has 86 characters after that.")
    return raw[:32], raw[32:]


def new_key() -> tuple[str, str]:
    """The machine's half and the person's."""
    seal, sign = nacl.public.PrivateKey.generate(), nacl.signing.SigningKey.generate()
    return _text(MACHINE, bytes(seal.public_key), bytes(sign)), _text(PERSON, bytes(seal), bytes(sign.verify_key))


def head_of(src: IO[bytes]) -> dict[str, Any]:
    """The plain first line. Who wrote it isn't known until :class:`Opened` has looked at it."""
    try:
        head = json.loads(src.readline(1 << 20))
        assert head["ops_os_backup"] == 1
    except (ValueError, KeyError, TypeError, AssertionError):
        raise Unreadable("That file isn't a backup of Ops OS, or a newer tool made it.") from None
    return dict(head)


class Sealing:
    """Writes a backup, one part after the other."""

    def __init__(self, out: IO[bytes], key: str, head: dict[str, Any]) -> None:
        seal, sign = _bytes(MACHINE, key)
        one = box.crypto_secretstream_xchacha20poly1305_keygen()
        self.out, self.state = out, box.crypto_secretstream_xchacha20poly1305_state()
        start = box.crypto_secretstream_xchacha20poly1305_init_push(self.state, one)
        sealed = nacl.public.SealedBox(nacl.public.PublicKey(seal)).encrypt(one)
        said = {"ops_os_backup": 1, **head, "key": base64.b64encode(sealed).decode(), "start": base64.b64encode(start).decode()}
        line = json.dumps(said, sort_keys=True)
        signed = base64.b64encode(nacl.signing.SigningKey(sign).sign(line.encode()).signature).decode()
        out.write(json.dumps(said | {"signed": signed}, sort_keys=True).encode() + b"\n")

    def _push(self, data: bytes, tag: int) -> None:
        got = box.crypto_secretstream_xchacha20poly1305_push(self.state, data, None, tag)
        self.out.write(len(got).to_bytes(4, "big") + got)

    def part(self, pieces: Iterator[bytes]) -> int:
        """Write one part; how many bytes it was before it was compressed."""
        squeeze, size, held = zlib.compressobj(1), 0, bytearray()
        for data in pieces:
            size += len(data)
            held += squeeze.compress(data)
            while len(held) >= CHUNK:
                self._push(bytes(held[:CHUNK]), MORE)
                del held[:CHUNK]
        held += squeeze.flush()
        self._push(bytes(held), END)
        return size

    def close(self) -> None:
        self._push(b"", LAST)
        self.out.flush()


class Opened:
    """Reads a backup, in the order it was written. Nothing that was changed on the way gets through."""

    def __init__(self, src: IO[bytes], key: str) -> None:
        opens, tells = _bytes(PERSON, key)
        head = head_of(src)
        self.src, self.head = src, head
        try:
            signed = base64.b64decode(head.pop("signed"))
            line = json.dumps(head, sort_keys=True).encode()
            nacl.signing.VerifyKey(tells).verify(line, signed)
            one = nacl.public.SealedBox(nacl.public.PrivateKey(opens)).decrypt(base64.b64decode(head["key"]))
            self.state = box.crypto_secretstream_xchacha20poly1305_state()
            box.crypto_secretstream_xchacha20poly1305_init_pull(self.state, base64.b64decode(head["start"]), one)
        except (KeyError, ValueError, nacl.exceptions.CryptoError):
            raise Unreadable("That key isn't the one of this backup, or its first line was changed.") from None

    def _pull(self) -> tuple[bytes, int]:
        size = int.from_bytes(self.src.read(4), "big")
        try:
            if not 0 < size <= 2 * CHUNK or len(data := self.src.read(size)) != size:
                raise ValueError
            got, tag = box.crypto_secretstream_xchacha20poly1305_pull(self.state, data, None)
        except (ValueError, RuntimeError, nacl.exceptions.CryptoError):
            raise Unreadable("The backup is damaged or was cut short. Take another one.") from None
        return bytes(got), int(tag)

    def part(self) -> Iterator[bytes]:
        open_up = zlib.decompressobj()
        while True:
            data, tag = self._pull()
            if tag == LAST:
                raise Unreadable("The backup ends too early. Take another one.")
            yield open_up.decompress(data)
            if tag == END:
                yield open_up.flush()
                return

    def end(self) -> None:
        """That this was all of it."""
        if self._pull()[1] != LAST:
            raise Unreadable("There is more in the backup than it says.")
