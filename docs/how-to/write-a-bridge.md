# Write a bridge

A bridge carries messages between Relay and something that doesn't speak it: a protocol, a broker, a webhook. This
guide adds a bridge type as a plug-in, without changing Relay. A bridge translates; it never writes to equipment.
Writes go through Helm.

## 1. Write the class

A bridge is a class with a `type` and an async `run()`. The base class gives it the connected client
(`self.relay`), its options from the config (`self.options`) and an entity resolver (`self.resolve`), which turns a
source's own name for a thing into Lattice ids.

```python
from relay.bridges import Bridge
from relay.envelope import Envelope, Source

class KafkaBridge(Bridge):
    type = "kafka"

    async def run(self) -> None:
        async for topic, value, ts in consume(self.options["servers"], self.options["topics"]):
            env = Envelope(source=Source(service=self.name, site=self.relay.source.site),
                           kind="kafka.record.received", time=ts, data={"topic": topic, "value": value},
                           entities=await self.resolve(topic))
            await self.relay.publish_envelope(env)
```

## 2. Register it

In the package's `pyproject.toml`:

```toml
[project.entry-points."relay.bridges"]
kafka = "my_bridges.kafka:KafkaBridge"
```

`relay serve` finds it once the package is installed.

## 3. Register its kinds

Every kind a bridge publishes needs a schema in the registry, and its domain (`kafka` here) must be in
`topology.domains` so a stream stores it. See [Schemas](../explanation/schemas.md) and
[Configuration](../reference/configuration.md).

## 4. Configure it

Add it under `bridges:` in the node's config with its options, the way the built-in Home Assistant, OPC UA, MQTT and
webhook bridges are configured in [Bridges](../explanation/bridges.md), and restart. Its messages show in the
console's **Live** tab.
