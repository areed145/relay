# 15. Relay says that a piece stopped, and pages itself only where Dispatch can't

Accepted December 2026. Issue: [#37](https://github.com/areed145/relay/issues/37). Builds on
[decision 1](0001-site-liveness.md) and [decision 4](0004-dispatch-pages.md).

## Context

Every alarm goes through the pieces: Sigint finds it, Relay carries it, Dispatch decides who hears. When one of them stops,
the others see nothing wrong, and silence reads as all clear. Conn showed it to whoever was looking.

A page about a stopped piece must not need that piece.

## Decision

- **The hub's Relay asks each piece how it is,** over HTTP, with the health route every piece has. It runs all the time, it
  already watches the sites, and it has the pager.
- **Dispatch pages where it can.** A stopped piece is an event like a quiet site. A trigger opens a case, so who is on call, repeats
  and accepting work as they do for any alarm.
- **Relay pages itself where it can't:** for Dispatch and for NATS. That page goes from the watch to the notify bridge's channels
  inside one process, with no message between. The config names the people, because the piece that knows who is on call is the one
  that stopped.
- **Another site watches the hub.** Nothing on a server can say that the server is gone. A leaf already hears the hub's heartbeats, so
  it needs no new connection, and it pages through its own house's channel.
- **A person can change each watch** in Conn, as with every alarm. A leaf's go to the hub in its heartbeat, and the changes come
  back in the hub's. The leaf keeps them, since it needs them when the hub is gone.

## What it costs

- Relay now names people in one place besides the pager's addresses. It is only for these pages, and a rota doesn't apply.
- A page from Relay itself can't be accepted, so it isn't repeated. It comes once.
- When the link between the sites is down, the leaf can't tell that from a dead hub. Its page says so, and it waits 5 minutes.
- Two minutes pass before anyone hears, so that an update pages nobody.

## Not chosen

- **Home Assistant or an outside uptime service.** Either would work, but the alarm would live outside Ops OS, where Conn
  can't show or change it. Someone with a single site should still have one, since no leaf watches its hub.
- **Dispatch watching Relay.** Its pages go out through Relay.
- **Conn watching.** It keeps no state and decides nothing.
