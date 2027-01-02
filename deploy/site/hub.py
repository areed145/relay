"""What a hub runs besides what a site that works alone does: each piece's config, and its container."""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

import passkeys

Bundle = dict[str, Any]
Given = Callable[..., dict[str, str]]
# Each piece that only a hub has: its port, and what it does
PIECES = {
    "lattice": (8095, "knows what there is, and how it connects"),
    "helm": (8102, "asks before equipment is changed, and keeps a record of it"),
    "seer": (8104, "keeps lessons"),
    "conn": (8110, "is the one screen"),
    "dossier": (8106, "reads documents"),
}
TOKENS = ["LATTICE_TOKEN", "HELM_TOKEN", "HELM_SETUP_TOKEN", "DISPATCH_HELM_TOKEN", "SEER_TOKEN", "SEER_DISPATCH_TOKEN",
          "SEER_HELM_TOKEN", "CONN_TOKEN"]  # fmt: skip
MODEL = {"ANTHROPIC_API_KEY": "a key of Anthropic's API, which Seer asks"}


def of(bundle: Bundle) -> list[str]:
    return [p for p in PIECES if p != "dossier" or "documents" in bundle]


def sign_in(person: str) -> str:
    """The name of the token with which a person opens Conn."""
    return f"CONN_TOKEN_{re.sub(r'[^a-z0-9]', '_', person).upper()}"


def links(address: str) -> dict[str, str]:
    """Where a page on a phone leads."""
    to = {"case": "#/case/{case_id}", "triage": "#/", "command": "#/command/{command_id}", "handover": "#/handover/{handover_id}",
          "visit": "#/out", "reach": "#/reach/{test}", "note": "#/notes"}  # fmt: skip
    return {k: f"{address.rstrip('/')}/m/{v}" for k, v in to.items()}


def watched(bundle: Bundle) -> dict[str, Any]:
    """Relay asks whether each piece still works. Two it pages for itself, since no case can be opened without them."""
    people = list(bundle["people"])
    at = {p: {"url": f"http://{p}:{port}"} for p, (port, _) in PIECES.items() if p in of(bundle)}
    means = {"lattice": "new readings may come without the name of their thing", "helm": "no command can be asked for",
             "seer": "no lesson can be looked up", "conn": "pages still come, but can't be answered on the phone",
             "dossier": "new documents aren't read"}  # fmt: skip
    return {"every": "15s", "after": "2m", "watch": {
        **{p: x | {"means": means[p]} for p, x in at.items()},
        **passkeys.watched(bundle),
        "sigint": {"url": "http://sigint:8000", "path": "/readyz", "means": "no alarm can go off until it is back"},
        "dispatch": {"url": "http://dispatch:8100", "page": people, "means": "alarms page nobody until it is back"},
        "nats": {"page": people, "means": "no reading or alarm gets through until it is back"},
    }}  # fmt: skip


