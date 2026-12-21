# Last values and liveness

Consumers often need "what is it now" without replaying a stream: Helm's interlocks and confirmations, Conn's
screens, Sigint's mode-aware alarms. Relay keeps the last value of each entity, and whether each source is alive,
in two NATS KV buckets at every node. Keeping the last value is buffering, so it is Relay's; deciding what a value
means is not.

## Components

An entity's live state is a set of **components**, one per kind of fact: `temperature`, `door`, `power`, `lock`.
Each component keeps:

| Field | Meaning |
|---|---|
| `value` | The last value the source sent |
| `source` | The service that sent it (`home-assistant`), so two sources can each contribute their own components to one Lattice id |
| `time` | The source's time for it, not when Relay heard it |
| `quality` | `good`, `uncertain` or `bad` (below) |
| `expires` | When it drops out of the entity unless it is refreshed |

The entity is its Lattice id when the message names one, otherwise the source's own name for it (a Home Assistant
`entity_id`). A component that isn't refreshed before it expires drops out and is listed under `stale`, so nothing
lingers looking current (the lesson from Anduril's entity model). A message older than what is stored never
overwrites it, so a link that comes back with a backlog can't roll the view back.

Which messages set components, and where each part sits in the payload, is configuration (`state.routes`). The
default reads the Home Assistant bridge's `ha.*.state.changed`, whose payload carries `component` (the entity's
`device_class`, else its domain) and `quality`.

## Quality

Every value is `good`, `uncertain` or `bad`, as OPC UA and SCADA platforms mark them:

- A source says `bad` itself. The Home Assistant bridge marks `unavailable` and `unknown` states `bad`.
- Relay downgrades `good` to `uncertain` once a value is older than its expected interval (`stale_after`), or when
  its source is offline. The reading says why.
- A decision made on stale data is the classic silent failure, so readers see the quality next to every value.

## Liveness

Each bridge reports its source `online` or `offline`, the way Sparkplug's birth and death certificates do. The Home
Assistant bridge is online once Home Assistant accepts its token and offline when the connection drops; other
bridges are online while they run. Every online source sends a heartbeat each `state.heartbeat` (30 seconds by
default), and a source whose heartbeats stop reads as offline after two intervals, which is the last will: a crashed
process or a pulled cable says so within a minute.

A change is also said live on `relay.<site>.source.online` and `relay.<site>.source.offline`, the only kinds in the
reserved `relay` domain. They are not stored; the lasting record is the `RELAY_SOURCES` bucket.

## Time

`time` is the source's time and `sent` is Relay's. Every host keeps time with NTP, so ages and expiries are honest.

## Reading it

| Door | Call |
|---|---|
| Command line | `relay state [ENTITY]`, `relay sources` |
| HTTP | `GET /api/state`, `GET /api/state/<entity>`, `GET /api/sources` |
| Python | `await relay.state("sensor.freezer_temperature")`, `await relay.sources()` |
| MCP | `get_state`, `sources` |

```console
$ relay state sensor.lake_freezer_temperature
 site  entity                                   component    value  quality  age  source
 lake  ent_01JFREEZER (sensor.lake_freezer_te…  temperature  -17.8  good     41s  home-assistant
```
