# 10. A person has several channels, and accepts in Conn

Accepted December 2026. Issue: [#36](https://github.com/areed145/relay/issues/36). Builds on
[decision 4](0004-dispatch-pages.md).

## Context

The pager had one target: Home Assistant's phone app, or one webhook. A gas field or a tower has no Home Assistant. And
with a single way to reach people, its failure is silent: with Home Assistant down, nobody is paged, not even about that.

## Decision

- **A channel is Relay's; Dispatch doesn't know there are any.** Dispatch still says who, when and in what words. Adding a
  channel changes nothing there.
- **Each channel says what it can do**: arrive without a sound, replace the page before, take one away. The bridge leaves
  out what a channel can only turn into noise. Dispatch sends the same page whatever people carry.
- **A person has several ways to be reached**, in order: for every page, only when those before it failed, or only once
  nobody answered. The last reads what Dispatch already says in the page (`reason`), so the levels stay Dispatch's.
- **A fallback goes out at the first failure,** and the way that failed is still retried. Someone may hear twice. Waiting out the retries
  would cost half a minute of an urgent alarm, and stopping them would leave a page in a mailbox nobody is looking at.
- **A channel that is slow or hangs slows only itself.** Pages go out side by side, up to eight at once on each channel;
  only what is said about the same page keeps its order. Cutting a slow channel short was tried and dropped: a mail server may
  take the page after we stop waiting, and it is then sent again.
- **People accept in Conn, from every channel.** Each page is a link. A button that accepted by itself would need a
  credential inside the page, readable by whoever holds the phone or the mailbox, and Dispatch wouldn't know who
  pressed it ([decision 6](0006-who-is-asking.md)).
- **People change their own ways, and the site's config stays the start** ([#223](https://github.com/areed145/relay/issues/223)).
  The channels and their passwords are the site's. Which of them reach a person, and when, is theirs to say, in Conn, kept in
  Relay's store beside the config. The other way, writing the config from a screen, would put one person's change in
  everyone's file. Nobody else can change it, not even for them, and no agent can.
- **A way works once its person said a test page arrived.** No service can say that. A new address starts out untested, and a
  way whose service refuses pages shows as failing. Relay knows this and Dispatch knows who is on call, so Conn is where the
  two meet.
- **Delivered means the service took it.** None of these can say more, so an unanswered page climbs, as before.

## The channels

| | Without an outside cloud | Rings at 3 am | Needs |
|---|---|---|---|
| **ntfy** | Yes; iPhones need ntfy.sh to wake them | Yes | A small server, and an app per phone |
| **Teams** | No | By each person's settings | A Workflows webhook |
| **Email** | Yes, with a mail server on site | No | A mail account; for a card in Outlook, a sender registered with Microsoft |
| **Webhook** | If the pager is on site | Depends on the pager | An HTTP API |
| Pushover | No | Yes | A paid app per person. ntfy does the same and can stay on site |
| Texts and voice calls | No; a modem on site could | Yes | A paid provider or a modem, through a webhook for now |
| Radio, public address | Yes | Yes | The site's own gateway, through a webhook |

ntfy, Teams and email are built in. The first is the only one of them that rings reliably and can stay on site. Teams
and email are where work sites already are.

## What it costs

- The config no longer says everything about who is reached how. `relay reach` does, and Relay's store belongs in the backups.
- Relay has one token, so until people sign in to Conn, whoever opens it can say they are someone else and change how that person
  is reached.
- A page can arrive more than once, on two channels.
- A service that has a page and doesn't answer within a minute may get it again: a page twice beats a page lost.
- The bridge remembers in memory which pages went a conditional way. After a restart, the "cleared" note for one of
  those goes only to the ways that get every page.
- Teams and Outlook cards follow Microsoft's published formats, but have not been tried against a real tenant.
- Nothing raises an alarm when a channel keeps failing. That belongs to watching Ops OS itself
  ([#37](https://github.com/areed145/relay/issues/37)); `GET /api/info` has what it needs.
