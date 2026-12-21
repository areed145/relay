# Ops OS conventions

The [architecture](ops-os.md) says what each piece owns and how the pieces talk. This page says how each piece is
built, so that all seven feel like one system to the person running them and to the agent changing them. It is
written from how Sigint and Lattice already work, since those two have run longest on real data, and from the
choices the five newer pieces made on top of them.

A rule here is a default. A piece may break one for a reason, and says so in its own docs. When a convention
changes, change this page first, then the pieces. [Where pieces differ today](#where-pieces-differ-today) lists the
known gaps.

## Stack

| Concern | Convention |
|---|---|
| Language | Python 3.11 or later, typed throughout. `mypy --strict` and `ruff` (line length 130, rules `E F W I B UP`) pass on every commit. |
| HTTP | FastAPI on uvicorn. Request and response bodies are Pydantic models. |
| Agents | An MCP server built with FastMCP, started with `<piece> mcp` (stdio by default, `--transport http` to serve it). |
| Messages | Relay's client, the only code shared between pieces: `relay.client`, `relay.envelope`, `relay.registry` and `relay.subjects`. |
| Storage | One small database wrapper: SQLite for local runs and `memory` for tests, Postgres at a hub, picked by a URL such as `sqlite:///var/lib/<piece>/<piece>.db`. SQL is written once. |
| Packaging | `pyproject.toml` with hatchling, a package under `src/<piece>`, a `py.typed` marker, one console script named after the piece, and optional extras (`dev`, `docs`, `tui`) for what a server doesn't need. |
| Plug-ins | Anything a deployment adds at the edges is a plug-in under a `<piece>.<things>` entry-point group, such as `relay.bridges`, `dispatch.triggers`, `helm.adapters` and `conn.panels`. The core never imports a plug-in by name. |
| Outbox | Every change writes its event with `Outbox.record` in the same transaction as the change. A background task publishes the outbox to Relay and marks rows sent. Nothing publishes directly, so a change and its event can't disagree. |
| Tests | `pytest -q` runs without NATS or any neighbor. Neighbors are faked (httpx `MockTransport` for HTTP); tests that need a real `nats-server` skip without one. |
| Domain | No plant, house or equipment knowledge in code. Sites, kinds, ontologies, processes, policies, routes and panels are configuration. |

## One service, three doors

Each piece has one service class that holds every operation (`DispatchService`, `HelmService` and so on). The HTTP
API, the MCP server, the command line and the consoles all call it and add nothing of their own, so an operation
behaves the same whoever asks. Sigint's `service.core` (behind REST and MCP) and `ops` (behind the console and
`/ops`) are the model for this.

A person-facing tool and a remote one use the same calls: the terminal console can run against a local store or,
with `--connect URL` (`--url` in Lattice), against a running server over its HTTP API.

## APIs

### HTTP

- **Paths** live under `/api/`, are plural nouns in lower case with hyphens (`/api/cases`, `/api/cases/{id}/tasks`),
  and take ids from Lattice or from the piece itself. Actions that aren't a create, read, update or delete are a
  `POST` to a verb under the thing (`/api/commands/{id}/approve`). Lattice scopes everything under a namespace,
  `/api/ns/{ns}/...`; the other pieces scope by site in the query string. `/`, `/healthz`, `/docs` and static files
  sit outside `/api/`.
- **Fields** are `snake_case` in JSON, times are ISO 8601 in UTC with a `Z`, and ids are strings.
- **Errors** use FastAPI's shape, `{"detail": "..."}`, with a message a person can act on ("kind 'x.y' is not
  registered", not "KeyError"). Status codes:

    | Code | When |
    |---|---|
    | 400 | The request makes no sense |
    | 401 | No token, or a bad one |
    | 403 | A good token that may not do this |
    | 404 | No such thing |
    | 409 | It conflicts with the current state, such as approving a command that already ran |
    | 415 | A body that isn't JSON |
    | 422 | A body or payload that fails its schema, with the list of errors in `detail` |
    | 502 | A neighbor this call needed failed |
    | 503 | Not ready, such as not connected to NATS |

- **Paging** is `limit` with a default and a cap on every list (`Query(100, ge=1, le=1000)` is typical), and either
  `offset` for tables a person pages through or `since` (a time or a sequence number) for feeds that are read in
  order. A list that pages by offset also returns its `total`.
