# Last values and liveness

Consumers often need "what is it now" without replaying a stream: Helm's interlocks and confirmations, Conn's
screens, Sigint's mode-aware alarms. Relay keeps the last value of each entity, and whether each source is alive,
in NATS KV buckets at every node, and a hub also keeps whether each site is alive. Keeping the last value is buffering, so it is Relay's; deciding what a value
means is not.

## Components

An entity's live state is a set of **components**, one per kind of fact: `temperature`, `door`, `power`, `lock`.
Each component keeps:

| Field | Meaning |
|---|---|
| `value` | The last value the source sent |
| `source` | The service that sent it (`home-assistant`), so two sources can each contribute their own components to one Lattice id |
| `time` | The source's time for it, not when Relay heard it |
| `changed` | When the value became what it is, if the source says so. `time` also moves when an old value is only said again: read again by the bridge, or sent with a new attribute |
| `quality` | `good`, `uncertain` or `bad` (below) |
| `expires` | When it drops out of the entity unless it is refreshed |

The entity is its Lattice id when the message names one, otherwise the source's own name for it (a Home Assistant
`entity_id`). A component that isn't refreshed before it expires drops out and is listed under `stale`, so nothing
lingers looking current (the lesson from Anduril's entity model). A message older than what is stored never
overwrites it, so a link that comes back with a backlog can't roll the view back.

Which messages set components, and where each part sits in the payload, is configuration (`state.routes`). The
default reads the Home Assistant bridge's `ha.*.state.changed`, whose payload carries `component` (the entity's
`device_class`, else its domain) and `quality`. A route whose `match` changes is read from the start of the stream, so
it has its last values at once.

## Quality

Every value is `good`, `uncertain` or `bad`, as OPC UA and SCADA platforms mark them:

- A source says `bad` itself. The Home Assistant bridge marks `unavailable` and `unknown` states `bad`.
- Relay downgrades `good` to `uncertain` once a value is older than its expected interval (`stale_after`), or when
  its source is offline, or its whole site is quiet. The reading says why.
- A decision made on stale data is the classic silent failure, so readers see the quality next to every value.

## Liveness

Each bridge reports its source `online` or `offline`, the way Sparkplug's birth and death certificates do. The Home
Assistant bridge is online once Home Assistant accepts its token and offline when the connection drops. The OPC UA bridge is online once
it has caught up with the server's history, or has tried that three times, and offline when the session is lost or the server says it isn't running. Other
bridges are online while they run. Every online source sends a heartbeat each `state.heartbeat` (30 seconds by
default), and a source whose heartbeats stop reads as offline after two intervals, which is the last will: a crashed
process or a pulled cable says so within a minute.

A change is also said live on `relay.<site>.source.online` and `relay.<site>.source.offline`. They are not
stored; the lasting record is the `RELAY_SOURCES` bucket.

## Sites

A site that loses its link stops sending, and silence reads as all clear unless someone notices. So every node says it
is there: `relay serve` publishes `relay.<site>.site.heartbeat` each `liveness.interval` (20 seconds by default), and
the hub listens. When `liveness.grace` heartbeats in a row are missed (2 by default, so within 45 seconds), the hub
publishes `relay.<hub>.site.quiet` with the site and when it was last heard, and `relay.<hub>.site.back` when it hears
the site again. `back` carries the `quiet` message's id as its correlation and causation.

These two are stored at the hub, in `RELAY_RELAY`, so a consumer that was down still hears of them; heartbeats are not.
The subject's site is the hub's, because the hub is who says so; the quiet site is `data.site`. Others decide what it
means: a Dispatch trigger turns it into a case and a page, Sigint marks the site's open alerts stale, Conn marks its
open cases as having no news since, and Helm refuses commands to it.

| Status | Means |
|---|---|
| `online` | The hub is hearing its heartbeats |
| `quiet` | It was heard, and its heartbeats stopped. A dead link and a dead house look the same from here |
| `unknown` | It is configured and has never been heard, such as a site not installed yet. Nothing is published |

