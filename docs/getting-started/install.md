# Install

Relay needs Python 3.11 or newer and a NATS server with JetStream (2.10 or newer; tested on 2.12).

```bash
pip install "relay-bus[all] @ git+https://github.com/areed145/relay"
```

The extras: `mcp` (the MCP server), `homeassistant` (the Home Assistant bridge), `postgres` (the registry in
Postgres), `all` for every one.

## A first node on a laptop

```bash
nats-server -js &                                     # or: docker run -p 4222:4222 nats:2.12-alpine -js
git clone https://github.com/areed145/relay && cd relay
relay -c examples/relay.local.yaml streams --apply    # create this node's streams
relay -c examples/relay.local.yaml serve              # API and console on http://localhost:8096
```

In another terminal:

```bash
relay -c examples/relay.local.yaml demo                         # a reading a second
relay -c examples/relay.local.yaml sub 'demo.>'                 # watch them
relay -c examples/relay.local.yaml pub demo.reading.taken '{"sensor": "t1"}'   # refused: no value or unit
curl -X POST localhost:8096/hooks/hooks -H 'Content-Type: application/json' \
  -d '{"reading": {"sensor": "t2", "value": 19.5, "unit": "C"}}'
```

## In a container

```bash
docker build -t relay .
docker run -e RELAY_CONFIG=/etc/relay/relay.yaml -v $PWD/relay.yaml:/etc/relay/relay.yaml -p 8096:8096 relay
```

## As a service

`deploy/relay.service` runs Relay under systemd from a virtualenv in `/opt/relay/venv`, beside a `nats-server`
installed the same way.
