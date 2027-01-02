# Operate Relay

- [The home deployment](home-deployment.md): the hub on the lake NUC and a leaf node at the other house
- [Security](security.md): accounts, per-site permissions and tokens

## What to watch

| Signal | Where | Means |
|---|---|---|
| Source lag on `RELAY_<DOMAIN>` | Console, Delivery (`4`); `relay streams --status` | A site's link is down or slow. It's catching up when the number falls. |
| Consumer lag | Console, Delivery | A consumer is down or slower than its traffic |
| Dead letters | Console, Delivery | A consumer failed on a message, or the guard rejected one |
| Room for messages | `/healthz` (`ok: false`, with why), console home, `GET /api/sites` (`low_space`), the stored event `relay.<hub>.space.low` | A site's disk or store is nearly full. See [When it runs out of room](#when-it-runs-out-of-room). |
| Size of the streams | Console, Delivery; `GET /api/streams` (`bytes`, `max_bytes`) | A stream at its `max_bytes` is dropping its oldest messages |
| Rejected counts | Console, Kinds | A producer is sending payloads that don't fit its schema |
| A piece that stopped | A page to whoever is on call; `relay pieces` | See [When a piece stops](#when-a-piece-stops) |
| `/healthz` | Docker healthcheck, uptime monitors | 503: Relay can't reach its NATS server. 200 with `"ok": false`: it works, and is running out of room |

NATS has its own monitoring on port 8222 (`/varz`, `/jsz`, `/leafz`), kept local in the shipped configs.

## When it runs out of room

When NATS's disk is full, or its streams reach `max_file_store`, NATS refuses **every** new message, an alert as much as a
reading. What is stored stays, and new messages are taken again as soon as there is room. Two things keep a hub from
getting there.

**Readings give way first.** In the lake's deploy file the readings (`ha`, `z2m`), the site's buffer and the dead letters
have a `max_bytes`. At that size a stream drops its own oldest messages. `sigint`, `work`, `control`, `agents` and `lattice`
have none, so what happened is never dropped to make room.

| At the lake | Limit | Set with |
|---|---|---|
| `RELAY_HA` | 3 GB | `LAKE_HA_MAX_BYTES` |
| `SITE_LAKE` | 3 GB | `LAKE_SITE_BUFFER_MAX_BYTES` |
| `RELAY_Z2M` | 500 MB | `deploy/relay.hub.yaml` |
| `DLQ_LAKE`, `RELAY_DLQ` | 250 MB each | `deploy/relay.hub.yaml` |
| Everything | 10 GB | `max_file_store` in `deploy/nats/hub.conf`, and `space.max_store` beside it |

In December 2026 the lake stored about 260 MB of readings a day in each of the first two, so 3 GB is 11 days of them, and a
compressed disk held it in a fifth of that. Before you lower a limit, look at `bytes` in `GET /api/streams`: **a stream over
its new limit drops the excess at once.** The limits together must fit in `max_file_store` with room for the history, because
NATS sets each one aside; Relay won't start if they add up to more than `space.max_store`.

A site's buffer holds alerts beside readings and drops whatever is oldest, so it must hold far more than arrives before the
hub has copied it. At the hub that is under a second. At a leaf it is as long as the link can be down, so the other house's
deploy file sets no limit.

**Relay says so while there is still room**, when the disk has less than `space.min_free` left (1 GB, and `LAKE_MIN_FREE` or
2 GB at the lake) or the streams have used 80% of `space.max_store`. `/healthz` then answers `"ok": false`, which Conn shows, and
the hub publishes `relay.<hub>.space.low`, for itself and for each leaf, which a Dispatch trigger turns into a case.
`relay.<hub>.space.ok` follows once it is a tenth better.

| What it says | Do |
|---|---|
| `has 1.4 GB of disk left` | Something else is often to blame: `docker system df`, then `docker builder prune` for old build layers. Or give the disk more room. |
| `has used 8.1 GB of the 10.0 GB its messages may take` | Lower `LAKE_HA_MAX_BYTES`, or raise `max_file_store` and `space.max_store` together if the disk allows |

A changed `max_bytes` takes a restart of Relay; `max_file_store` takes one of NATS.

## More than one project

A hub that hears sites of several [projects](../ops-os/projects.md) shows one at a time. `N` in the console picks another, or all of them. It
opens on the hub's own project, and a site or source of another real one that isn't heard still shows, on the line at the top.

Each site's Relay says which project the site is part of, in its own config, and the hub hears it within one heartbeat:

```yaml
namespace: field      # its namespace in Lattice; left out, the one its bridges look things up in
exercise: true        # it isn't real
```

- A site that doesn't say, such as one with an older Relay, is part of the hub's own project.
- A message is part of the project of the site it is about. The pieces at the hub name that in the payload, as `site` or `namespace`; what a
  leaf sends is always its own project's. What nobody can place is part of the hub's.
- What the hub's pieces say about another project is looked for in the newest 2,000 messages of each domain.
- Who publishes most, on Home, goes by the site a source is at. The hub's pieces are there under the hub's own project, whichever one their messages are about.
- Streams, consumers, dead letters and kinds are the node's own workings, the same for every project.

## When a piece stops

Silence reads as all clear, so Relay looks at every piece named under `pieces.watch` in its
[config](../reference/configuration.md) every 15 seconds. One that gives no good answer for 2 minutes has stopped. Only three good answers in a row count, so one that keeps crashing has stopped too, and
is said once.

| What stopped | Who notices | Who pages |
|---|---|---|
| Lattice, Sigint, Conn, Helm or Seer | The hub's Relay | Dispatch, through a case, as for any alarm: its trigger hears `relay.<hub>.piece.stopped`, and `.back` closes the case |
| Dispatch, or its connection to Relay | The hub's Relay | The hub's Relay itself |
| NATS, or its message store alone (one that is only full is [low on space](#when-it-runs-out-of-room)) | The hub's Relay | The hub's Relay itself |
| Relay at the hub, its server, its power or its internet | A leaf at another site, when it hears no heartbeats | The leaf's Relay itself |

A page that Relay sends itself has no case, so nobody can accept it, and it comes once. A second one, without a sound, says that the
piece is back. It takes each person's own ways to be reached. If none of them takes it, Relay tries again at each look, and Conn shows why.

`relay pieces` and `GET /api/pieces` list the watches. In Conn they are under **Alarms** on the phone, a leaf's too, where a person
can turn one off or have it wait longer. A leaf refuses a change made at the leaf itself. The change is kept in Relay's store. It reaches a leaf with the hub's next heartbeat, and stays
there while the hub is gone.

**Let the other house watch the hub.** It is off in `deploy/relay.leaf.yaml` until that house can reach a phone by itself. In
`leaf.env`, set `HEWIE_WATCHES_LAKE=true` and `HEWIE_PHONE` to the phone's notify service in *that house's* Home Assistant, then restart
Relay there. A person's own ways are kept at the hub, so the leaf uses the ones in its config.

What nobody notices:

- a hub that stops and has no leaf, and both houses without internet at once
- a piece that answers but falls behind ([#293](https://github.com/areed145/relay/issues/293))
- one that answers 200 with `"ok": false`: Conn shows that, and only the status and `"relay": false` count here

## Backups

[Rebuild from a backup](rebuild-from-a-backup.md) backs up every piece of Ops OS on a machine with one command, Relay and NATS included. What follows is for Relay alone.

The streams live in each NATS server's JetStream store (`/data/jetstream`). The registry lives in the Relay store
and in the kind files, which are in git. How people [chose to be reached](page-people.md#let-people-choose) is only in the
Relay store, so back it up. A stream drops messages older than its `max_age`,
and its oldest past its `max_bytes`.
Readings belong in the time series store. The history of alerts, cases, commands and answers is in the hub's streams
[for five years](../explanation/topology.md#retention), so include the hub's `nats-data` volume in the host's backups. Stop NATS while it is copied, or take a copy of the running
server with `nats account backup`.
