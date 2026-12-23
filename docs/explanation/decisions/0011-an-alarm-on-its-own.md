# 11. An alarm made on a screen is kept beside the site's folder

Accepted December 2026. Issues: [#199](https://github.com/areed145/relay/issues/199),
[#200](https://github.com/areed145/relay/issues/200).

## Context

[Decision 8](0008-a-site-is-sent-to-its-owners.md) made a site a folder that is sent whole, and the folder the truth. That
suits a person with an editor and Git. A person who adds one alarm on a phone would have to send the whole site: two people
saving at once would lose one change, and the next onboarding would remove any alarm the folder doesn't have.

## Decision

- **An alarm can be saved on its own**, in two halves, each with its owner. Sigint takes what it watches and what it means
  (`PUT /ops/alarms/<id>`). Dispatch takes who hears about it (`PUT /api/recipients/<alarm>`), a rule that names the alarm by
  its record.
- **It is kept by its owner, beside the folder's part.** Sending the folder again neither changes nor removes it. The folder
  is the truth about what is in the folder, and a name belongs to one or the other.
- **A change names the version it changes.** The owner refuses one that someone else overtook, with 409, and keeps what it
  has. The same change sent twice changes nothing.
- **An alarm that can't work is refused before it is saved**: one on a thing Lattice doesn't have, or that nobody would hear.
  A later setup can still take away the role a rule names. The alarm then goes where the site's process says, and Dispatch's
  health check names the rule.
- **Who hears belongs to the trigger that is there.** A second trigger for the same alarm would open a second case.
- **A draft and a trial are kept in Sigint too, and Sigint sends nothing for either**
  ([#221](https://github.com/areed145/relay/issues/221)). Silence at the source needs no rule in Dispatch or the pager to hold
  something back, so none can be forgotten. Who would hear waits in Dispatch. A trial never turns itself on, and an alarm that
  is on can't become either, because it would fall silent unseen.
- **Each half says who saved it last, and an agent only drafts** ([#222](https://github.com/areed145/relay/issues/222)). A
  person turns an alarm on and says who hears. Both owners refuse an agent, in Sigint also for the monitors behind an alarm,
  since a refitted one would leave an alarm that says it is on and never goes off.
- **An alarm can join several conditions, as data** ([#197](https://github.com/areed145/relay/issues/197)). Limits on different
  things are joined with `all`, `any` and `not`, each with its own hold time. A script could say more, but nobody could check it
  before it is saved or draw it on a form. The alert is about one thing: the alarm's own, or the first it names. Each reading
  stands until the next of its own tag, so nothing has to be lined up in time. A silent input makes its condition unknown: when
  the rest doesn't settle it, no alert opens and none closes, and the alarm says which input it is. Opening on a guess would
  page for a flat battery, and closing on one would hide trouble that may still be there. A sensor that must not go silent has
  an alarm of its own for that.
- **How cases are worked can be changed the same way** ([#224](https://github.com/areed145/relay/issues/224)). Dispatch keeps the
  steps a person gave a process beside the setup, as a draft or on, and refuses to turn on steps that would leave a case
  waiting for no one. Unlike an alarm, a change stands in for something the folder has too, so it goes before the folder's
  steps, and Dispatch says when the folder has moved on. A case keeps the steps it opened with, whoever changes them.

## What it costs

- The folder no longer says everything about a site. `GET /ops/alarms` and `GET /api/recipients` list the rest, and
  backing up a site means backing up both stores.
- Two saves to two pieces are not one transaction. Both owners check it first, then the rule
  is saved, then the alarm, so the alarm is never on with the wrong people told. A refused alarm puts the rule back. No answer
  isn't a refusal: the rule stays, and the page says to save again, which does no harm.
- Taking an alarm away is two calls as well: the alarm, then its rule. A rule left behind would speak for the next alarm with
  that id.
- Going back to a Sigint from before this leaves the assets of these alarms running without their records. Take the alarms
  away first. One from before trials would also send a trial's alerts, and one from before conditions would
  watch nothing for an alarm that has them.

## Alternatives

- **Write it back to the folder in Git.** One truth, but a phone would then need Git's credentials and every save would wait
  for a review or a push. An export to the folder can come later.
- **Keep it in Conn.** Conn stores nothing, and Sigint would have to ask it what to watch.
