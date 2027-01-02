# Principle and scope

!!! abstract "The guiding principle"
    **Relay owns how the pieces, and what they listen to, reach each other: events on NATS and requests over HTTP.**
    **It owns nothing about what is said, or what anyone does about it.**

Every feature is measured against that sentence. If a change helps a message arrive, arrive once, arrive in a shape
the receiver can trust, or be found again later, or helps a request reach the piece it is for, it belongs in Relay. If it interprets the message or acts on it, it
belongs to the producer, the consumer, or another piece of the stack.

```mermaid
flowchart LR
  subgraph Producers
    HA[Home Assistant]
    S[Sigint]
    L[Lattice]
    D[Devices over MQTT]
  end
  subgraph Relay[Relay: delivery]
    direction TB
    E[Envelope and schema check] --> B[NATS JetStream<br/>subjects, streams, sites]
  end
  subgraph Consumers
    W[Dispatch<br/>work]
    H[Helm<br/>control]
    C[Conn<br/>console]
    A[Seer<br/>agents]
  end
  Producers --> Relay --> Consumers
```

## Deciding where something goes

Ask these in order. The first "yes" decides.

1. **Is it a recorded measurement kept for the long term?** It belongs to the time series store. Relay carries
   readings to it; it doesn't keep them beyond a stream's retention.
2. **Is it about what a thing is or how things connect?** It belongs to Lattice. Relay carries Lattice ids in the
   envelope but never decides them; a bridge asks Lattice.
3. **Is it a judgment about behavior** (abnormal, a cause, a forecast)? It belongs to Sigint.
4. **Is it a decision about who does what, or an action on equipment?** It belongs to Dispatch or Helm. Helm uses
   Relay as its transport, with its own approvals.
5. **Is it about getting a message there** (envelopes, subjects, schemas, routing, buffering, replay, delivery
   guarantees, dead letters, protocol translation), or getting a request to the piece it is for (the rules for a call, the gateway)? **It belongs in Relay.**

A shorter test: *if the answer would be the same whatever the message said, it's Relay's.*

## Inside Relay

| Piece | Why it's Relay's |
|---|---|
| The envelope, subject rules, schema registry and checks | The contract for any message to be delivered and trusted |
| Site streams, hub sourcing, deduplication | Delivery across sites, through link drops, exactly once in storage |
| Durable consumers, replay, dead letters | Delivery to a receiver that was down, or failed |
| Bridges | Translation between protocols, without interpretation |
| The rules for requests, and a site's [gateway](../how-to/a-name-for-each-piece.md) | Where a call goes is the same whatever it says. The pieces still call each other directly ([decision 27](decisions/0027-events-on-nats-requests-over-http.md)) |
| The console, HTTP API and MCP server | Seeing what is being delivered, and to whom |
| [Joining](../how-to/add-a-site.md): a code for a new site, and who said yes | Whether a site may link in is the same question whatever it sends ([decision 41](decisions/0041-a-site-joins-with-a-code.md)) |
| The watch on the pieces | A message nobody is there to send or hear isn't delivered. Who hears of it is Dispatch's to say, except when Dispatch can't ([decision 15](decisions/0015-who-says-a-piece-stopped.md)) |

## Outside Relay

| Belongs elsewhere | Where |
|---|---|
| Storing measurements long term | Time series store (PI and ADX at work, InfluxDB or TimescaleDB at home) |
| Deciding a reading is abnormal | Sigint |
| Turning an event into a task, with an owner and a due date | Dispatch |
| Who may ask a piece for what, and the accounts people sign in with | Each piece, and the sign-in provider |
| The network itself: Tailscale, Cloudflare, DNS | The site. Its installer can offer Tailscale; Relay knows nothing of it |
| Sending a command to equipment | Helm, which uses Relay as its transport |
| Business logic in routes or transforms | The producer or consumer |

A bridge may copy chosen messages out to another protocol (an alert to an MQTT display, say). It may not call a
Home Assistant service or write to a PLC: that is control.
