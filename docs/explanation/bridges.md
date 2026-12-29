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

## OPC UA

Takes in the readings of a field's control system: a SCADA platform, a gateway, or a controller with an OPC UA server. It never writes
to one ([decision 19](decisions/0019-a-control-system-is-read-over-opc-ua.md)). It needs the `opcua` extra.

```yaml
- name: northfield-scada
  type: opcua
  service: scada                                   # the source these values come from; also who last said them, after a restart
  url: opc.tcp://scada.field.example:4840
  nodes:
    - under: "nsu=urn:field:northfield;s=Wells"    # every variable below this folder
      match: ["*.casing_p", "*.tubing_p"]          # of those tags, only these; default all
    - node: "nsu=urn:field:northfield;s=GLC.header_p"
      deadband: 0.5                                # leave out changes smaller than this
  security: {policy: Basic256Sha256, certificate: /etc/relay/opcua.pem, key: /etc/relay/opcua.key,
             server_certificate: /etc/relay/scada.pem}
  application_uri: "urn:field:relay"               # as the certificate has it
  user: relay-read
  password_env: SCADA_PASSWORD
  entities: {lattice: "http://lattice:8095", namespace: field, scheme: scada_tag}
```

Each value becomes `scada.tag.changed`, a kind in `examples/kinds/scada.yaml`:

| In the message | Is |
|---|---|
| `tag` | The control system's own name for the reading, such as `GL-07.casing_p` |
| `value` | Null when the quality is bad, so nobody takes a dead transmitter's last number for a reading |
| `quality` | `good`, `uncertain` or `bad`, from OPC UA's status. The status itself, such as `BadNoCommunication`, is in `attributes` |
| `component` | The last part of the tag, `casing_p`, unless the config says |
| `changed` | When it became this. The envelope's `time` is later when a value is only said again |
| `attributes.unit_of_measurement` | The unit the server gives, or `unit` in the config |

The envelope's `time` is the device's. If that is later than now, the bridge uses the server's time and keeps the
device's in `attributes.source_time`.

**Set up around it.** Add `scada` to `topology.domains`, and tell [last values](state.md) and the historian where the parts are:

```yaml
state:
  routes: [{match: "scada.*.tag.changed", ref: tag, value: value, attributes: attributes, changed: changed}]
```

```yaml
    - {match: "scada.*.tag.changed", measurement: "{component}", ref: tag, value: value,
       unit: attributes.unit_of_measurement, quality: quality}       # a route of the influxdb bridge
```

`state.routes` replaces the default, so a site with Home Assistant too lists both.

