# 17. A site owns its cases, link or no link

Accepted December 2026. Issue: [#89](https://github.com/areed145/relay/issues/89). Builds on
[decision 1](0001-site-liveness.md) and [decision 8](0008-a-site-is-sent-to-its-owners.md).

## Context

A site buffers its messages while its link to the hub is down, and Sigint there keeps finding problems. But with one Dispatch, at
the hub, nobody hears of them until the link is back. That is when a house without power or a well pad without a radio
needs someone most.

Two Dispatches that both work a site's cases would have to agree again after each link drop, over who claimed what and which of
two answers counts.

## Decision

- **A site with a Dispatch of its own works its own cases, always.** Nothing changes hands when the link drops, so nothing is
  merged when it returns.
- **The hub keeps copies,** so one screen shows every site. Its Dispatch asks each site's for the cases that changed since it last
  asked, over Relay's request and reply. The site makes the connection, so it opens no port.
- **An answer at the hub is passed to the site,** which does it by its own rules. While the site can't be reached the hub refuses
  the answer and doesn't keep it: when it arrived, someone at the site may have done something else.
- **A site's own Relay delivers its pages,** and the hub never repeats one. The hub pages that the site went quiet, which the site
  can't say.
- **How people chose to be reached at the hub counts at the site** ([#354](https://github.com/areed145/relay/issues/354)), on the
  channels the site says are the same at both. The site asks for it, and keeps the answer. Its own list stays behind that, for when
  what someone chose needs the hub or the internet. The answer is never stored as a message, and Relay's console and API don't show it, but whoever may read everything on NATS can.
- **Who the hub puts on call counts at the site,** for the roles the site names. Cut off, it goes by the last it heard.
- **A step for an agent at the hub is passed over** once the hub has been silent for a while.
- **It is a choice for each site.** One without a Dispatch is worked at the hub, as before: it only needs a Relay.
- **One Helm for each piece of equipment.** The hub's commands a site's equipment until the site has its own. A Helm that holds two
  sites' setups lets one site's policies and approvers count at the other ([#342](https://github.com/areed145/relay/issues/342)),
  so that has to be fixed first for sites that don't share their people.

## What it costs

- A site that works alone runs three pieces: Relay, Sigint and Dispatch. A small computer is enough.
- A copy is up to 2 seconds old, and can't be answered while the link is down.
- A site's clock and the hub's have to agree to within 15 seconds, or answers from the hub aren't taken.
- Seer's brief is missing from a case that the site worked alone.
- Every site that asks gets how each person at the hub chose to be reached, not only those who work there.
- A site still needs a list of its own for its own channels, such as the Home Assistant there.

## Not chosen

- **The site takes over when the link drops, and gives back.** Both sides can be up with only the link between them down, so
  both would open and page the same cases.
- **Merging two histories by their events.** Two people can claim the same step, and no rule for picking one is right for both.
- **Keeping answers at the hub until the link is back.** The person believes it is done.
- **Copies from the events on Relay.** A case shows more than its events say, so the hub would have to repeat Dispatch's rules.