- **Versioning.** The HTTP API grows by adding: new fields, new routes, new optional parameters. A change that would
  break a caller adds a new route alongside the old one, and the old one stays until no piece calls it.
  `GET /api/info` returns the piece's `name`, `version` and public config. Message versions follow [Schemas](explanation/schemas.md#versions).
- **Docs.** Every route has a summary and appears in the piece's API reference page and its OpenAPI page at
  `/docs`.

### MCP

Tools are verbs on the service (`list_cases`, `request_command`, `ask`), take and return the same shapes as the
HTTP API, and say in their description what they change. Agents may read and request. Anything that needs a
person's say, such as approving a Helm command, is not an MCP tool.

### Command line

One command per piece. With no arguments it opens the terminal console where the piece has one; `serve` runs it
headless; `mcp` serves agents; `demo` starts it with sample data and nothing else to set up; `check` validates a
config file. Scripting commands print tables for a person and take `--json` for a program. Help uses
rich-argparse.

## Messages

- **Envelope.** Every message on Relay uses the [envelope](explanation/envelope.md): `id`, `source`, `kind`,
  `schema`, `time`, `sent`, `entities`, `correlation` and `data`. Build it with `relay.envelope`; never write the
  JSON by hand.
- **Subjects** are `<domain>.<site>.<kind>.<event>` ([Subjects](explanation/subjects.md)). Each piece publishes
  under one domain of its own: `lattice`, `sigint`, `work` (Dispatch), `control` (Helm) and `agents` (Seer). Events
  are past-tense verbs: `opened`, `closed`, `requested`, `approved`, `given`.
- **Schemas.** Each kind a piece publishes has a Pydantic model and a registered JSON Schema version
  ([Schemas](explanation/schemas.md)). A version never changes once something consumes it; a breaking change is a
  new version.
- **Entities.** `entities` holds the Lattice ids the message is about, and nothing else is used as a key between
  pieces.
- **Correlation.** A message caused by another carries the cause's `correlation`, or its `id` if it had none
  (`Envelope.reply()` does this). A piece that stores something started by a message stores that correlation with
  it and puts it on every message it publishes about that thing, so an alert, its case, the case's tasks, a Seer
  answer and a Helm command share one value. Something started by a person starts a new correlation.
- **Consuming.** A consumer is idempotent on the envelope `id`, reads `schema` before `data`, and ignores fields it
  doesn't know.

## UI

### Docs