**The control system's own alarms** are tags too, true while the alarm stands. List them in `nodes` like the others, and Sigint makes the
alert ([decision 20](decisions/0020-a-control-systems-alarm-is-a-reading.md)). A system that can only post them can use a [webhook](#webhooks) with
the kind `scada.tag.changed`: a `tag`, and a `value` that is true or false.

**When the link drops.** The source goes offline, and its last values read as `uncertain`. Each time the bridge connects, it reads from
the server's own history what each tag did since the last value that went out, oldest first, back to `catch_up`. The
source is online once every tag is caught up. After a restart, the last values say where to go on.

If the server can't give a tag's history after three tries, the tag goes on live, the source goes online, and the bridge logs it. It
tries that stretch again until it is older than `catch_up`, and sends what it finds at its own times. While the server has none of the tags, the source is offline. A tag that is gone reads as bad, and goes on from where it was when it is back.

**Late data.** A radio that comes back sends what it had stored, and the server puts that in its history without telling anyone. When
a tag is good again, the bridge reads its gap after `settle`, and once more after ten times that.

**A value that stays the same** isn't sent by OPC UA. `reread_every` says it again, as of when the server vouched for it. It must be
shorter than the last values' `stale_after`.

| Option | Default | Means |
|---|---|---|
| `nodes` | needed | Each has `node`, or `under` with `match`; and may have `component`, `unit` and `deadband`, and with `node`, `tag` |
| `catch_up` | `1d` | How far back it reads history |
| `settle` | `1m` | How long after a tag is good again its gap is read |
| `reread_every` | `30m` | How often a value that stays the same is said again. `null` is never |
| `rescan` | `1h` | How often it looks for tags that were added or removed. For tags that should be there and aren't, it looks after a minute, then less and less often |
| `sample`, `queue` | `1s`, `100` | How often the server looks at a tag, and how many values it keeps for the bridge |

**Where to run it.** On the site's own Relay, beside the control system. What it reads then waits there when the site's link to
the hub drops ([decision 17](decisions/0017-a-site-owns-its-cases.md)), and the site's own alarms go on.

**Its sign-in.** Give it one that can only read. The bridge has no code that writes, and it warns when its sign-in could. It also
warns when the connection has no security, or when `server_certificate` isn't set and any server that answers is believed.

History is read over a second connection, so a slow answer holds up nothing live. The server must allow Relay two sessions; with one, history is read over the same
connection, and a slow answer can end it.

**A large value.** One that doesn't fit in a NATS message, such as a file, goes out as bad with no value. `match` can leave it out.

What it can't do:

- A server that keeps no history loses what happened while the link was down. The bridge goes on from the present value.
- A stretch of history that still waits to be read when Relay restarts isn't read any more.
- A device whose clock is more than a minute fast loses what it measured while the link was down.
- A tag that is bad when Relay restarts may miss the values its radio stored before that.
- It reads values only. An alarm that has no tag, only an OPC UA condition or a line in a journal, isn't read yet ([#412](https://github.com/areed145/relay/issues/412)).
- A tag that is a well's [operating mode](state.md#operating-modes) needs `of` with the well's id ([#378](https://github.com/areed145/relay/issues/378)).

## ADS-B receivers and radars

Two bridges read sensors that follow moving things, and both publish one kind, `tracks.scan.taken` (`examples/kinds/tracks.yaml`). A scan is
one look at everything the sensor sees, sent whole as a GeoJSON picture. So the newest one is what is there now, and what has gone is
gone from it.

```yaml
- name: harbor-adsb
  type: adsb
  url: http://receiver.example/data/aircraft.json   # what readsb, dump1090 and tar1090 serve
  every: 5s
  sensor: ADSB
  entities: &elements {lattice: "http://lattice:8095", namespace: airfield, scheme: element, ref: "harbor/{ref}"}
- name: harbor-radar
  type: asterix
  listen: 127.0.0.1:8932        # where the radar sends its ASTERIX, over UDP
  at: [-96.1806, 28.6623]       # its antenna: longitude, latitude
  source: 1/2                   # its SAC/SIC; other radars that send here are left out. Default: any
  sensor: RADAR
  entities: *elements
```

| Option | Default | Means |
|---|---|---|
| `sensor` | the bridge's name | The sensor's name at its site, which `entities` turns into its Lattice id |
| `silent_after` | `30s` | The source is offline when no new scan came for so long |
| `every` (`adsb`) | `5s` | How often it reads the receiver's file |
| `older_than` (`adsb`) | `30s` | An aircraft whose position is older is left out |

Each track is a point with `track`, the sensor's own name for it, and what the sensor knows of the rest: `address`, `label`, `altitude_ft`, `on_ground`, `speed_kt`,
`heading_deg`, `climb_fpm`, `squawk`, and `seen_s`, how old its position was.

**What is a thing.** The sensor is one in Lattice, and the message is about it. An aircraft isn't: it is there for minutes. Two sensors that give the same
`address` see the same aircraft, and joining them is for whoever shows them. A radar's echo from something without a transponder has no address.

**Set up around it.** Add `tracks` to `topology.domains` with a short `max_age`, since only the newest scan matters, and a route to `state.routes`:

```yaml
topology: {domains: {tracks: {max_age: 1h, max_bytes: 100MB}}}
state:
  routes: [{match: "tracks.*.scan.taken", ref: sensor, value: count, attributes: picture, default_component: traffic,
            stale_after: 1m, expire_after: 10m}]
```

`GET /api/state` then has each sensor's `traffic`: how many tracks as its value, and the picture as its attributes. A site's own stream keeps scans as long as
the rest: two sensors that see ten aircraft every five seconds are about 100 MB a day.

**When it goes quiet.** An empty sky is sent, as a scan with no tracks. A sensor that says nothing sends none, and its last picture turns `uncertain`. A
receiver that hangs leaves its last file standing, so a file whose time doesn't move counts as silence.

What they can't do:

- Of ASTERIX, only categories 048 and 034, from one radar for each bridge. A tracker's own output (062) and ADS-B ground stations (021) aren't read.
- UDP doesn't say who sent it, so listen on an address that only the radar's network reaches.
- They are for a picture of the traffic, never for keeping aircraft apart.

## Weather warnings

`nws` reads the warnings of the US National Weather Service, which are public and free and need no key. It publishes them as `outlook.report.issued`
(`examples/kinds/outlook.yaml`): everything the source expects now, sent whole, each with a name, when it begins and when it ends. A later report
without a warning is how that warning is called off.

```yaml
- name: harbor-weather
  type: nws
  url: https://api.weather.gov/alerts/active?zone=TXC321    # by county or forecast zone
  source: WX
  entities: {lattice: "http://lattice:8095", namespace: airfield, scheme: element, ref: "harbor/{ref}"}
```

| Option | Default | Means |
|---|---|---|
| `url` | required | Where the warnings are, as GeoJSON |
| `every` | `5m` | How often it asks |
| `again` | `1h` | How often it sends the same report again, so that the last one stays current |
| `silent_after` | `30m` | The source is offline when it hasn't answered for so long |
| `source` | the bridge's name | What issues the report at its site, which `entities` turns into its Lattice id |
| `status` | `actual` | Which warnings it takes: `actual`, `exercise` or `test`. The others are left out, so an exercise is never taken for real weather |

**The address says where the site is.** Whoever runs that server sees it. So ask by county or zone, never by a point, and don't set this up for a home
unless whoever lives there agreed to it.

**At a house.** It is in `deploy/relay.hub.yaml` and `deploy/relay.leaf.yaml`, and off until the house's env file says so, which is also where the county stays:
`LAKE_WEATHER=true` and `LAKE_WEATHER_COUNTY=TXC057` in `hub.env`, or `HEWIE_WEATHER` and `HEWIE_WEATHER_COUNTY` in `leaf.env`. A county is the state's two
letters, `C`, and the three digits of its FIPS code. Each house asks for itself, so give the hub this version first: it carries `outlook` for both.

**Set up around it.** Add `outlook` to `topology.domains`, load the kind, and add a route to `state.routes`:

```yaml
topology: {domains: {outlook: {max_age: 7d, max_bytes: 10MB}}}
state:
  routes: [{match: "outlook.*.report.issued", ref: source, value: count, attributes: outlook, default_component: outlook,
            stale_after: 90m, expire_after: 1d}]
```

`GET /api/state` then has the newest report of each source: how many warnings as its value, and the `periods` as its attributes. Conn draws them
beside the next change of shift. "Nothing expected" is sent too, as a report with none. A source that says nothing sends none, and its last report turns `uncertain`.

Relay carries what a source expects, and never makes a forecast. What a site's own readings are heading for is Sigint's. Another weather office, or a planner that
knows what is coming, is another bridge that sends the same kind.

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

Relay doesn't start when the variable in `token_env` isn't set. A webhook with neither `token_env` nor `token` takes a body from
anyone who can reach the node.

Another system can send ready-made envelopes, as Relay CloudEvents, if the webhook names their kinds. They keep the kind and the
service they say, so name only kinds that whoever holds the token may publish:

```yaml
  cloudevents: [scada.tag.changed, "plc.*"]   # default: none
```

Any other ready-made envelope is refused with 422.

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
envelope's `time`. True and false are written as 1 and 0. Any other value that isn't a number is skipped, unless the route's `values` names the number that word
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
    note: "https://conn.field.example/m/#/notes"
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
| `exercise` | It is about a [project that isn't real](../how-to/onboard-a-site.md#a-site-that-isnt-real). It goes only to the people in `to`, by their own ways: someone with none gets nothing, and it is neither sent to `everyone` nor a dead letter |
| `at`, `final` | When it was decided, and whether it ends its tag. A page retried, or delivered more than `late_after_s` (30) after `at`, is dropped for a person whom a later message rings about the same tag, or when a later one ends it |

One way that fails holds up no other: every one is tried, and a retry goes only to those that failed.

A route without `page: true` makes a page out of any message, for `everyone`, with its own `when`,
`title`, `message` and `link` templates. They name the payload's top-level fields and `site`, `kind`, `event`,
`correlation` and `entity`. A message whose payload says `exercise: true` makes no page here. Sending a notification is delivery; calling any other Home Assistant service is control,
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

Planned for work: MQTT Sparkplug B ([#377](https://github.com/areed145/relay/issues/377)), Kafka, and Azure Event Hubs into ADX and Fabric. Planned from the
existing pieces: Sigint's webhook, Kafka and MQTT outputs, and Lattice's event stream.
