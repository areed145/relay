# Install

Relay needs Python 3.11 or newer and a NATS server with JetStream (2.10 or newer; tested on 2.12).

```bash
pip install "relay-bus[all] @ git+https://github.com/areed145/relay"
```

The extras: `mcp` (the MCP server), `homeassistant` (the Home Assistant bridge), `opcua` (the OPC UA bridge), `postgres` (the registry in
Postgres), `all` for every one.

To try it on a laptop first, follow [Getting started](../tutorials/index.md).

## In a container

```bash
docker build -t relay .
docker run -e RELAY_CONFIG=/etc/relay/relay.yaml -v $PWD/relay.yaml:/etc/relay/relay.yaml -p 8096:8096 relay
```

## As a service

`deploy/relay.service` runs Relay under systemd from a virtualenv in `/opt/relay/venv`, beside a `nats-server`
installed the same way.
