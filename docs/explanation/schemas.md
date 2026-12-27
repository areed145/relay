# Schemas

The registry holds every message kind and, for each, numbered versions of a [JSON Schema](https://json-schema.org)
for its `data`. A producer names the version it follows in the envelope's `schema` field.

## Defining kinds

Kinds live in YAML or JSON files, checked into the repo of the piece that owns them, and are loaded from the paths
in `registry.paths`. A file holds one kind, or a list under `kinds:`:

```yaml
kinds:
  - kind: sigint.alert.opened
    description: A monitor opened an alert
    versions:
      1:
        type: object
        required: [alert_id, monitor, severity]
        properties:
          alert_id: {type: string}
          monitor: {type: string}
          severity: {enum: [info, warning, critical]}
          score: {type: number}
```

Kinds can also be registered over HTTP (`PUT /api/kinds/<kind>`) and are kept in the store (SQLite, or Postgres at a
hub). `examples/kinds/` holds the kinds for Home Assistant, a control system over OPC UA, Sigint's alerts, Dispatch's work events and the demo.

## Each producer owns its kinds

Pieces don't import each other's code, so Relay is where a consumer reads a producer's message shapes. Each producer
keeps the kinds it publishes in its own repo (Sigint's `sigint.alert.*`, Dispatch's `work.*`, Lattice's
`lattice.entity.*`) and registers them at deploy time:

```console
$ relay kinds --load ../sigint/kinds --push http://relay:8096      # RELAY_TOKEN from the environment
  pushed sigint.alert.opened v2
```

or from Python with `relay.registry.push_kinds(url, paths)`. A consumer reads them back over HTTP
(`GET /api/kinds/<kind>/schema`, a plain JSON Schema with `$id` `relay:<kind>/v<n>`) or MCP (`get_schema`), and can
check its own fixtures against them in its contract tests. The copies in `examples/kinds/` are for Relay's own tests.

## Versions

A version is never changed in place once something consumes it. A change that could break a consumer is a new
version; producers move to it when they're ready, and consumers read `schema` to tell them apart. The client
publishes the latest version unless told otherwise.

## Where payloads are checked

| Where | What happens to a payload that doesn't fit |
|---|---|
| The Python client, before sending | Refused with `ValidationFailed`; nothing is sent |
| The HTTP API and webhooks | 422 with the list of errors |
| A responder, on a request | The requester gets a `RemoteError` |
| The guard at the hub, on everything stored | Parked in dead letters with the reasons, and counted against its source |

The guard is there for producers that don't use the client: a device on MQTT, a script with a raw NATS client. It
can't stop live subscribers seeing a bad message, but it makes sure someone finds out.

## Modes

`registry.mode: strict` (the default) refuses kinds that aren't registered. `open` lets them through with only the
envelope checked, which helps while a deployment is being set up.
