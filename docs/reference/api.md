# HTTP API

`relay serve` answers on port 8096. The interactive schema is at `/docs` and `/openapi.json`. When a token is set,
every route except `/healthz`, `/`, `/web`, `/terminal/*` and `/hooks/*` needs `Authorization: Bearer <RELAY_TOKEN>`. With [`sign_in`](../how-to/security.md#people-who-sign-in), a person's own token from the provider works too.
Then `by` can be left out, and has to be them when it is given. What their groups don't let them change is a 403, and a 503 says the provider can't be asked.

| Route | Does |
|---|---|
| `GET /healthz` | 200 when connected to NATS, 503 otherwise. `ok` is `false`, with a `detail`, while it is [running out of room](../how-to/operate.md#when-it-runs-out-of-room) |
| `GET /` | The [terminal console](console.md), or a redirect to `/web` when it is off or not installed |
| `GET /web` | The [web page](console.md#the-web-page) |
| `GET`, `POST /terminal/session`, `/terminal/ws` | How the console's page signs in and runs; not for other callers |
| `GET /api/info` | Deployment, site, role, sites, domains, kinds, connection, message rate, bridges; for a pager, each channel with what it can do, when it last took a page and how it last failed |
| `GET /api/kinds` | Every kind with its schemas |
| `GET /api/kinds/<kind>` | One kind |
| `GET /api/kinds/<kind>/schema?version=` | One version's JSON Schema (default the latest), with `$id` `relay:<kind>/v<n>`, for consumers that don't share the producer's code |
| `PUT /api/kinds/<kind>` `{version, schema, description}` | Register a version |
| `POST /api/validate` `{kind, data, schema?}` | `{ok, errors}` without publishing |
| `POST /api/publish` `{kind, data, service?, entities?, correlation?, causation?, time?, schema?, durable?}` | Publish at this node's site. 422 with `errors` if the payload doesn't fit, and for a `relay.*` kind, which only Relay itself says. |
| `GET /api/projects` | The [projects](../how-to/operate.md#more-than-one-project) whose sites this node hears, its own first: `name` (a namespace in Lattice), `sites`, whether it is an `exercise`, and how many of its sites and sources are `open`: not heard, or nearly out of room. `urgent` counts the quiet sites |
| `GET /api/messages?subject=&since=&limit=&correlation=&project=` | Stored messages, newest last. `project` keeps those about one, before `limit`; a chain is given whole. `correlation` keeps one chain: the messages that carry it and the one whose id started it, [however old](../explanation/topology.md#retention) at the hub. `503`, with or without it, when Relay can't yet give all that this site has published, such as just after NATS started, or NATS is slow: ask again |
| `GET /api/tail?subject=&project=` | Messages as server-sent events, as they are published. Not what is only stored or read back: a replay, or what a site sends the hub after an outage or keeps off the live link with `deny_exports`. On `>`, a message that goes to dead letters shows again |
| `GET /api/streams` | Streams, counts, bytes, size limits (`max_bytes`, null for none) and source lag |
| `GET /api/consumers` | Durable consumers, by how far behind they are |
| `GET /api/deadletters?limit=` | Dead letters, newest first |
| `GET /api/traffic?project=` | Message counts and rejects per source and kind, of the sources at a project's sites. The rate is the whole node's |
| `GET /api/traffic/history?project=` | Messages per second (`per_s`) of each source in each of the last 60 whole minutes, oldest first and ending at `until`, the busiest source first. Only the last `counted` of the `minutes` are known: the ones before are null, because this node hadn't started, or was in its first minute and catching up. Counted when this node read them, and kept in memory only |
| `GET /api/state?site=&project=` | Every entity's [live components](../explanation/state.md), with quality, age and, if the source says it, when the value last `changed`, and any that expired (`stale`) |
| `GET /api/state/<entity>?site=` | One entity, by Lattice id or by its source's own name (`sensor.freezer_temperature`); 404 if none |
| `GET /api/sources?site=&project=` | Each source's liveness: `online` or `offline`, since when, last heartbeat and why |
| `GET /api/sites?project=` | Each site as this hub hears it, with the `namespace` it says it is part of and whether it is an `exercise`: `online`, `quiet` or `unknown`, since when, last heartbeat and why, and `low_space` while it is running out of room. Empty at a leaf. |
| `GET /api/modes` | Each site's [operating mode](../explanation/state.md#operating-modes): `mode` (null when its source no longer has it), `since`, when it was `said`, the `modes` it is chosen from and its `ref`. Only sites with one configured and heard |
| `GET /api/modes/things` | The same of each thing with a [mode of its own](../explanation/state.md#operating-modes), with its Lattice id in `entity` |
| `GET /api/pieces` | Every [watch on a piece of Ops OS](../how-to/operate.md#when-a-piece-stops), a leaf's too: its `id` (`lake:dispatch`), `title`, `status` (`up`, `stopped`, `unknown`) `since` when, the `problem`, whether it is `on`, how long it waits (`after_s`), the people Relay pages itself (`to`, null when Dispatch does), why someone couldn't be told (`untold`), and the `version` and `change` of a person. `pending` while a leaf hasn't heard of the change |
| `PUT /api/pieces/<id>?by=&version=&dry_run=` `{on?, after_s?}` | Turn a watch off or on, or have it wait 30 seconds to 24 hours. 409 if `version` is an old one, 403 for an agent, and at a leaf, whose watches are changed at the hub. Answers the watch, with `warnings`. `dry_run` only checks it |
| `DELETE /api/pieces/<id>?by=&version=` | Back to what the config says |
| `GET /api/joins` | [New sites](../how-to/add-a-site.md) on their way in, newest first, and how the last ones went: `{people, problem, joins}`. `people` may answer. `problem` is why none can get in now. Each has its `id`, `site`, `status` (`invited`, `asked`, `approved`, `joined`, `refused`, `expired`, `failed`), `at`, `until`, who it is `by` and `decided_by`, what it `asked` for, and the `check` that its machine shows too. 404 at a Relay that takes none |
| `POST /api/joins?by=` `{site}` | A code for a new site. The answer has the `line` to run there, which is never given again. Another for the same site takes the place of the first. 403 for anybody not in `people`, unless they signed in and their group has `sites`, 409 if the site is there or has asked |
| `POST /api/joins/<id>/approve?by=` `{check}` | A person's yes to what they saw. 409 if it isn't waiting, or asks for something else by now |
| `POST /api/joins/<id>/refuse?by=` `{reason?}` | A no, or a code called off before it was used. The machine shows the reason |
| `GET /api/joins/approved`, `POST /api/joins/<id>/done` `{problem?}` | For the hub's own machine, with `RELAY_TOKEN` only: what to let in now, and how that went |
| `GET /api/reach?person=` | Whether each person has a [working way to be reached](../how-to/page-people.md#let-people-choose): `reached` is `confirmed`, `untested`, `failing` or `none`, with their channels, who `set_by`, and the `problem`. Repeat `person` for several; without it, everyone who has a way. Never an address. 404 when this Relay delivers no pages, 503 while its store doesn't answer |
| `GET /api/reach/<person>` | Their ways, how each last went, the `version`, and the channels they can choose from. A way has the `name` a person knows it by, and a `webpush` channel the `key` a browser subscribes with |
| `PUT /api/reach/<person>?by=&version=` `{ways: [{channel, address, when?}]}` | Their own ways, in place of the site's. `by` has to be the person. `version` is the one it changes, 0 for the first: 409 if it is an old one. 403 at a site that takes them from the hub |
| `DELETE /api/reach/<person>?by=&version=` | Back to the site's ways |
| `POST /api/reach/<person>/test` `{by, channel, address}` | Send them a test page one of their ways: `{test, sent, problem}`. `sent` is whether the channel took it, null if it hasn't said in 20 seconds. 429 within 10 seconds of the last |
| `POST /api/reach/<person>/arrived` `{by, test}` | They say the test page arrived: `{channel, address, confirmed, state}`. The same one again changes nothing |
| `POST /hooks/<name>` | A [webhook bridge](../explanation/bridges.md#webhooks) |

```bash
curl -X POST localhost:8096/api/publish -H "Authorization: Bearer $RELAY_TOKEN" -H 'Content-Type: application/json' \
  -d '{"kind": "sigint.alert.opened", "service": "sigint",
       "data": {"alert_id": "a-17", "monitor": "boiler-temp", "severity": "warning"}}'
curl "localhost:8096/api/messages?subject=sigint.*.alert.>&limit=20" -H "Authorization: Bearer $RELAY_TOKEN"
```
