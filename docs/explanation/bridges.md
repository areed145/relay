# Bridges

Each bridge is a plug-in that translates one protocol into envelopes, and where that protocol allows, back. A bridge
only translates: it never decides what a message means. Anything that writes back to equipment belongs to Helm.

Bridges are configured under `bridges:` and run by `relay serve` (or one at a time with `relay bridge <name>`).

## Home Assistant

Connects to Home Assistant's WebSocket API with a long-lived access token and subscribes to its event bus.

```yaml
- name: lake-ha
  type: homeassistant
  url: ws://homeassistant.local:8123/api/websocket
  token_env: LAKE_HA_TOKEN
  events: [state_changed, automation_triggered]   # default state_changed; "*" for every event
  exclude_domains: [sun, weather]
  entities: {lattice: "http://lattice:8095", namespace: home, scheme: ha_entity, token_env: LATTICE_TOKEN}
  reread: [door, lock, sensor.ups_status_data]   # components or entity ids to read again on each connection
  reread_every: 1h                               # and this often while connected; default never
  reread_connect: [temperature]                  # read again on each connection, and never while connected
```

`state_changed` becomes `ha.state.changed` (`entity_id`, `old_state`, `new_state`, plus `component`, the entity's
`device_class` or domain, and `quality`, `bad` when the state is `unavailable` or `unknown`); any other event becomes
`ha.event.fired` with its `event_type`. The envelope's `time` is Home Assistant's `time_fired`, and its correlation
is Home Assistant's context id, so the events one automation causes share it. Publishes are durable: when the house's
link drops they wait in the site stream. The bridge reports its source online and offline; see
[Last values and liveness](state.md).

Home Assistant sends changes only, so one that happens while the connection is down is never sent. For most sensors the
next reading puts that right. A door that closed meanwhile would look open until it is next used. `reread` names what
matters like that: each time the bridge connects, it publishes those states as they are now, with no `old_state` and
the time they last changed.

Such a sensor also says nothing for weeks when all is well, and nothing when it has died. `reread_every` publishes the same
states again at that pace, as of the time they were read. A sensor that works then always has a recent reading, and one that
is `unavailable` has none in the historian, so Sigint's `silent_after` can tell them apart: at the lake, a door or the UPS
that has been unavailable for a day is a quiet page. Without `reread_every`, `silent_after` on a door would call it dead
whenever nobody used it for that long. The time is the newest on any state in Home Assistant's answer, so it is Home
Assistant's own clock and never later than a change that follows. A sensor that Home Assistant doesn't notice is gone keeps its last state there, and here. In [last values](state.md) the
age is then since it was last read; when it changed is `new_state.last_changed` in the message.

A thermometer is one of those: with a dead battery it can go on showing its last value, and `reread_every` would make it look
alive. `reread_connect` names what is read again on each connection only, as of when it last changed. A kitchen that warmed up
while the server had no power is then known to be warm at once, and one whose sensor died still goes silent.

When NATS dies, a message on its way to it is lost, though the connection to Home Assistant is fine. After any message it
couldn't publish, the bridge reads the same states again until they go out, so a door that opened just then is known soon after
NATS is back, as of when it opened. Its alarm is then on time, but a quiet note that it opened is not sent: that is told of a
change, and what is read again has no `old_state`.

## MQTT

NATS speaks MQTT itself, so devices (zigbee2mqtt, ESPHome, Shelly) publish straight to the hub or a leaf node, and
`zigbee2mqtt/front_door` arrives as the NATS subject `zigbee2mqtt.front_door`. The MQTT bridge wraps those raw
messages in envelopes, and can copy chosen envelopes back out:

```yaml
- name: zigbee
  type: mqtt
  routes:
    - match: zigbee2mqtt.*
      kind: z2m.device.reported
      service: zigbee2mqtt
      ref: "{1}"                       # the topic token to resolve into Lattice ids
  outbound:
    - match: sigint.*.alert.>
      topic: home/alerts/{site}/{event}
```

Outbound copies are CloudEvents JSON, for displays and notifiers.

## Webhooks

Each webhook is served at `POST /hooks/<name>` and turns a body into one envelope:

```yaml
- name: grafana
  type: webhook
  kind: grafana.alert.fired
  token_env: GRAFANA_HOOK_TOKEN     # Authorization: Bearer <token>, or ?token=
  data: alerts.0                    # dotted path to the payload (default: the whole body)
  ref: commonLabels.entity          # dotted path to a name to resolve into Lattice ids
```

A body that is already a Relay CloudEvent is taken as it is.

## Historian

The historian owns what was measured and when; the `influxdb` bridge delivers readings to it. It reads its routes
through a durable consumer, so a historian that was down catches up, and writes InfluxDB line protocol:

```yaml
- name: historian
  type: influxdb
  url: http://influxdb:8086
  org: home
  bucket: readings
  token_env: INFLUX_TOKEN
  routes:
    - match: ha.*.state.changed
      measurement: "{component}"          # a template over the payload's fields
      ref: entity_id                      # dotted paths into the payload
      value: new_state.state
      unit: new_state.attributes.unit_of_measurement
      quality: quality
      values: {"on": 1, "off": 0, locked: 1, unlocked: 0}   # words written as numbers
      words: {OB: 0, OL: 1}               # and words within a state: "ALARM OB DISCHRG RB" is 0
```

