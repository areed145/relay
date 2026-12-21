# Getting started

In this tutorial you run a Relay node on your laptop, publish messages through it, watch one get refused for a bad
payload, and see them all in the console. It takes about ten minutes.

You need Python 3.11 or newer and a NATS server with JetStream (2.10 or newer; tested on 2.12).

## 1. Install

```bash
git clone https://github.com/areed145/relay && cd relay
pip install -e ".[all]"
```

## 2. Start NATS and the node

```bash
nats-server -js &                                     # or: docker run -p 4222:4222 nats:2.12-alpine -js
relay -c examples/relay.local.yaml streams --apply    # create this node's streams
relay -c examples/relay.local.yaml serve              # API and console on http://localhost:8096
```

`streams --apply` creates one stream per domain in the example's `topology.domains`. Open
<http://localhost:8096> and leave it open.

## 3. Publish

In another terminal, start a publisher that sends a reading a second, and watch them arrive:

```bash
relay -c examples/relay.local.yaml demo                         # a reading a second
relay -c examples/relay.local.yaml sub 'demo.>'                 # watch them
```

The console's **Live** tab shows the same messages. Click one to see its whole [envelope](../explanation/envelope.md):
who sent it, its kind, its time and its data.

## 4. Get refused

Publish a reading with no value or unit:

```bash
relay -c examples/relay.local.yaml pub demo.reading.taken '{"sensor": "t1"}'
```

Relay refuses it: the `demo.reading.taken` kind has a [schema](../explanation/schemas.md), and the payload doesn't
fit. The **Publishers** tab counts the rejection.

## 5. Send through a bridge

The example config has a webhook bridge. Post to it as any outside system would:

```bash
curl -X POST localhost:8096/hooks/hooks -H 'Content-Type: application/json' \
  -d '{"reading": {"sensor": "t2", "value": 19.5, "unit": "C"}}'
```

The bridge wraps the body in an envelope and publishes it, and it shows in **Live** beside the others.

## Next

- [Sites and streams](../explanation/topology.md): how a hub and leaf nodes keep working through a link drop.
- [The home deployment](../how-to/home-deployment.md): the same thing across two houses.
- [Configuration](../reference/configuration.md) and [Command line](../reference/cli.md): every option.
