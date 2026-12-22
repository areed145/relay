# 11. History stays in the streams, for five years

Accepted December 2026. Issue: [#212](https://github.com/areed145/relay/issues/212).

## Context

The houses' hub kept alerts, work and answers for 90 days and commands for a year. After that a chain could not be read
back: a winter's alarms were gone by summer, and a command outlived the alert that led to it. Comparing how cases were
handled needs many repeats of the same alarm, and a home has few. What Relay has dropped can't be recovered.

There were two ways to keep it: leave the messages in their streams for longer, or export them on a schedule to files or
a database.

## Decision

- **Keep the messages in the streams.** `sigint`, `work`, `control` and `agents` get `max_age: 1825d`, five years, in both
  deploy files. It is one line for each, nothing new to run or watch, and everything that reads Relay today reads old
  messages the same way.
- **The four are kept equally long,** because they are one chain. The shortest would decide how much of it is left.
- **No `max_bytes` on them.** At that limit a stream silently drops its oldest messages, which are the ones this is for.
  Age is the limit.
- **An old chain has to be findable, too.** Reading by `correlation` searched only the newest 1000 messages in each domain,
  so a kept chain would still have been lost from sight. The search now starts from when the chain's id was made.
- **Readings are not part of this.** `ha` and `z2m` are far bigger, and the historian has them.

## The space it takes

In the drills a stored message takes about 880 bytes, and an alarm with a case about ten messages, so 9 KB.

| Messages a day in the four domains | Five years |
|---|---|
| 100, about ten cases | 0.2 GB |
| 1000 | 1.6 GB |

The hub's JetStream store may use 20 GB (`max_file_store` in `deploy/nats/hub.conf`). These are estimates from the drills,
not counts from a house: `GET /api/streams` shows each stream's real `messages` and `bytes`.

## What it costs

- One copy, on the hub's disk. If its `nats-data` volume is lost, so is the joined history. Back it up with the host.
- Reading a chain by `correlation` reads up to 10,000 messages in each domain, about a second's work.
- A chain with more than 10,000 messages of its domain between its start and one of its later messages misses that one, unless it is
  among the newest 1000. At 100 messages a day that is over three months.

## Changing it later

Making it longer is a change to `max_age` and a restart, and loses nothing. Making it shorter deletes what is older at once.
An export can still be added, and would start with everything these streams hold.