Each point is tagged with `site`, `ref`, `entity` (the first Lattice id), `unit` and `quality`, and stamped with the
envelope's `time`. A value that isn't a number is skipped, unless the route's `values` names the number that word
stands for. Quote `"on"` and `"off"`: YAML reads them as true and false otherwise, and the bridge refuses to start.
`words` is for a state made of several words in any order, such as a UPS's: the first word listed that the state has
gives the number.
Leave out words that say nothing, such as `unavailable`, and they stay skipped. Sigint reads the same bucket for its monitors.

A route whose `match` changes is read again from the start of the stream. Points already written are written over with
the same values.

## Pager

The `notify` bridge gets pages to people, with a link into Conn. Dispatch decides who is told, when and in what
words ([decision 4](decisions/0004-dispatch-pages.md)) and publishes `work.<site>.page.*`; the bridge knows how to reach
each person, on one or more channels ([decision 10](decisions/0010-a-person-has-several-channels.md)):

```yaml
- name: pager
  type: notify
  channels:                                       # ntfy, teams, email, homeassistant or webhook
    ntfy: {type: ntfy, url: "https://ntfy.field.example", token_env: NTFY_TOKEN}
    email: {type: email, host: smtp.field.example, from: "Ops OS <ops@field.example>"}
  people:
    jo: [{ntfy: northfield-jo}, {email: jo@field.example, when: failed}]
  links:                                          # where a tap goes, by what the page is about
    case: "https://conn.field.example/m/#/case/{case_id}"
    triage: "https://conn.field.example/m/#/"
    command: "https://conn.field.example/m/#/command/{command_id}"
    handover: "https://conn.field.example/m/#/handover/{handover_id}"
  routes:
    - {match: "work.*.page.*", page: true}
```

[Page people](../how-to/page-people.md) has each channel's setup, and what it can do. With one channel for everybody,
`target` is shorter, with `phones` for `people` and `services` for `everyone`:

```yaml
  target:
    type: homeassistant
    url: "http://homeassistant.local:8123"
    token_env: LAKE_HA_TOKEN
    phones: {adam: [mobile_app_adams_phone]}      # person -> notify.<service>, one or more
```

| In the message | Does |
|---|---|
| `to` | The people it goes to. Someone who isn't in `people` gets it on `everyone`'s channels, if set; otherwise it is a dead letter |
| `title`, `message` | Shown as they are |
| `tag` | A page with the same tag replaces the one on the phone, where the channel can |
| `about` | Picks the link |
| `priority` | How loudly it rings, where the channel can |
| `reason` | `unanswered` and `overdue` also go the ways marked `when: unanswered` |
| `quiet`, `withdraw` | No sound, or take the page away, where the channel can |
| `at`, `final` | When it was decided, and whether it ends its tag. A page retried, or delivered more than `late_after_s` (30) after `at`, is dropped for a person whom a later message rings about the same tag, or when a later one ends it |

One way that fails holds up no other: every one is tried, and a retry goes only to those that failed.

A route without `page: true` makes a page out of any message, for `everyone`, with its own `when`,
`title`, `message` and `link` templates. They name the payload's top-level fields and `site`, `kind`, `event`,
`correlation` and `entity`. Sending a notification is delivery; calling any other Home Assistant service is control,
and belongs to Helm.

Routes can be changed, split, merged or put in another order. After the restart, a page that was waiting still goes out
if a route still wants it, and subjects no route read before start from the change.

When upgrading from a Relay that named a route's consumer by its position (before #178), restart on the new version with
the routes and the `topology` as they are, and change them after that. Merging or removing routes, or a change of
topology, in the same restart can lose a page that was waiting. After going back to the older version and upgrading
again, pages sent in between can ring twice.

## Entity ids

Bridges know a protocol's own names (an `entity_id`, a topic). The `entities:` option turns them into Lattice ids:
either a fixed `map`, or a lookup against Lattice (`GET /api/ns/<namespace>/lookup?ref=<scheme>=<name>`), cached for
ten minutes. When one namespace holds both houses, `ref: "lake/{ref}"` spells the name the way the namespace does. If Lattice is down,
messages go out with the last ids known, or without ids, rather than not at all. When Lattice doesn't answer at all,
a bridge tries it again every `retry` seconds (30 by default), so messages don't each wait for an answer that isn't coming.

## Writing a bridge

A bridge type is a plug-in under the `relay.bridges` entry-point group; see [Write a bridge](../how-to/write-a-bridge.md).
A bridge translates; it never writes to equipment.

Planned for work: MQTT Sparkplug B, OPC UA, Kafka, and Azure Event Hubs into ADX and Fabric. Planned from the
existing pieces: Sigint's webhook, Kafka and MQTT outputs, and Lattice's event stream.
