# The envelope

Every message carries the same header fields, whatever the payload:

| Field | Meaning |
|---|---|
| `id` | Unique message id, a [ULID](https://github.com/ulid/spec): 26 characters, sortable by time. JetStream deduplicates on it. |
| `source` | The service and site that published it: `{"service": "sigint", "site": "lake"}`, written `sigint@lake` |
| `kind` | The registered message type, `<domain>.<kind>.<event>`, such as `sigint.alert.opened` |
| `schema` | The schema version the payload follows |
| `time` | When the event happened |
| `sent` | When it was published, set by the client. Separate from `time`, so late data is honest. |
| `entities` | Lattice entity ids the message is about |
| `correlation` | Ties a chain of messages together, such as an alert, its case and its command |
| `causation` | The `id` of the message that directly caused this one, when one did |
| `data` | The payload |

```json
{
  "id": "01JFX3T8Q4ZK8V9R2M6N0C5B7A",
  "source": {"service": "sigint", "site": "lake"},
  "kind": "sigint.alert.opened",
  "schema": 1,
  "time": "2026-12-20T20:41:07Z",
  "sent": "2026-12-20T20:41:08.112Z",
  "entities": ["ent_01JBOILER"],
  "data": {"alert_id": "a-17", "monitor": "boiler-temp", "severity": "warning", "score": 6.2}
}
```

## On the wire

A message's body is the whole envelope as JSON. Its NATS headers repeat the fields a router needs without reading
the body: `Nats-Msg-Id` (the id), `Relay-Kind`, `Relay-Schema` and, when set, `Relay-Correlation`.

The envelope's `source.site` must match the site in the subject, and the client refuses to publish as another
site. NATS permissions make sure a site's credentials can only publish that site's subjects
(see [Security](../how-to/security.md)), so `source` can be trusted.

## Correlation

**The rule:** a message caused by another copies the cause's `correlation`, or, if the cause had none, starts one
from the cause's `id`. Nothing else starts a correlation except a message that nothing caused, which may leave it
empty (its `id` then stands for it).

`Envelope.reply()` follows the rule for you: it keeps the entities and carries the cause's correlation (or its id).
A piece that stores something caused by a message keeps the correlation with it, and every event it publishes about
that thing carries it:

| Cause | Effect | Correlation |
|---|---|---|
| `sigint.<site>.alert.opened` | Dispatch's case, its tasks, and every `work.<site>.case.*` and `work.<site>.task.*` about them | The alert's correlation, or the alert's id |
| A Dispatch step (or a person on a case) | Helm's command and every `control.<site>.command.*` about it | The case's correlation |
| A case or a command | Seer's answers about it (`agents.<site>.*`) | The case's or the command's correlation |
| A Home Assistant automation | The state changes it causes | Home Assistant's context id |

So an alert, the case Dispatch opens for it, the page, the command Helm runs and Seer's answer all share one
correlation, and Conn builds a case's timeline from every message that carries it.

## Causation

Correlation says which chain a message is in; `causation` says which message in it directly caused this one, so a
chain can be drawn as a tree ("why did this page me?"). **The rule:** a message caused by another message carries
that message's `id`. A message a person or a clock caused (an accept, an escalation) has none, and the events a
piece writes in one step after the first carry the first's id. `Envelope.reply()` sets it for you.

| Message | Causation |
|---|---|
| `sigint.<site>.alert.opened` | none: data caused it |
| `sigint.<site>.alert.updated`, `.closed` | the alert's previous message (its `opened`, or the last `updated`) |
| `work.<site>.case.opened` from a trigger | the message that triggered it |
| `work.<site>.task.created` for the first step | the `case.opened` |
| `work.<site>.case.message` from a trigger (`cleared`) | the message that triggered it |
| Events that follow in the same step (the case closing) | the step's first event |
| `work.<site>.case.triaged`, a task claimed or completed | none: a person caused it |
| `control.<site>.command.requested` | what the requester passed (a Dispatch event, or none) |
| `control.<site>.command.blocked` at request time | the `requested` |
| `control.<site>.command.started` | the event that let it run: its `requested`, or the last `approved` |
| `control.<site>.command.succeeded`, `.failed` | the `started` |
| `control.<site>.command.approved`, `.rejected`, `.cancelled` | none: a person caused it |
| `lattice.<site>.*` | none: a person or a matching run caused it |

It is in the NATS header `Relay-Causation` and the CloudEvent attribute `relaycausation`.

## CloudEvents

The envelope follows the shape of [CloudEvents](https://cloudevents.io) 1.0, so it maps cleanly onto Event Hubs and
Kafka at work. `to_cloudevent()` and `from_cloudevent()` convert both ways:

| Envelope | CloudEvent |
|---|---|
| `id` | `id` |
| `source` | `source`: `/relay/<site>/<service>` |
| `kind` | `type` |
| `schema` | `dataschema`: `relay:<kind>/v<schema>` |
| `time` | `time` |
| `entities` | `relayentities` (space-separated) |
| `correlation` | `relaycorrelation` |
| `causation` | `relaycausation` |
| `sent` | `relaysent` |
| `data` | `data` |