MkDocs Material, built with `mkdocs build --strict`, in the shared areed145 style: Grafana dark grays, one cyan
accent (`#36e8ff`), DM Sans for text and JetBrains Mono for code. The logo's own colors appear only on the logo and
the wordmark, through `docs/stylesheets/brand.css`. Each site has the same sections, following
[Diátaxis](https://diataxis.fr/), each in its own folder under `docs/`:

| Section | Folder | Holds |
|---|---|---|
| Home | `index.md` | The guiding sentence in a card under the logo, and "Part of Ops OS" |
| Tutorials | `tutorials/` | Lessons that take a newcomer from nothing to a working result, starting with Getting started |
| How-to guides | `how-to/` | Steps for one job: install, deploy, connect, write a plug-in |
| Reference | `reference/` | Facts to look up: configuration, command line, HTTP API, MCP tools, events |
| Explanation | `explanation/` | Why it works the way it does, starting with the scope page (`explanation/scope.md`); decision records go in `explanation/decisions/` |
| Project | `project/` | `plan.md`, `roadmap.md` and `gaps.md`, linked to Relay's milestones |

Relay also has the Ops OS section: the architecture (`ops-os.md`), the Ops OS plan, roadmap and gaps (`ops-os/`)
and this page. Diagrams are Mermaid with pan and zoom.

### Web console

Each piece serves one page at `/` (`src/<piece>/static/console.html`) in the same tokens as the docs:

| Token | Value |
|---|---|
| Canvas | `#111217` |
| Panel | `#181b1f` |
| Line | `#2c2f35` |
| Ink | `#f3f1ee` |
| Muted | `#9fa1ab` |
| Accent | `#36e8ff` |
| Accent soft (selected row) | `#163237` |
| OK, warn, bad | `#4ade80`, `#fbbf24`, `#f87171` |
| Chart series, in order | cyan, pink, green, orange, violet, amber |

Color carries state (OK, warn, bad) and the selection; it never decorates.

### Terminal console

Pieces that people work by hand ship a keyboard console in [Textual](https://textual.textualize.io), like Sigint's
and Lattice's:

- A **splash banner** at launch: the piece's terminal logo mark beside its name in figlet, in the logo's colors.
  This is the only place brand colors appear. `--no-splash` skips it, and nothing prints off a terminal or with
  `NO_COLOR` set, so container logs and MCP's stdio stay clean.
- **Numbered tabs**: `1` Home, then the piece's main lists, each switched by its digit. Tabs past the first five
  have keys but stay out of the footer.
- **Keys**: `?` shows every key, `q` quits, `r` refreshes, `/` searches or filters. Single letters act on the
  selected row, and the footer shows only the keys that matter on the current tab.
- **A status line** above the footer: where the console is connected, who it acts as, and the result of the last
  action.
- **Screen chrome** in the shared dark tokens above, with the accent on the header and the cursor row.

The console reads through the same service or HTTP API as everything else and writes only the piece's own data.

## Operations

| Concern | Convention |
|---|---|
| Configuration | One YAML file per node, then `<PIECE>_*` environment variables, then command-line flags, each overriding the last. Models refuse unknown keys. `<piece> check` validates a file without starting anything. |
| Secrets | Never in a config file. The file names them as `${ENV_VAR}` and the piece reads the environment when it loads. Startup logs say which secrets are missing, never their values. |
| Sign-in | Today, a bearer token in `Authorization: Bearer ...` on every route but `/`, `/healthz` and webhooks (which carry their own), scoped per client to what it may read or write where a piece has several clients. With no token configured, a piece serves only loopback, as Sigint does, and its startup log says so. Shared sign-in (Microsoft at work, Authentik or Keycloak at home) is [planned](https://github.com/areed145/relay/issues/35) and will replace per-piece tokens. |
| Logging | Standard `logging`, one logger per module named `<piece>.<module>`, to stderr, as `time level name: message`. Log what happened and to what (ids, not payloads), never a secret. |
| Health | `GET /healthz` returns 200 when the piece can do its job and 503 with the reason when it can't (for example, no NATS). It needs no token. The image's `HEALTHCHECK` calls it. |
| Container image | One `Dockerfile` per repo: `python:3.13-slim`, a non-root user named after the piece, the piece's own port, `HEALTHCHECK` on `/healthz`, and `CMD ["<piece>", "serve"]`. |
| Ports | Lattice 8095, Relay 8096, Dispatch 8100, Helm 8102, Seer 8104, Conn 8090. Sigint serves on 8000 today. |
| Demo | `<piece> demo` runs the piece alone, with an embedded store and sample data, so anyone can try it in one command. |
| Neighbors | Every neighbor is optional. A missing one is logged once and retried; the rest of the piece keeps working. |

## Where pieces differ today

Sigint and Lattice came first, and the newer pieces settled some choices differently. These are the gaps between
this page and the code, to close as each piece is next worked on.

| Piece | Differs in |
|---|---|
| Lattice | Starlette instead of FastAPI; errors as `{"error": "..."}`; no MCP server; setuptools; no `mypy --strict`; no `demo` command; info at `/api` rather than `/api/info` |
| Sigint | Routes at the root rather than under `/api/`; no `/api/info`; health at `/health`; API key in `X-API-Key` as well as bearer; port 8000; no `mypy --strict`; the `mcp` SDK instead of FastMCP; terminal console uses green as its accent instead of the shared tokens |
| Dispatch, Helm, Seer | Resource routes at the root (`/cases`, `/commands`, `/answers`) rather than under `/api/` |
| Lattice, Relay, Dispatch, Helm, Seer, Conn | With no token configured, serve anyone rather than only loopback |
| Dispatch, Helm, Seer, Conn | No terminal console yet; lists page by `limit` only |
| Lattice and Sigint | Terminal banners still draw the old logos; neither publishes on Relay yet ([phase 2](https://github.com/areed145/relay/milestone/2)) |
