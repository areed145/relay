# Ops OS conventions

The [architecture](ops-os.md) says what each piece owns and how the pieces talk. This page says how each piece is
built, so that all seven feel like one system to the person running them and to the agent changing them.

It describes the target: clean, consistent code and one way of working across the seven, not a record of how any
one piece happens to work today. It starts from what Sigint and Lattice proved on real data and the choices the five
newer pieces made. Where a piece falls short, that is a gap to fix, not a reason to bend the rule.
`tools/check_conventions.py` checks the parts a script can see (see [Checking a repo](#checking-a-repo)), and
[Where pieces differ today](#where-pieces-differ-today) lists the rest.

A piece may break a rule for a reason it writes down as a [decision record](#decisions). When a convention changes,
change this page first, then the pieces.

## Repository

Every repo has the same shape:

```text
<piece>/
├── src/<piece>/              the package, with py.typed
│   ├── service.py            the one service class (see "One service, three doors")
│   ├── app.py                HTTP API
│   ├── mcp_server.py         MCP server
│   ├── cli.py                the command
│   ├── settings.py           configuration models
│   ├── migrations/           numbered SQL migrations
│   └── static/               the web console
├── tests/
├── docs/                     MkDocs site, organized by Diátaxis (see "Docs")
├── examples/                 sample configs, one per deployment shape
├── .devcontainer/            the shared dev container (see "Developer kit")
├── .vscode/                  shared settings, extensions, tasks and launch configs
├── .claude/                  Claude Code settings, hooks and skills
├── .mcp.json                 the piece's own MCP server, for Claude Code
├── .github/
│   ├── workflows/ci.yml      lint, types, tests, docs
│   ├── workflows/claude.yml  @claude on issues and pull requests (and claude-review.yml)
│   ├── workflows/docs.yml    publish the docs site
│   ├── dependabot.yml
│   ├── pull_request_template.md
│   └── ISSUE_TEMPLATE/
├── CLAUDE.md                 guiding principle, Ops OS section, the repo's own conventions
├── README.md                 with the "Part of Ops OS" section
├── CHANGELOG.md
├── CONTRIBUTING.md
├── SECURITY.md
├── LICENSE
├── Dockerfile
├── Makefile
├── .pre-commit-config.yaml
├── mkdocs.yml
└── pyproject.toml
```

- **Default branch** is `main`. Work happens on branches and lands by pull request.
- **Make targets** are the same everywhere, so nobody has to learn a repo before working in it: `make install`
  (editable install with `dev` and `docs`), `make lint` (`ruff check` and `ruff format --check`), `make types`
  (`mypy`), `make test` (`pytest -q`), `make docs` (`mkdocs build --strict`), `make check` (all four) and
  `make demo`. CI runs the same commands, never its own variants.
- **Pre-commit** runs `ruff check --fix` and `ruff format` before every commit.
- **README** has, in this order: the guiding sentence, what it does in a paragraph, a quick start (`pip install`
  and `<piece> demo`), links to the docs, and "Part of Ops OS".
- **Issues and pull requests** use the same templates in every repo. Labels are the shared set: `bug`,
  `enhancement`, `documentation`, `roadmap`, and one label per piece (`lattice`, `relay` and so on) so Relay's
  roadmap issues can name the repo where the work lands.
- **CLAUDE.md** has the guiding principle, the Ops OS section (identical across the seven apart from the piece's own
  paragraph) and the repo's own conventions, and points here for everything shared.

## Developer kit

Every repo carries the same developer kit, so a person in VS Code and Claude Code in a terminal get the same
environment, commands and guard rails in all seven. Its source is `tools/devkit/` in Relay's repo, and
`tools/sync_devkit.py` writes it into each repo; change it there and sync, never in one repo alone.

```bash
python tools/sync_devkit.py --siblings           # write the kit into the seven repos cloned side by side
python tools/sync_devkit.py --siblings --check   # exit 1 if any repo has drifted
```

Relay's *Dev kit* workflow runs that check on the seven `main` branches every night and when a source changes. After a change to a source,
merge the copy in each piece; the workflow is red until its next run after that, which you can also start by hand.

The dev container, the drills and the tests that start NATS run the version that a site gets. Its version is `NATS` in Relay's `tools/release.py`:
change it there and sync, which also writes it to any other workflow with a `NATS_VERSION`.

To set up a machine with all seven, see [Work on all seven repos](how-to/workspace.md).

| Part | What it gives |
|---|---|
| `.devcontainer/` | Python 3.13, `nats-server`, NATS JetStream on `localhost:4222`, Postgres on `localhost:5432`, `uv`, pre-commit, the GitHub CLI and Claude Code. It mounts the folder that holds the repo, so the other repos cloned beside it are there too, and in a Codespace it clones them. |
| `ops-os.code-workspace`, `tools/ops-os.sh` | Written beside the seven by Relay's `tools/ops-os.sh setup`: one VS Code window over all seven, each folder with its own `.venv`, with tasks that clone and pull them, create each venv, run any Make target in every repo, run the drills, report the conventions and sync the kit. See [Work on all seven repos](how-to/workspace.md). |
| `.vscode/` | The interpreter in `.venv`, ruff as formatter (formatting only the lines you changed until a repo is formatted), mypy, pytest, the YAML schema for `mkdocs.yml`, recommended extensions, a task per Make target and launch configs for `serve`, `demo` and the terminal console. |
| `Makefile` | The targets under [Repository](#repository), plus `fix`, `serve-docs`, `serve`, `mcp` and `conventions` (this page's checker on the one repo). |
| `.pre-commit-config.yaml` | `ruff check --fix` and `ruff format` on staged files, and basic file hygiene. |
| `.claude/settings.json` | Hooks: after Claude edits a Python file, ruff applies its safe fixes and reports what's left; before `git commit`, ruff, mypy and pytest must pass or the commit is blocked. Permissions allow the Make targets without a prompt. |
| `.claude/skills/` | `/check`, `/ship` (the definition of done and the pull request), `/release`, `/add-route` (one service, three doors), `/add-subject` (a new event on Relay) and `/new-plugin`. |
| `.mcp.json` | The piece's own MCP server over stdio from `.venv`, so Claude can read real state while it builds. |
| `CLAUDE.md` | The "Working here" section: a short list of the commands, the definition of done and how work is tracked, pointing here for the rest; the same in all seven. |
| `.github/ISSUE_TEMPLATE/`, `pull_request_template.md` | Bug and gap forms that ask for where it was seen and when it is done, and a pull request template that links its issue and checks the definition of done. |
| `.github/workflows/triage.yml` | Labels a new issue `needs triage` and takes the label off once it has a type and a priority (see [Work tracking](#work-tracking)). |
| `.github/workflows/claude.yml`, `claude-review.yml` | `@claude` in an issue or pull request answers or makes the change, and every pull request gets a review against `CLAUDE.md` and this page. Both need the Claude GitHub App on the repo and a `CLAUDE_CODE_OAUTH_TOKEN` or `ANTHROPIC_API_KEY` secret, and skip without one. The review reads a pull request once: its check fails when nothing was reviewed, and warns when a later commit wasn't or when it only skimmed. It often only skims, so a green check doesn't stand in for the review by someone who didn't write the change. |

The hooks and the commit check apply ruff and mypy only where `pyproject.toml` configures them, so a repo that
hasn't adopted them yet isn't blocked on findings it never had; adopting them is the gap to close.

## Stack

| Concern | Convention |
|---|---|
| Language | Python 3.11 or later, typed throughout. `mypy --strict` and `ruff` (line length 130, rules `E F W I B UP`, and `ruff format`) pass on every commit. |
| HTTP | FastAPI on uvicorn. Request and response bodies are Pydantic models. |
| Agents | An MCP server built with FastMCP, started with `<piece> mcp` (stdio by default, `--transport http` to serve it). |
| Messages | Relay's client, the only code shared between pieces: `relay.client`, `relay.envelope`, `relay.registry` and `relay.subjects`. |
| Storage | One small database wrapper: SQLite for local runs and `memory` for tests, Postgres at a hub, picked by a URL such as `sqlite:///var/lib/<piece>/<piece>.db`. SQL is written once. See [Data](#data). |
| Packaging | `pyproject.toml` with hatchling, a package under `src/<piece>`, a `py.typed` marker, one console script named after the piece, and extras (`dev`, `docs`, `tui`) for what a server doesn't need. |
| Plug-ins | Anything a deployment adds at the edges is a plug-in under a `<piece>.<things>` entry-point group, such as `relay.bridges`, `dispatch.triggers`, `helm.adapters` and `conn.panels`. The core never imports a plug-in by name. |
| Domain | No plant, house or equipment knowledge in code. Sites, kinds, ontologies, processes, policies, routes and panels are configuration. |

## One service, three doors

Each piece has one service class that holds every operation (`DispatchService`, `HelmService` and so on). The HTTP
API, the MCP server, the command line and the consoles all call it and add nothing of their own, so an operation
behaves the same whoever asks, and is tested once.

A person-facing tool and a remote one use the same calls: the terminal console runs against a local store or, with
`--url URL`, against a running server over its HTTP API.

## APIs

### Events and requests

How the pieces connect is [decision 27](explanation/decisions/0027-events-on-nats-requests-over-http.md).

- **What happened is an event, on NATS.** The piece that did it says so once. See [Messages](#messages).
- **A question, or something asked of one piece, is a request to its owner, over HTTP,** or MCP for an agent. The caller knows at once whether it was answered, refused
  or not heard. The one exception is between sites joined only by the NATS link, where it may go as `rpc.*`.
- **An event says when to look, and the owner says what is true.** A piece that waits for something its neighbor publishes wakes on the event.
- **Asking on a timer is the backup,** for an event that was missed. A piece that only asks on a timer writes down why.

### HTTP

- **Paths.** Everything a program calls lives under `/api/`: plural nouns in lower case with hyphens
  (`/api/cases`, `/api/cases/{id}/tasks`). An action that isn't a create, read, update or delete is a `POST` to a
  verb under the thing (`/api/commands/{id}/approve`). Lattice scopes everything under a namespace,
  `/api/ns/{ns}/...`; the other pieces scope by site or by [project](ops-os/projects.md) in the query string. Only `/` (the console), `/web` (the
  web page), `/terminal/*` (what the served console runs on), `/m/` (a phone page, where a piece has one), `/healthz`, `/readyz`, `/metrics`, `/docs` and static files sit outside `/api/`.
- **Projects.** `GET /api/projects` lists the projects a piece has something of, from what its sites say: `name` (the namespace in
  Lattice), `sites`, `exercise`, `own` (the node's), and `open` and `urgent`, how many things there want a person. A list whose rows
  belong to a project takes `project=`, and applies it before its `limit`
  ([decision 23](explanation/decisions/0023-one-project-at-a-time.md)).
- **Cards.** `GET /api/cards?entity=<id>` has what a piece can show about one thing, in [one shape](reference/cards.md) for every piece, so that Conn and any other screen
  show it without knowing what it is ([decision 39](explanation/decisions/0039-a-piece-offers-cards.md)).
- **Fields** are `snake_case` in JSON. Times and ids follow [Ids and time](#ids-and-time).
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

- **Changes to a kept thing** that people edit name the version they change (`?version=3`), and get 409 when it isn't the
  current one. The same change again is not an error. A new thing is sent without a version
  ([decision 11](explanation/decisions/0011-an-alarm-on-its-own.md)).
- **Paging.** Every list takes `limit`, with a default and a cap (`Query(100, ge=1, le=1000)` is typical), and
  either `offset` for tables a person pages through or `since` (a time or a sequence number) for feeds read in
  order. A list that pages by offset returns `{"items": [...], "total": n}`.
- **Versioning.** The HTTP API grows by adding: new fields, new routes, new optional parameters. A change that would
  break a caller adds a new route beside the old one, and the old one stays until no piece calls it.
  `GET /api/info` returns the piece's `name`, `version` and public config.
- **Docs.** Every route has a summary, shows in the OpenAPI page at `/docs`, and is in the piece's API reference.

### MCP

Tools are verbs on the service (`list_cases`, `request_command`, `ask`), take and return the same shapes as the
HTTP API, and say in their description what they change. Agents may read and request. Anything that needs a
person's say, such as approving a Helm command, is not an MCP tool.

### Command line

One command per piece, with the same verbs everywhere:

| Command | What it does |
|---|---|
| `<piece>` | Opens the terminal console, where the piece has one; otherwise prints help |
| `<piece> serve` | Runs headless: the HTTP API, the terminal console in the browser, the web page and background work |
| `<piece> mcp` | Serves agents over MCP |
| `<piece> demo` | Runs alone with an embedded store and sample data |
| `<piece> check` | Validates a config file without starting anything |

Scripting commands print tables for a person and take `--json` for a program. Commands that read a config take
`--config` (`<PIECE>_CONFIG`), and commands that talk to a running piece take `--url` and `--token` (`<PIECE>_URL`,
`<PIECE>_TOKEN`). Help uses rich-argparse in the shared colors.

## Messages

- **Envelope.** Every message on Relay uses the [envelope](explanation/envelope.md): `id`, `source`, `kind`,
  `schema`, `time`, `sent`, `entities`, `correlation` and `data`. Build it with `relay.envelope`; never write the
  JSON by hand.
- **Subjects** are `<domain>.<site>.<kind>.<event>` ([Subjects](explanation/subjects.md)). Each piece publishes
  under one domain of its own: `lattice`, `sigint`, `work` (Dispatch), `control` (Helm), `agents` (Seer), `records`
  (Dossier) and `identity` (Badge). Events are past-tense verbs: `opened`, `closed`, `requested`, `approved`, `given`.
- **Schemas.** Each kind a piece publishes has a Pydantic model and a registered JSON Schema version
  ([Schemas](explanation/schemas.md)). A version never changes once something consumes it; a breaking change is a
  new version.
- **Outbox.** Every change writes its event with `Outbox.record` in the same transaction as the change. A
  background task publishes the outbox to Relay and marks rows sent. Nothing publishes directly, so a change and its
  event can't disagree.
- **Correlation.** A message caused by another carries the cause's `correlation`, or its `id` if it had none
  (`Envelope.reply()` does this). A piece that stores something started by a message stores that correlation with
  it and puts it on every message it publishes about that thing, so an alert, its case, the case's tasks, a Seer
  answer and a Helm command share one value. Something started by a person starts a new correlation.
- **Consuming.** A consumer is idempotent on the envelope `id`, reads `schema` before `data`, and ignores fields it
  doesn't know.

## Names

- **One word, one meaning.** The [glossary](ops-os/glossary.md) has every domain word, the piece that owns it, its
  class or schema, its subjects and the words not to use. Name classes, fields, routes, subjects and screens from it.
- **A new word gets a row first.** A new term, class in `models.py` or kind is added to the glossary in the same pull
  request, owned by the piece whose question it answers.
- **Qualify a shared word.** Where two pieces need one word, say whose: *entity kind* and *message kind*, *record
  source* and *data source*, *command action* and *Conn action*.

## Ids and time

- **Lattice ids are the only keys shared between pieces.** A message, alert, case, command and lesson point at
  entities by Lattice id, never by a tag name, a device id or a row number.
- **A piece's own ids** are a short prefix and a ULID from `relay.new_id()`: `case_01JF...`, `cmd_01JF...`,
  `ans_01JF...`. The prefix says what it is; the ULID sorts by time and needs no coordination.
- **Times** are stored and sent in UTC, as ISO 8601 with a `Z` (`2026-12-20T20:41:07Z`). Only consoles convert to
  local time, for display.
- **Clocks.** Every host keeps time with NTP. An envelope's `time` is the source's time for what happened and `sent` is
  when Relay's client sent it, so ages, expiries and time limits are honest across sites.
- **Durations** in config are `30s`, `15m`, `12h`, `7d` or `2w`.

## Data

- **Migrations.** Schema changes are numbered SQL files in `src/<piece>/migrations/` (`0001_init.sql`,
  `0002_add_due.sql`), written once for SQLite and Postgres with the wrapper's placeholders. The piece applies them
  at start-up, in order, recording each in a `schema_migrations` table. A migration is never edited after it ships;
  a fix is a new one.
- **Outbox** as above: the event row and the change commit together.
- **Retention.** Everything that grows has a limit in config, with a default. Operational rows (sent outbox rows,
  finished runs, Relay streams) expire by age. A piece's record of what happened is kept: Lattice's history and
  Helm's audit log are never pruned, only archived.
- **Ownership.** A piece writes only its own tables. Another piece's data is read through its API.

## UI

### Docs

MkDocs Material, built with `mkdocs build --strict`, in the shared areed145 style: Grafana dark grays, one cyan
accent (`#36e8ff`), DM Sans for text and JetBrains Mono for code. The logo's own colors appear only on the logo and
the wordmark, through `docs/stylesheets/brand.css`. The home page shows the guiding sentence in a card under the
logo and the "Part of Ops OS" section. Diagrams are Mermaid with pan and zoom.

Content is organized by [Diátaxis](https://diataxis.fr), with the same folders and nav order in every repo:

| Nav | Folder | Holds |
|---|---|---|
| Home | `docs/index.md` | The guiding sentence, what the piece does, "Part of Ops OS" |
| Tutorials | `docs/tutorials/` | Learning by doing, starting from `<piece> demo` |
| How-to guides | `docs/how-to/` | Steps for one task: install, configure, deploy, operate |
| Reference | `docs/reference/` | HTTP API, MCP tools, command line, configuration |
| Explanation | `docs/explanation/` | How it works, the scope page (`scope.md`) and decision records (`decisions/`) |
| Project | `docs/project/` | `index.md`, `plan.md`, `roadmap.md` and `gaps.md` |

Relay's site also has the Ops OS section after Home: this page, the [architecture](ops-os.md) and the Ops OS-wide
plan, roadmap and gaps.

### Web console

Each piece serves one page at `/web` (`src/<piece>/static/console.html`) in the same tokens as the docs. The terminal
console is the main one and has `/`; a piece without one yet serves this page there. Conn has several
pages with one header over them: its `/web` goes to the map, and the panels are at `/panels`. A piece a
person reaches from a phone (Conn, where a page's link lands) may also serve `/m/` (`static/mobile.html`): one
column, thumb-sized buttons, the same tokens, and hash routes such as `/m/#/case/<id>` so a link opens one thing.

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
| Stacked layers, from the bottom | cyan, green, violet, orange, pink, amber, then gray for the rest: color-blind people can't tell pink from green where they touch |

Color carries state (OK, warn, bad) and the selection; it never decorates.

### The smallest step

A person takes the action that is there. When the small one is missing, they take a bigger one: somebody who wanted to remember to order batteries put a
whole house on hold, because that was the only thing its page offered. So, on every screen of every piece:

- **Every alarm and every thing offers "I know, later".** A person can write a note with a reminder, and put the alarm off until a time, from the alarm's page and
  from the thing's own, with or without a case. This stops nothing and ends by itself.
- **What stops or silences things says what, and how much, before the tap**: "holds the lake and the 41 things in it". When the number can't be known, it says so.
- **The smaller step comes first on the page**, and what stops more names it: "Only want to remember it? Write a note instead."
- **A new action asks this question in its issue**: what is the least that a person in this place may want, and is that here too?

### Terminal console

Pieces that people work by hand ship a keyboard console in [Textual](https://textual.textualize.io), like Sigint's
and Lattice's and Relay's. [Consoles](ops-os/consoles.md) shows mockups of all seven following these rules:

- A **splash banner** at launch: the piece's terminal logo mark beside its name in figlet, in the logo's colors.
  This is the only place brand colors appear. `--no-splash` skips it, and nothing prints off a terminal or with
  `NO_COLOR` set, so container logs and MCP's stdio stay clean.
- **Numbered tabs**: `1` Home, then the piece's main lists, each switched by its digit, or by `[` and `]`. The number is on
  the tab, so it stays out of the footer.
- **Home starts with what needs a look**, worst first, without the banner. Each line there that a tab has the rows of opens that tab
  with a click or tap.
- **Lists** put what is wrong first and leave out a column that is empty in every row.
- **Keys**: `?` shows every key, `q` quits, `r` refreshes, `/` searches or filters, `0` goes to another piece, `B` to the web page. Single letters act on the
  selected row, and the footer shows only the keys that do something to it.
- **One project at a time.** `N` picks a project where a piece has several, and a line at the top of each tab says which one is shown. A
  console opens on the node's own (Conn on the one picked last), and the line also says what is open in another that isn't an exercise. `src/<piece>/projects.py` is
  the same in every piece but Lattice, which picks a namespace with the same key: a console extends its `Picking`, which is
  `Switching` with the picker.
- **A status line** above the footer: where the console is connected, who it acts as, and the result of the last
  action. On Home it says how many things need a look.
- **Screen chrome** in the shared dark tokens above, with the accent on the header and the cursor row.

The console reads through the same service or HTTP API as everything else and writes only the piece's own data.

**In the browser.** The terminal console is the main console people open, at the piece's own address: `<piece> serve`
serves it at `/` with [textual-serve](https://github.com/Textualize/textual-serve), on the same port as the API
([decision 5](explanation/decisions/0005-terminal-consoles-in-the-browser.md)).

- **Shared files.** `src/<piece>/terminal.py` and `static/terminal.html` are the same in every piece, copied from Relay by
  `tools/sync_devkit.py`. `app.py` calls `mount()` with the console's command. Change them in Relay.
- **A process per page.** Each open page runs its own `<piece> --url <itself>`, which gets the piece's token and none of
  its other secrets. A limit keeps a busy day from filling the host.
- **Sign-in.** With a token configured, a browser gives it once and keeps a signed cookie for that console only. A
  deployment can turn the sign-in off on a network it trusts; the HTTP API still asks for the token. Where people sign in to the
  piece with a provider, `mount(people=...)` opens the console with that sign-in instead: it runs as that person, and ends when
  their sign-in does. The page then signs in again and carries on in the same tab, so a tab keeps nothing that matters only in memory.
  With `mount(brought=...)` it does the same for somebody whose token the gateway sends with the request, and asks for nothing more.
- **Open means read-only.** Without a sign-in, or without a token to sign in with, nobody has said who they are, so the
  console only shows things. `http.console_act` lets such a console act as the person the piece is configured for,
  though never approve a command.
- **Addresses.** `/#<tab>` opens a tab, and the page keeps its address on the tab a person is on.
- **What a browser keeps.** A console that has to remember how a person arranged it, and whose piece has nowhere for that, hands one
  line of text to its page (`#keep:`), and starts with it the next time in that browser. Never a secret, and never what a piece
  should know ([decision 16](explanation/decisions/0016-a-browser-keeps-the-layout.md)).
- **Phones.** A console works 48 columns wide: tables drop columns the detail below repeats, the banner stacks, and every
  action has a key in the footer to tap.
- **Terminal and web.** A piece's address opens its terminal console. **Web page** at the right of its top line, or `B`, goes to `/web`, and the web page's header has **Terminal** for the way back,
  where the piece serves one (`Top` in `switcher.py`, and `GET /terminal/session` isn't 404).
- **The switcher.** `0` (and `F9`, which a phone's key bar sends) lists the pieces and goes to one in the same browser tab.
  `src/<piece>/switcher.py` and `links.py` are the same in every piece, copied from Relay like the two files above: a console extends its
  `Switching` instead of Textual's `App`. The links are in `OPS_OS_LINKS`, one variable with the same value for every
  piece on a host ([decision 9](explanation/decisions/0009-one-key-to-another-piece.md)).
- **Exit status.** A console that falls over exits with a status other than 0, so the page can say so.

### Workflows

A person does a task in as few steps as the task allows, in the same place every time: the work waiting on them is
on the first tab or panel, the action is one key or one button on the selected row, and every action says what it
did on the status line. Anything a person does often in a piece's own console they can also do in Conn, through
the owner's API.

## Operations

| Concern | Convention |
|---|---|
| Configuration | One YAML file per node, then `<PIECE>_*` environment variables (`OPS_OS_LINKS` alone is shared by all), then command-line flags, each overriding the last. An empty `<PIECE>_TOKEN` is the same as an unset one. Models refuse unknown keys. `<piece> check` validates a file without starting anything. |
| Container image | One `Dockerfile`: `python:3.13-slim`, a non-root user named after the piece, the piece's own port, `HEALTHCHECK` on `/healthz`, and `CMD ["<piece>", "serve"]`. |
| Ports | Conn 8090, Lattice 8095, Relay 8096, Sigint 8098, Dispatch 8100, Helm 8102, Seer 8104, Dossier 8106, Badge 8112, and 8108 for the health of a site's [gateway](how-to/a-name-for-each-piece.md). |
| Demo | `<piece> demo` runs the piece alone, with an embedded store and sample data, so anyone can try it in one command. |
| Neighbors | Every neighbor is optional. A missing one is logged once and retried with backoff; the rest of the piece keeps working, and `/readyz` names it. |
| Idle connections | A client of another piece keeps an idle connection for 2 seconds (httpx's `keepalive_expiry`), since uvicorn closes its end after 5. A request sent as the other end closes is lost. |

## Security

- **Sign-in.** Every route but `/`, `/healthz`, `/readyz` and webhooks (which carry their own) takes
  `Authorization: Bearer ...`, once a piece is given a token or a sign-in. With neither, a piece serves only loopback
  and says so in its start-up log. Who is asking is settled the same way everywhere
  ([decision 6](explanation/decisions/0006-who-is-asking.md)):
    - **People** sign in through OpenID Connect (Microsoft at work, [Pocket ID](https://pocket-id.org) at home) with
      `sign_in`, which is optional. Conn passes the person's own token on, and the owner checks it itself. Roles come
      from their groups. What checks the token is one file, `src/<piece>/id_token.py`, the same in every piece they sign in to: its source is
      `tools/devkit/shared/` in Relay's repo, and `tools/sync_devkit.py` copies it. Change it there. What someone may do is
      each piece's own, in its `signin.py` (Sigint's `service/callers.py`).
    - **Agents and services** each have their own token under `http.callers`, named `agent:<name>` or `service:<name>`. So does a person whom the
      provider doesn't know, by their plain name: the made-up ones of an exercise. Conn has those too, and passes their token on as it does a sign-in.
    - **A verified caller is only itself**, whatever name the request gives. The shared token says nothing about who is
      asking, so with `sign_in` on it may only read. Relay is the exception until it has `http.callers`: its token is what the pieces send with.

    Helm, Dispatch, Sigint, Conn and Relay do this today, except that with neither set they all still listen everywhere, and only
    Sigint says so when it starts. Sigint keeps its callers and sign-in in the file that `SIGINT_ACCESS` names. Seer, Lattice,
    Sigint's MCP server and the terminal consoles are
    [still to come](https://github.com/areed145/relay/issues/35).
- **Secrets** are never in a config file or the repo. The file names them as `${ENV_VAR}` and the piece reads the
  environment when it loads. A piece whose file names a variable for `http.token` doesn't start when it is unset or empty;
  to run open on purpose, leave `http.token` out of the file. The same goes for `nats.password` and `nats.token`. The
  variable is the whole value: `"p-${ENV_VAR}"` stops the piece from starting, because that text would be the secret.
  Relay also reads a variable inside a longer value, and one with a default, as `${ENV_VAR:-}`. Start-up logs say which secrets are missing, never their values.
- **Scanning.** Dependabot keeps dependencies and actions current, `pip-audit` runs in CI, and GitHub secret
  scanning with push protection is on.
- **SECURITY.md** says how to report a problem privately and which versions get fixes.
- **Equipment.** Only Helm's adapters write to equipment, and Helm never replaces safety instrumented systems or
  management of change: see [the safety line](https://areed145.github.io/helm/explanation/safety/).

## Observability

- **Logs.** Standard `logging`, one logger per module named `<piece>.<module>`, to stderr. Text for a person by
  default (`time level name: message`); `<PIECE>_LOG_FORMAT=json` writes one JSON object per line with `time`,
  `level`, `logger` and `message`, plus `correlation`, `entities` and the ids involved when there are any. Log what
  happened and to what (ids, not payloads), never a secret.
- **Health.** `GET /healthz` is liveness: 200 while the process can answer. `GET /readyz` is readiness: 200 when
  the piece can do its job, 503 with `{"detail": ..., "checks": {...}}` naming what's missing (NATS, the database,
  a required neighbor). Neither needs a token. The image's `HEALTHCHECK` calls `/healthz`, so a lost NATS link
  doesn't restart the container.
- **Metrics.** `GET /metrics` in Prometheus format. Names are `<piece>_<thing>_<unit>`, counters end in `_total`
  and durations in `_seconds`: `relay_messages_published_total`, `dispatch_cases_open`,
  `helm_command_duration_seconds`. Labels are `site` and a small, fixed set per metric; never an id.

## Testing

- `pytest -q` runs without NATS or any neighbor. Neighbors are faked (httpx `MockTransport` for HTTP); tests that
  need a real `nats-server` skip without one.
- **Coverage** of at least 80% of lines, enforced in CI with `--cov-fail-under`.
- **Contract tests.** Every kind a piece publishes is checked against its registered schema, and every kind it
  consumes is parsed from a sample that matches the producer's schema. Every HTTP route a neighbor calls has a test
  that pins its shape.
- **Drills.** The drills in `relay/drill/` run every piece end to end on a site of its own; the **Drills**
  workflow in Relay runs them on every pull request there and nightly against all seven `main` branches.
- **The simulated day.** `relay/sim/lake` runs the lake's own files off the lake, on a fast clock, through a day of faults and a
  day of outages. The **Simulated day** workflow in Relay runs both each Monday against all `main` branches.
- **The simulated month.** `relay/sim/kit` runs a synthetic site through four weeks with an upset in each, answered by a made-up crew and scored
  against a key that no piece sees. The same workflow runs the toy site, the synthetic airport and the synthetic oilfield each Monday. A site's folder is all that is its own.
- **End to end.** The stack repo ([#13](https://github.com/areed145/relay/issues/13)) runs all seven together and
  sends one alert through to a closed case.
- Tests never call a real model, a real historian or real equipment.

## Versioning and releases

- **Semantic versions** in `pyproject.toml`, starting at `0.x` until a piece runs in production. The package
  exposes `__version__` from the installed metadata.
- **CHANGELOG.md** in [Keep a Changelog](https://keepachangelog.com) form, with an `Unreleased` section that each
  pull request adds to.
- **Releases** are of all nine pieces together, named by their day: `2027.01.05`. The **Release** workflow in Relay takes each piece at one
  commit, runs every drill on them, and builds and pushes the images as `ghcr.io/areed145/ops-os-<piece>:<release>`
  ([Make a release](how-to/make-a-release.md), [decision 28](explanation/decisions/0028-a-site-is-one-install.md)). No piece publishes an image of its own,
  and there is no `:latest`. A `vX.Y.Z` tag on a piece's `main` marks its own version and publishes nothing.
- **Compatibility between pieces.** A consumer accepts the current and the previous schema version of every kind
  it reads, so producers and consumers can upgrade one at a time. A piece's HTTP API keeps every route its
  neighbors call until none does. Each piece's docs list the Relay client version and neighbor API versions it was
  tested with ([#14](https://github.com/areed145/relay/issues/14)).

## Work tracking

GitHub issues are the only record of work. Drills, reviews, plans and threads file issues; nothing else keeps a list.
The [roadmap](ops-os/roadmap.md) is generated from the issues, so it can't drift from them.

- **Where an issue goes.** Work that crosses pieces, or that an Ops OS phase waits on, is an issue in Relay's repo,
  with a label for each repo where it lands and the phase as its milestone. Work inside one piece is an issue in that
  piece's repo.
- **Labels.** Every open issue has one type and one priority, the same in all seven repos:

    | Label | Means |
    |---|---|
    | `type: bug` | Ops OS does something wrong: found by a drill, a test or in use |
    | `type: gap` | A site needs something Ops OS can't do yet |
    | `type: feature` | Planned new capability from the roadmap |
    | `type: pattern` | An epic: one general fix for findings across sites, with the findings as its sub-issues |
    | `priority: P0` | Loses work or breaks safety; fix before anything else |
    | `priority: P1` | Drill-found bugs and what the next release needs; before new features |
    | `priority: P2` | Next on the roadmap |
    | `priority: P3` | Later |
    | `source: drill` | Found by a drill in `relay/drill/` |
    | `needs triage` | New, not yet given a type, a priority and a phase |

    `tools/backlog.py labels --apply` writes this set into the seven repos and `milestones --apply` the phases.
- **Reliability first.** Bugs that drills find go ahead of new features: the "Drill fixes" phase comes before the
  numbered phases, and a P0 or P1 bug is worked before a feature of the same priority.
- **Writing an issue.** One problem per issue, in the templates' shape: what happens, where it was seen (the drill
  and its step, or the command), the lesson if there is one, and **Done when**, a check someone can run.
- **Triage.** A new issue gets `needs triage` until it has a type, a priority and (in Relay's repo) a phase, or is
  closed as a duplicate or won't fix with a line saying why. A weekly run triages what is waiting, and
  `tools/backlog.py untriaged` lists it.
- **Epics.** A fix plan becomes one `type: pattern` issue per fix pattern, with each finding it fixes as a GitHub
  sub-issue. The epic closes when its sub-issues do.
- **Pull requests.** One issue per pull request and one repo per pull request, small enough to review on a phone.
  Its description says `Fixes areed145/relay#N` (or `Part of` for a step), so merging closes the issue. Work with no
  issue gets one first.
- **Bugs start with a failing check.** A bug's pull request first adds the test or drill check that fails without
  the fix, then the fix.
- **Drills are regression tests.** A change to how pieces work together (an API a neighbor calls, an event, a
  trigger, a policy) keeps every drill in `relay/drill/` passing. A new drill finding comes back as an issue
  with `source: drill`.
- **Main stays green.** A test that fails on `main` is fixed the same day or has a P0 issue; a test is never skipped
  to get a pull request through.
- **Review.** Every pull request gets a review from someone who didn't write it (the Claude review workflow or a
  person) before it merges, and branch protection requires CI to pass.

## Decisions

A choice that someone would later ask "why?" about gets a short decision record in
`docs/explanation/decisions/NNNN-title.md`: the context, the decision, and what it costs. Records are numbered,
never edited after they're accepted, and replaced by a newer record that says so. Choices that cross pieces are
recorded in Relay's repo. Write one when a design choice is settled (how a hub fails over, who may approve), and
read the records before reopening a question: a settled choice changes only by a new record.

## Checking a repo

`tools/check_conventions.py` in Relay's repo checks the parts of this page a script can see: the files above, the
pyproject settings, the CI steps, the Dockerfile, the command's verbs, the HTTP routes, the docs folders, the
[developer kit](#developer-kit), and that the "Part of Ops OS" section and CLAUDE.md's "Ops OS" and "Working here"
sections match across the seven. It also checks names against the [glossary](ops-os/glossary.md): every kind a
piece publishes is listed, every class in a piece's `models.py` is listed for that piece, no class is named after
another piece's term or a word the glossary rules out, and CLAUDE.md points at the glossary. Given the other pieces' repos
too, it checks that the copies of their kinds in Relay's `examples/kinds` match.

```bash
python tools/check_conventions.py ../lattice ../relay ../sigint ...   # local checkouts
python tools/check_conventions.py --clone                              # fetch all seven from GitHub
```

It prints a table per repo and exits non-zero if anything fails (`--report` only reports). The **Conventions**
workflow in Relay runs it weekly and on demand against all seven and writes the table to the run's summary.

## Where pieces differ today

Gaps in code that the checker can't see, to close as each piece is next worked on. The checker's report lists the
missing files and settings.

| Piece | Gap |
|---|---|
| Lattice | Starlette instead of FastAPI; errors as `{"error": "..."}`; no MCP server; info at `/api` rather than `/api/info`; lists return their own key (`entities`, `records`) rather than `items` |
| Sigint | Routes at the root rather than under `/api/`; health at `/health` as well as `/healthz`; API key in `X-API-Key` as well as bearer; the `mcp` SDK instead of FastMCP; port 8000 rather than 8098 |
| Dispatch, Helm, Seer | Resource routes at the root (`/cases`, `/commands`, `/answers`) rather than under `/api/` |
| Lattice, Sigint | A terminal console opened without a sign-in can still change things |
| Dispatch, Helm, Seer | Lists page by `limit` only and return bare arrays |
| Relay | `/healthz` returns 503 without NATS; that check moves to `/readyz` |
| All but Conn | Tables created with `CREATE TABLE IF NOT EXISTS` rather than migrations |
| All seven | Text logs only; no `/metrics`; no contract tests; with no token configured, each serves anyone rather than only loopback |
| All but Sigint | No `/readyz` |
