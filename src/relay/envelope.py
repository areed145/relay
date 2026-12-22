"""The envelope: the header every Relay message carries, whatever its payload.

On the wire a message's body is the whole envelope as JSON (CloudEvents' "structured" mode), and the NATS headers
repeat the few fields a router needs without parsing the body: ``Nats-Msg-Id`` (JetStream deduplication),
``Relay-Kind`` and ``Relay-Schema``.
"""

from __future__ import annotations

import json
import os
import threading
import time as _time
from datetime import UTC, datetime, timedelta
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .subjects import Kind, Subject, check_token

_CROCKFORD = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"


_last_id = 0
_id_lock = threading.Lock()


def new_id() -> str:
    """A ULID: 26 characters, sortable by creation time, unique without coordination.

    Monotonic within a process: ids made in the same millisecond still sort in the order they were made.
    """
    global _last_id
    ms = int(_time.time() * 1000)
    with _id_lock:
        n = (ms << 80) | int.from_bytes(os.urandom(10), "big")
        if n <= _last_id:
            n = _last_id + 1
        _last_id = n
    return "".join(_CROCKFORD[(n >> (5 * i)) & 31] for i in reversed(range(26)))


def made_at(ident: str) -> datetime | None:
    """When a ULID was made, alone or behind a prefix such as ``case_``. None for any other kind of id."""
    n, text = 0, ident.rpartition("_")[2].upper()
    if len(text) != 26 or text[0] > "7" or any(ch not in _CROCKFORD for ch in text):
        return None
    for ch in text[:10]:
        n = n << 5 | _CROCKFORD.index(ch)
    t = datetime(1970, 1, 1, tzinfo=UTC) + timedelta(milliseconds=n) if n < 1 << 47 else None
    return t if t and datetime(2020, 1, 1, tzinfo=UTC) < t < utcnow() + timedelta(days=1) else None


def utcnow() -> datetime:
    return datetime.now(UTC)


class Source(BaseModel):
    """Who published a message: one service at one site."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    service: str
    site: str

    @field_validator("service", "site")
    @classmethod
    def _token(cls, v: str) -> str:
        return check_token(v)

    def __str__(self) -> str:
        return f"{self.service}@{self.site}"


class Envelope(BaseModel):
    """One message. ``time`` is when the event happened; ``sent`` is when it was published."""

    model_config = ConfigDict(extra="forbid", populate_by_name=True)

    id: str = Field(default_factory=new_id, description="Unique message id, for deduplication")
    source: Source = Field(description="The service and site that published it")
    kind: str = Field(description="The registered message type, such as sigint.alert.opened")
    schema_version: int = Field(default=1, alias="schema", ge=1, description="Schema version the payload follows")
    time: datetime = Field(default_factory=utcnow, description="When the event happened")
    sent: datetime | None = Field(default=None, description="When it was published, set by the client")
    entities: list[str] = Field(default_factory=list, description="Lattice entity ids the message is about")
    correlation: str | None = Field(default=None, description="Ties a chain of messages together")
    causation: str | None = Field(default=None, description="The id of the message that directly caused this one")
    data: Any = Field(default=None, description="The payload")

    @field_validator("kind")
    @classmethod
    def _kind(cls, v: str) -> str:
        Kind.parse(v)
        return v

    @field_validator("time", "sent")
    @classmethod
    def _aware(cls, v: datetime | None) -> datetime | None:
        if v is not None and v.tzinfo is None:
            return v.replace(tzinfo=UTC)
        return v

    @model_validator(mode="after")
    def _entities(self) -> Envelope:
        self.entities = list(dict.fromkeys(e for e in self.entities if e))
        return self

    @property
    def subject(self) -> Subject:
        return Kind.parse(self.kind).subject(self.source.site)

    def headers(self) -> dict[str, str]:
        h = {"Nats-Msg-Id": self.id, "Relay-Kind": self.kind, "Relay-Schema": str(self.schema_version)}
        if self.correlation:
            h["Relay-Correlation"] = self.correlation
        if self.causation:
            h["Relay-Causation"] = self.causation
        return h

    def encode(self) -> bytes:
        return self.model_dump_json(by_alias=True, exclude_none=True).encode()

    @classmethod
    def decode(cls, body: bytes | str) -> Envelope:
        return cls.model_validate_json(body)

    def reply(self, kind: str, data: Any, source: Source, **kw: Any) -> Envelope:
        """A message caused by this one: same entities, the same correlation (or this id), and this id as its cause."""
        kw.setdefault("entities", list(self.entities))
        kw.setdefault("causation", self.id)
        return Envelope(source=source, kind=kind, data=data, correlation=self.correlation or self.id, **kw)

    # CloudEvents 1.0 (JSON format), for Event Hubs, Kafka and anything else that speaks it.
    def to_cloudevent(self) -> dict[str, Any]:
        ce: dict[str, Any] = {
            "specversion": "1.0",
            "id": self.id,
            "source": f"/relay/{self.source.site}/{self.source.service}",
            "type": self.kind,
            "time": self.time.isoformat(),
            "dataschema": f"relay:{self.kind}/v{self.schema_version}",
            "datacontenttype": "application/json",
            "subject": str(self.subject),
            "data": self.data,
        }
        if self.entities:
            ce["relayentities"] = " ".join(self.entities)
        if self.correlation:
            ce["relaycorrelation"] = self.correlation
        if self.causation:
            ce["relaycausation"] = self.causation
        if self.sent:
            ce["relaysent"] = self.sent.isoformat()
        return ce

    @classmethod
    def from_cloudevent(cls, ce: dict[str, Any]) -> Envelope:
        if ce.get("specversion") != "1.0":
            raise ValueError("only CloudEvents 1.0 is supported")
        parts = str(ce["source"]).strip("/").split("/")
        if len(parts) != 3 or parts[0] != "relay":
            raise ValueError(f"source {ce['source']!r} is not /relay/<site>/<service>")
        schema = 1
        ds = str(ce.get("dataschema", ""))
        if "/v" in ds:
            schema = int(ds.rsplit("/v", 1)[1])
        return cls(
            id=ce["id"],
            source=Source(site=parts[1], service=parts[2]),
            kind=ce["type"],
            schema_version=schema,
            time=ce.get("time") or utcnow(),
            sent=ce.get("relaysent"),
            entities=str(ce.get("relayentities", "")).split(),
            correlation=ce.get("relaycorrelation"),
            causation=ce.get("relaycausation"),
            data=ce.get("data"),
        )

    def __str__(self) -> str:
        return f"{self.subject} {self.id} {json.dumps(self.data, default=str)[:120]}"
