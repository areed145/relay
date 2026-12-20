"""The schema registry: which message kinds exist, and what each version's payload looks like.

A kind has numbered versions, each a JSON Schema for ``data``. A producer names the version it follows in the
envelope's ``schema`` field; a version is never changed in place once consumers depend on it, a new one is added.

Kinds come from YAML or JSON files (checked into the repo that owns them) and from the HTTP API, and are kept in
the store. A file holds one kind or a list under ``kinds:``::

    kind: ha.state.changed
    description: A Home Assistant entity changed state
    versions:
      1:
        type: object
        required: [entity_id, new_state]
        properties: {entity_id: {type: string}, new_state: {type: [object, "null"]}}
"""

from __future__ import annotations

import json
import threading
from collections.abc import Iterable
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Any

import yaml
from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError

from .envelope import Envelope
from .store import KindRow, Store, open_store
from .subjects import Kind


class Mode(StrEnum):
    STRICT = "strict"  # unknown kinds are rejected
    OPEN = "open"  # unknown kinds pass with only the envelope checked


class ValidationFailed(ValueError):
    def __init__(self, kind: str, errors: list[str]) -> None:
        super().__init__(f"{kind}: " + "; ".join(errors))
        self.kind = kind
        self.errors = errors


@dataclass(slots=True)
class KindDef:
    kind: str
    description: str = ""
    versions: dict[int, dict[str, Any]] = field(default_factory=dict)

    @property
    def latest(self) -> int:
        return max(self.versions) if self.versions else 0

    def as_dict(self) -> dict[str, Any]:
        return {"kind": self.kind, "description": self.description, "latest": self.latest,
                "versions": {str(v): s for v, s in sorted(self.versions.items())}}


class Registry:
    def __init__(self, store: Store | None = None, mode: Mode | str = Mode.STRICT) -> None:
        self.store = store or open_store(None)
        self.mode = Mode(mode)
        self._lock = threading.Lock()
        self._kinds: dict[str, KindDef] = {}
        self._validators: dict[tuple[str, int], Draft202012Validator] = {}
        self.reload()

    @classmethod
    def from_paths(cls, paths: Iterable[str | Path], mode: Mode | str = Mode.STRICT, store: Store | None = None) -> Registry:
        """A registry holding the kinds in these files or directories (in memory unless ``store`` is given)."""
        reg = cls(store, mode)
        reg.load_files(paths)
        return reg

    # -- loading ---------------------------------------------------------------------------------------------
    def reload(self) -> None:
        kinds: dict[str, KindDef] = {}
        for row in self.store.kinds():
            self._add_row(kinds, row)
        with self._lock:
            self._kinds = kinds
            self._validators.clear()

    @staticmethod
    def _add_row(kinds: dict[str, KindDef], row: KindRow) -> None:
        kd = kinds.setdefault(row.kind, KindDef(row.kind, row.description))
        kd.versions[row.version] = row.schema
        if row.description:
            kd.description = row.description

    def register(self, kind: str, version: int, schema: dict[str, Any], description: str = "") -> KindDef:
        Kind.parse(kind)
        if version < 1:
            raise ValueError("version must be 1 or more")
        try:
            Draft202012Validator.check_schema(schema)
        except SchemaError as e:
            raise ValueError(f"{kind} v{version}: invalid JSON Schema: {e.message}") from e
        row = self.store.put_kind(kind, version, schema, description)
        with self._lock:
            self._add_row(self._kinds, row)
            self._validators.pop((kind, version), None)
            return self._kinds[kind]

    def load_files(self, paths: Iterable[str | Path]) -> list[str]:
        """Register every kind in these files or directories (``*.yaml``, ``*.yml``, ``*.json``)."""
        loaded: list[str] = []
        for p in paths:
            path = Path(p)
            files = sorted(f for ext in ("*.yaml", "*.yml", "*.json") for f in path.rglob(ext)) if path.is_dir() \
                else [path]
            for f in files:
                doc = yaml.safe_load(f.read_text()) if f.suffix != ".json" else json.loads(f.read_text())
                for spec in doc.get("kinds", [doc]) if isinstance(doc, dict) else doc:
                    for v, schema in spec.get("versions", {}).items():
                        self.register(spec["kind"], int(v), schema, spec.get("description", ""))
                    loaded.append(spec["kind"])
        return loaded

    # -- reading ---------------------------------------------------------------------------------------------
    def kinds(self) -> list[KindDef]:
        with self._lock:
            return sorted(self._kinds.values(), key=lambda k: k.kind)

    def get(self, kind: str) -> KindDef | None:
        with self._lock:
            return self._kinds.get(kind)

    def latest(self, kind: str) -> int | None:
        kd = self.get(kind)
        return kd.latest if kd and kd.versions else None

    # -- checking --------------------------------------------------------------------------------------------
    def _validator(self, kind: str, version: int) -> Draft202012Validator | None:
        with self._lock:
            key = (kind, version)
            if key not in self._validators:
                kd = self._kinds.get(kind)
                if kd is None or version not in kd.versions:
                    return None
                self._validators[key] = Draft202012Validator(kd.versions[version])
            return self._validators[key]

    def errors(self, env: Envelope) -> list[str]:
        """Everything wrong with this message's payload; an empty list means it passes."""
        kd = self.get(env.kind)
        if kd is None:
            return [] if self.mode is Mode.OPEN else [f"kind {env.kind!r} is not registered"]
        v = self._validator(env.kind, env.schema_version)
        if v is None:
            return [f"{env.kind} has no schema version {env.schema_version} (known: {sorted(kd.versions)})"]
        return [f"{'/'.join(map(str, e.absolute_path)) or '(data)'}: {e.message}"
                for e in sorted(v.iter_errors(env.data), key=lambda e: list(map(str, e.absolute_path)))]

    def check(self, env: Envelope) -> None:
        errs = self.errors(env)
        if errs:
            raise ValidationFailed(env.kind, errs)
