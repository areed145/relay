# 31. Readings that catch up have a link of their own

Accepted December 2026. Issue: [#689](https://github.com/areed145/relay/issues/689).

## Context

When a site's link comes back, the hub copies what the site stored. On a slow line a new alert waited behind those copies. NATS puts nothing on a link ahead of what is
already waiting for it, and lets a stream's copies have 2 MB on the way, and up to 32 MB once they flow. With 40,000 readings of a kilobyte catching up, a new alert took up to 7.5 seconds
at 10 Mbit/s, and more than a minute at 2 Mbit/s.

## Decision

- **A site can have a second link to the hub, which carries the copies of readings and nothing else.** Two connections share a line about evenly, so the first one is never
  behind the second one's queue. In the same test a new alert took 0.05 seconds at 10 Mbit/s, and 0.15 at 2.
- **The hub's settings say which domains carry readings** (`topology.readings`), and it copies those on subjects of their own. Relay knows no domain by name.
- **The second link has its own key and its own account at the hub**, as the first one does ([decision 29](0029-a-key-and-an-account-for-each-site.md)). NATS takes two links from one
  server only when they are in different accounts. The hub lets that key send only those copies, and hear nothing: without that limit it would reach the house's own link, which
  is in the same account.
- **Nothing is copied again when a house changes to two links or back.** The hub goes on from the last message it has.

## Consequences

- One more key for each site, and a file more at each end to choose from.
- A new reading is heard live at once, but in the hub's stream it comes after the older ones. Who needs the newest value listens live.
- When both links are down, nothing changes: everything waits at the site. When only the second one is down, readings wait and alerts don't.
- It needs a link with a key. A house that still links in with the shared password has one link.
- The router's own queue is still shared. What it holds, both links wait for.

## Alternatives

- **A smaller limit on what is on the way**, with a durable consumer at the site that the hub copies from (NATS 2.14, at both ends). It needs no second link. But the hub would
  take a site it already copies for a new one, so the change and every way back would need care not to copy all of it again, an older NATS couldn't open the hub's streams
  afterwards, and a hub restored from a backup would miss what the site had already counted as sent.
- **A limit on speed.** NATS has one for a consumer, but not for the copying between streams, and a fixed speed is wrong for every line but one.
- **A queue in Relay that sends by priority.** NATS does the sending, and Relay builds no broker features.
