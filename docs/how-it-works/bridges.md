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
```

`state_changed` becomes `ha.state.changed` (`entity_id`, `old_state`, `new_state`); any other event becomes
`ha.event.fired` with its `event_type`. The envelope's `time` is Home Assistant's `time_fired`, and its correlation
is Home Assistant's context id, so the events one automation causes share it. Publishes are durable: when the house's
link drops they wait in the site stream.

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

## Entity ids

Bridges know a protocol's own names (an `entity_id`, a topic). The `entities:` option turns them into Lattice ids:
either a fixed `map`, or a lookup against Lattice (`GET /api/ns/<namespace>/lookup?ref=<scheme>=<name>`), cached for
ten minutes. If Lattice is down, messages go out without ids rather than not at all.

## Writing a bridge

A bridge is a class with a `type` and an async `run()`; the base class gives it the connected client, its options
and an entity resolver.

```python
from relay.bridges import Bridge
from relay.envelope import Envelope, Source

class OpcUaBridge(Bridge):
    type = "opcua"

    async def run(self) -> None:
        async for node, value, ts in subscribe_opcua(self.options["endpoint"], self.options["nodes"]):
            env = Envelope(source=Source(service=self.name, site=self.relay.source.site),
                           kind="opcua.value.changed", time=ts, data={"node": node, "value": value},
                           entities=await self.resolve(node))
            await self.relay.publish_envelope(env)
```

Register it in the package's `pyproject.toml`, and `relay serve` finds it once the package is installed:

```toml
[project.entry-points."relay.bridges"]
opcua = "my_bridges.opcua:OpcUaBridge"
```

Planned for work: MQTT Sparkplug B, OPC UA, Kafka, and Azure Event Hubs into ADX and Fabric. Planned from the
existing pieces: Sigint's webhook, Kafka and MQTT outputs, and Lattice's event stream.
