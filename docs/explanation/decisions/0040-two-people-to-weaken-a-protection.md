# 40. Two people to weaken a protection

Accepted January 2027. Issue: [#748](https://github.com/areed145/relay/issues/748).

## Context

One person could turn off any alarm, rule or policy, alone and for good, and the next shift would not know. At a plant, what protects people is taken out of service with
a tag that says who, why and until when, and a second person agrees first. At a house, one person looks after everything, and waiting for somebody else would stop all of it.

## Decision

- **The owner of a setting holds the change.** Sigint keeps one to an alarm, Dispatch one to shelving, a deferral, a rule or a process, and Helm one to a policy. Each refuses to go
  around it from any door: its API, its MCP tools, Conn, the terminal, or a site's whole setup. Conn lists what waits at all three and decides nothing.
- **Nothing is listed unless a site says so.** `second_person` in a site's setup, or the node's file, names what takes two people. Without it nothing changes. An exercise's list is its own.
- **Only what weakens waits.** A stricter limit or new words are made at once. Until somebody else agrees, the old setting holds. Dispatch can't tell stricter from looser in
  a process or a rule, so there any change to a listed one in a site's setup waits, and to any trigger of a site that lists an alarm.
- **Two people, always.** An agent or a service can ask, and then two people have to agree. Nobody agrees to what they asked for.
- **Silence ends by itself.** An alarm, a shelving or a rule that is off says who, why and until when wherever it is shown, and comes back at that time. Longer is agreed again. A change that nobody agrees to lapses after a day. What
  two people agree on in a setup, a process or a policy is how the site is from then on.
- **Who put it there takes it off.** Somebody else can, with a reason, and the message on Relay names the first person, so a page rule can tell them.
- **The list protects itself.** Taking a name off it, or giving somebody the role that agrees, waits too.

## Consequences

- A site that lists something needs two people who may agree, or what is listed can't be turned off at all.
- An alarm is listed twice, in Sigint for turning it off and in Dispatch for shelving it. Neither piece can read the other's list, and each has to work alone.
- Onboarding can end with a piece that goes by its old setup until somebody agrees, and says so.
- Someone who can edit the node's own files, or its stores, isn't stopped. Helm's audit log and each piece's history show what came through a door.
- It doesn't replace a site's lockout and tagout, or its management of change.

## Alternatives

- **One list and one queue, in Conn or Helm.** Conn owns nothing, so whoever calls Sigint directly would go around it. Helm is about equipment, and Sigint would need it to be up.
- **A warning instead of a wait.** It is easier to live with, and one tired person can still turn off the alarm that matters.
- **On for every site.** It would lock one person out of their own house.
- **Only an end time.** It stops what is forgotten, and not what is wrong from the first minute.
