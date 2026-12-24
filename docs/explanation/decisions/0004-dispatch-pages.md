# 4. Dispatch decides who is paged, and Relay delivers

Accepted December 2026. Issues: [#121](https://github.com/areed145/relay/issues/121),
[#49](https://github.com/areed145/relay/issues/49), [#100](https://github.com/areed145/relay/issues/100),
[#113](https://github.com/areed145/relay/issues/113).

## Context

The notify bridge had the paging rules: a route matched `work.*.task.created` and named a phone. So it paged a phone
rather than whoever was on shift, once per message however many came together, with a blank title when the message had
none, and nobody at all when a command expired. A bridge can't do better. It doesn't know who is on call, whether
anyone answered, or which alarms are one failure. Dispatch does.

## Decision

- **Dispatch decides, because paging is who does what, by when.** It keeps the rotas, turns a role into people as each
  page goes out, climbs the levels until someone answers, and puts a burst in one page. Rules name roles, never people.
- **A page is a message.** Dispatch publishes `work.<site>.page.requested`, `.updated` and `.cleared` with `to`
  (people), `title`, `message` and `tag` already set. It goes through the outbox like any other event, so it is in the
  case's chain and history.
- **Relay delivers, and knows only phones.** The bridge maps each person to an address. It decides one thing, about
  delivery: a page that is late is dropped when a later one has replaced it.
- **An alarm that cleared before anyone answered becomes a short note,** without a sound. A deployment can choose to
  send nothing (`cleared: drop`).
- **Every time limit that passes raises an event Dispatch can page for,** a Helm command's included. Helm doesn't page.

## What it costs

- With Dispatch down, nothing pages. Watching the pieces themselves is
  [#37](https://github.com/areed145/relay/issues/37), and can't go through Dispatch alone ([decision 15](0015-who-says-a-piece-stopped.md)).
- Dispatch doesn't know whether a phone got the page. An unanswered page climbs either way; one the bridge couldn't
  deliver is a dead letter.
- A person is in two files: their roles and shifts in Dispatch, their phone in Relay, until the shared sign-in
  ([#35](https://github.com/areed145/relay/issues/35)) knows both.