def configs(bundle: Bundle) -> dict[str, dict[str, Any]]:
    """The file of each piece that only a hub has. What a site decides, such as who approves what, comes with its setup."""
    site, project = bundle["site"], bundle["project"]
    bus: dict[str, Any] = {"site": site, "nats": {"servers": ["nats://nats:4222"], "user": site}, "relay": {"enabled": True}}
    lattice = {"url": "http://lattice:8095", "namespace": project, "token": "${LATTICE_TOKEN}"}
    around = {"relay": ("relay:8096", "RELAY_TOKEN"), "sigint": ("sigint:8000", "SIGINT_API_KEY"),
              "dispatch": ("dispatch:8100", "DISPATCH_TOKEN"), "lattice": ("lattice:8095", "LATTICE_TOKEN"),
              "helm": ("helm:8102", "HELM_TOKEN"), "seer": ("seer:8104", "SEER_TOKEN"),
              "dossier": ("dossier:8106", "DOSSIER_TOKEN")}  # fmt: skip
    has = {p: {"url": f"http://{at}", "token": f"${{{t}}}"} for p, (at, t) in around.items() if p != "dossier" or p in of(bundle)}
    model = "model" in bundle
    out: dict[str, dict[str, Any]] = {
        "lattice": {
            "auth": {"token_env": "LATTICE_TOKEN", "protect_reads": False},  # sites look their things up without a token
            "ui": {"default_namespace": project},
            "relay": {"url": "http://relay:8096", "token_env": "RELAY_TOKEN", "namespaces": [project]},
        },
        "helm": bus | {
            "service": "helm", "store": "sqlite:////var/lib/helm/helm.db",
            "http": {"port": 8102, "token": "${HELM_TOKEN}", "callers": [
                {"name": "service:install", "token": "${HELM_SETUP_TOKEN}", "may": ["setup"]},
                {"name": "service:dispatch", "token": "${DISPATCH_HELM_TOKEN}"},
                {"name": "agent:seer", "token": "${SEER_HELM_TOKEN}"}]},
            "lattice": lattice,
            "adapters": {},
        },
        "seer": bus | {
            "service": "seer", "store": "sqlite:////var/lib/seer/seer.db",
            "http": {"port": 8104, "token": "${SEER_TOKEN}"},
            "provider": {"type": "anthropic" if model else "echo"},
            "dispatch": {"url": "http://dispatch:8100", "token": "${SEER_DISPATCH_TOKEN}", "agent": "seer"},
            "lattice": lattice,
            "helm": {"url": "http://helm:8102", "token": "${SEER_HELM_TOKEN}"},
            "relay_api": {"url": "http://relay:8096", "token": "${RELAY_TOKEN}"},
        } | ({"spending": {"monthly": bundle["model"]}} if model else {}),
        "conn": {
            "site": site, "viewer": next(iter(bundle["people"])),
            # the terminal console opens with the shared token only, by which Conn can't tell who somebody is
            "http": {"port": 8110, "token": "${CONN_TOKEN}", "console": False,
                     "callers": [] if "sign_in" in bundle else
                     [{"name": p, "token": f"${{{sign_in(p)}}}"} for p in bundle["people"]]},
            "neighbors": has,
            "panels": ["triage", "on_call", "health", "sites", "sources", "state", "work", "undecided", "cases", "alerts",
                       "commands", "answers"],
        },
    }  # fmt: skip
    if "dossier" in of(bundle):
        out["dossier"] = bus | {
            "service": "dossier", "store": "sqlite:////var/lib/dossier/dossier.db", "files": "/var/lib/dossier/files",
            "folders": {"documents": "/documents"}, "lattice": {"url": "http://lattice:8095", "token": "${LATTICE_TOKEN}"},
            "http": {"port": 8106, "token": "${DOSSIER_TOKEN}"}, "every": "1h",
        }  # fmt: skip
    who = passkeys.configs(bundle)
    out["conn"] |= who["conn"]
    return out | ({"badge": who["badge"]} if "badge" in who else {})


def containers(
    bundle: Bundle, images: dict[str, str], given: Given, files: dict[str, str], mark: Callable[[str], Any]
) -> dict[str, Any]:
    """Those pieces. Each waits for Relay, which makes the streams they listen to (areed145/relay#815)."""
    nats = {"NATS_PASSWORD": "${SITE_NATS_PASSWORD:?}"}
    env = {
        "lattice": given("LATTICE_TOKEN", "RELAY_TOKEN") | {"LATTICE_CONFIG": "/etc/lattice/lattice.yaml"},
        "helm": given("HELM_TOKEN", "HELM_SETUP_TOKEN", "DISPATCH_HELM_TOKEN", "SEER_HELM_TOKEN", "LATTICE_TOKEN"),
        "seer": given("SEER_TOKEN", "SEER_DISPATCH_TOKEN", "SEER_HELM_TOKEN", "LATTICE_TOKEN", "RELAY_TOKEN",
                      *(MODEL if "model" in bundle else ())),
        "conn": given("CONN_TOKEN", *([passkeys.secret(bundle)] if "sign_in" in bundle else map(sign_in, bundle["people"])),
                      "RELAY_TOKEN", "SIGINT_API_KEY", "DISPATCH_TOKEN",
                      "LATTICE_TOKEN", "HELM_TOKEN", "SEER_TOKEN", *(["DOSSIER_TOKEN"] if "documents" in bundle else [])),
        "dossier": given("DOSSIER_TOKEN", "LATTICE_TOKEN") if "documents" in bundle else {},
    }  # fmt: skip
    out = {}
    for p in of(bundle):
        port = PIECES[p][0]
        out[p] = {
            "image": images[p],
            "labels": mark(files[p]),
            "environment": env[p] | {f"{p.upper()}_{k}": v for k, v in nats.items() if p in ("helm", "seer", "dossier")},
            # sites ask Lattice, and people open Conn. The others are for this machine
            "ports": [f"{port}:{port}" if p in ("lattice", "conn") else f"127.0.0.1:{port}:{port}"],
            "volumes": [f"./{p}.yaml:/etc/{p}/{p}.yaml:ro", *([f"{p}-data:/var/lib/{p}"] if p != "conn" else []),
                        *([f"{bundle['documents']}:/documents:ro"] if p == "dossier" else [])],
            "depends_on": {"relay": {"condition": "service_healthy"}},
            "restart": "unless-stopped",
        }  # fmt: skip
    return out