The heartbeat also carries how much room the site has for messages. When a site says it is running out, the hub publishes
`relay.<hub>.space.low`, once, with the site in `data.site` and the reason in `data.summary`, and `relay.<hub>.space.ok` when it
has room again, with the `low` message's id as its correlation. Both are stored with the two above. A heartbeat isn't stored,
so a site whose disk is already full can still say so ([Run and watch it](../how-to/operate.md#when-it-runs-out-of-room)).

The hub judges only while it can hear: after it restarts, or when its own connection to NATS returns, every site gets
its full patience again. The status is kept in `RELAY_SITES`, and reads as `quiet` once nobody refreshes it, so a hub
whose Relay has stopped doesn't vouch for its sites. A leaf keeps no status of other sites.
[Decision 1](decisions/0001-site-liveness.md) says why it works this way.

## Operating modes

A site's mode (home, away; normal, shutdown) lives in its control layer and arrives as one more reading. The hub's config
says which one it is:

```yaml
modes:
  lake: {ref: input_select.house_mode}
```

The hub then publishes `relay.<hub>.mode.changed`, stored in `RELAY_RELAY`, whenever it changes: `site`, `mode`, `was`, `since`, when it was `said`,
the names it is chosen from (`modes`) and the reading (`ref`), with the message that carried the reading as its causation.

- `unavailable` changes nothing, since that is what a Home Assistant that restarts says. A reading that is gone makes the mode null.
- Put the reading in the bridge's `reread`, with `reread_every`. A change that happened while Relay was away is then heard, and
  so is the present mode when you add `modes` to a hub that is already running.
- A mode that stays is said again each day, so a consumer that is new hears it too, and one that hasn't heard it for longer knows
  that nobody vouches for it any more.

One thing can have a mode of its own, such as a well in workover while the rest of the field runs, or a nursery at nap time:

```yaml
modes:
  northfield:                                  # a site needn't have a mode itself
    things:
      - {ref: "*.mode", names: [producing, workover, shut-in]}        # each such reading, of the thing it names
      - {ref: input_select.nursery_mode, of: lt-4k2m9x}               # one reading, of the thing you say
```

Without `of`, it is the mode of the first Lattice id in the reading's `entities`, so a well added later is covered. If the bridge
names the tag rather than the well, say `of`. These go out as `relay.<hub>.entity_mode.changed`, with the thing's id in `entity`, and
never as the site's. `*` takes dots too, so `*.mode` also finds `GL-12.pump.mode`: a thing with two such
readings has the mode the newest says, and the hub logs it. When a reading names another thing than before, the first one's mode isn't known any more. When the config stops
naming a thing's reading, the hub says that its mode isn't
known, and a day later, unless another reading has said it, that it has none (`gone: true`).

Relay knows none of the names, and what follows from a mode is for others: Sigint holds back the alarms that don't apply in it.
[Decision 13](decisions/0013-the-mode-is-a-reading.md) says why it works this way.

## Time

`time` is the source's time and `sent` is Relay's. Every host keeps time with NTP, so ages and expiries are honest.

## Reading it

| Door | Call |
|---|---|
| Command line | `relay state [ENTITY]`, `relay sources`, `relay sites`, `relay modes` |
| HTTP | `GET /api/state`, `GET /api/state/<entity>`, `GET /api/sources`, `GET /api/sites`, `GET /api/modes`, `GET /api/modes/things` |
| Python | `await relay.state("sensor.freezer_temperature")`, `await relay.sources()`, `await relay.sites()` |
| MCP | `get_state`, `sources`, `sites`, `modes` |
| Console | Home: the sites and sources |

```console
$ relay state sensor.lake_freezer_temperature
 site  entity                                   component    value  quality  age  source
 lake  ent_01JFREEZER (sensor.lake_freezer_te…  temperature  -17.8  good     41s  home-assistant
```
