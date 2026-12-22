# 7. A handover is an offer until someone accepts it

Accepted December 2026. Issues: [#122](https://github.com/areed145/relay/issues/122),
[#50](https://github.com/areed145/relay/issues/50), [#51](https://github.com/areed145/relay/issues/51).

## Context

A hand-off moved a task at once, with no note, whether or not the other person was there. A shift change was one task at a
time, nothing listed what a shift left in flight, and a command waiting for approval stayed with the person who had gone
home. In the shift-change drill the night operator's shut-in ran for nobody on site. The
[UK HSE](https://www.hse.gov.uk/humanfactors/topics/shift-handover.htm) asks for a handover that is prepared, two-way,
written and accepted.

## Decision

- **Work belongs to one person at every moment.** A handover, of one step or a whole shift, is an offer: everything in it
  stays the sender's until the other person accepts, and shows in both people's work meanwhile. Accepting moves the cases
  and the steps together. A hand-off to a queue or an agent still moves at once, since neither can
  accept.
- **An offer nobody answers reaches people.** After `accept_within` (15 minutes unless set) Dispatch pages the sender and,
  if the config names one, a role. It never accepts by itself.
- **The note is part of it.** Dispatch drafts the list and a summary; the person leaving writes what to watch and what is
  unusual. The note stays on the handover, and its summary goes in the chain of each case whose step moved.
- **Helm keeps its own commands.** Dispatch asks Helm which ones wait on the person, and asks it to reassign them once the
  handover is accepted. Helm records Dispatch as the actor, with the handover's id.
- **Taking over a command never gives the right to approve it.** `requested_by` doesn't change, and nobody who has owned a
  command can approve it. Otherwise two people could approve anything by passing it between them.
- **Only people hand over.** An agent can read a draft and point out what is missing. It can't offer or accept.
- **Accepting doesn't change who is on call.** The rota does, or an override.

## What it costs

- Work and commands can't move in one transaction. If Helm is silent, the cases and steps are the next person's while the
  commands wait; Dispatch asks again at each sweep, and the handover shows which haven't moved.
- Names decide who a command was reassigned to, since Dispatch has no sign-in id to give Helm
  ([helm#20](https://github.com/areed145/helm/issues/20)).
- Whoever is relieved early has to wait for an answer, or hand the step back to its queue.
