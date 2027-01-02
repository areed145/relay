# Python client

The client is the one piece of Relay other services import. It's async (`asyncio`, on
[nats-py](https://github.com/nats-io/nats.py)) and fully typed.

```python
from relay import Envelope, Registry, Relay

registry = Registry.from_paths(["kinds/"])          # or None to skip payload checks

async with Relay("sigint", site="lake", servers=["nats://127.0.0.1:4222"], registry=registry) as relay:
    env = await relay.publish("sigint.alert.opened",
                              {"alert_id": "a-17", "monitor": "boiler-temp", "severity": "warning"},
                              entities=["ent_01JBOILER"])
```

`Relay.from_config(cfg, registry)` builds one from a [config file](configuration.md).

## Publishing

| Method | Does |
|---|---|
| `publish(kind, data, *, entities=(), correlation=None, causation=None, time=None, schema=None, durable=True)` | Build, check and publish. Durable waits for the site's stream to store it; `durable=False` is fire and forget. Returns the envelope. |
| `publish_envelope(env, durable=True)` | Publish an envelope you built (bridges do this) |
| `envelope(kind, data, ...)` | Build an envelope from this client's source, with the kind's latest schema version |

Publishing raises `ValidationFailed` (with `.errors`) for a payload that doesn't fit, and `RelayError` for a site
other than the client's own, or when no stream stores the subject.

## Receiving

```python
async def on_alert(env: Envelope) -> None:
    print(env.source, env.entities, env.data)

await relay.subscribe("sigint.*.alert.>", on_alert)                    # live only
await relay.consume("sigint.*.alert.>", "dispatch-triage", on_alert)   # durable, at least once
await relay.consume("ha.>", "backfill", on_alert, deliver="since", since=datetime(2026, 12, 1, tzinfo=UTC))
envs = await relay.replay("ha.hewie.state.changed", since=yesterday, limit=500)
```

`consume` runs the handler for every message under a named durable consumer, which picks up where it left off after
a restart. A handler that raises is retried with backoff; after `max_deliver` tries (default 5) the message goes to
dead letters with the error. Raise `relay.Reject` for a message that will never succeed, to skip the retries.

`replay` gives everything this node's site had published when you asked, up to `limit`. When it can't, such as just after NATS started,
it raises `RelayError`, and doesn't answer with a part.

`subscribe` on `>` leaves out requests and their answers, which are between two services. `rpc.>` has the requests.

Messages are handled one after another. With `apart`, a function that names each message, those with different names are
handled side by side, up to `batch` (64) at once, and those with the same name in order. A handler that waits on
something slow then holds up only its own, and the broker doesn't send its message again meanwhile.

A durable asked for with another pattern changes to it. With `deliver="new"` (the default) it keeps its place and its
order: what it missed on subjects both patterns cover is still handled, and subjects only the new one covers start from
the change. With `all` or `since` it starts again from there, so the handler sees messages it has seen before. This
holds within one stream; on a hub, a pattern in another domain makes a new consumer and leaves the old one
behind, which goes on from its old place if the pattern ever comes back. Stop the old process before starting one with
another pattern: two that share a durable share its messages.

## Last values

| Method | Does |
|---|---|
| `state(entity=None, *, site=None)` | What an entity is now (by Lattice id or the source's name), or every entity: live components and stale ones. See [Last values and liveness](../explanation/state.md). |
| `sources(*, site=None)` | Each source's liveness |
| `sites()` | Each site's liveness as the hub hears it. Empty at a leaf. |

## Request and reply

```python
async def start_case(env: Envelope) -> dict:
    return {"case": await open_case(env.data)}

await dispatch.serve("work.case.start", start_case)
reply = await sigint.request("work.case.start", {"alert_id": "a-17"}, site="ioc", timeout=5)
```

Requests are answered in turn. With `at_once=True`, `serve` answers them side by side, for a responder that may be slow.

The reply is an envelope with the request's correlation. An exception in the responder reaches the requester as
`RemoteError`.

## Envelope

See [The envelope](../explanation/envelope.md). Useful members: `subject`, `encode()` / `decode()`, `headers()`,
`reply(kind, data, source)`, `to_cloudevent()` / `from_cloudevent()`.

## Registry

| Member | Does |
|---|---|
| `Registry(store=None, mode="strict")` | In memory unless given a store from `relay.store.open_store(url)` |
| `Registry.from_paths(paths)` | Load kind files |
| `register(kind, version, schema, description="")` | Add or replace a version |
| `errors(env)` / `check(env)` | List what's wrong / raise `ValidationFailed` |
| `kinds()`, `get(kind)`, `latest(kind)` | Read the registry |
| `get(kind).json_schema(version=None)` | One version's JSON Schema with `$id` `relay:<kind>/v<n>` |
| `relay.registry.push_kinds(url, paths, token=None)` | Register a producer's own kind files with a running Relay over HTTP |

## Subjects

`Kind.parse("sigint.alert.opened").subject("lake")`, `Subject.parse("sigint.lake.alert.opened")`,
`pattern(domain, site, kind, event)` and `matches(pattern, subject)`.
