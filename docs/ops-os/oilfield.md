# At an oilfield

Ops OS runs at a house first. This page checks its concepts against an oilfield: which hold as they are, which still
assume a house, and what to build first. It isn't a plan to install it at one.

In short, **the loop holds, and since the first check so do most rules about place**. A failure that fans out to hundreds of wells is one case with
one page, and a person approves what changes equipment. A house is one place, with one on-call person, one mode and one set of
rules. A field is many places with their own, and each can now have them. Shared sign-in and working alone are the main things left.

## What was run

In December 2026, on one machine, against the main branch of all seven pieces:

- The [gas lift drill](https://github.com/areed145/relay/tree/main/drill/gas-lift): a compressor trips and 23 of 24 wells on it lose lift. It
  passes: 25 alarms in 51 minutes, one case, one page, a restart that a second person approves, and a well with a
  fault of its own kept apart.
- The same field with 600 wells: 602 alerts, one case, one page. Reading the whole trip took Sigint 51 seconds, and Conn's pages took about a tenth of a second or less.
- Two fields on one Helm, and an urgent alarm during a trip that somebody had already accepted.

Many field sites on one hub, slow radio links and real field devices weren't tested.

A synthetic shale gas field that goes on for weeks, with something going wrong in each, is in
[`sim/northfield`](https://github.com/areed145/relay/tree/main/sim/northfield).

## Concept by concept

| Concept | At a field | Verdict |
|---|---|---|
| **Things and relations** (Lattice) | The site's ontology names wells, units and headers, and says which way a failure travels | Holds |
| **One failure, one case** (Sigint, Dispatch) | A trip that takes down 600 wells is one case with one page | Holds. A knock-on more urgent than the case now rings. One as urgent, such as gas during an urgent trip, needs listing under `apart` ([#340](https://github.com/areed145/relay/issues/340)). A well may go low when its unit already runs again: with `settle`, it gets a case only if it stays low ([#542](https://github.com/areed145/relay/issues/542)) |
| **Silence is a signal** (Relay) | A quiet source or site is an event of its own, and its cases say there is no news | Holds |
| **Cases, triage, steps, handover** (Dispatch) | Accept, decline or merge; steps with time limits; a shift hands over and the next one accepts | Holds |
| **Advice** (Seer) | Cites the field's own lessons, and the lesson about trips only while something upstream is failing | Holds |
| **People approve** (Helm) | An agent asks and never approves; a restart [takes two people](https://areed145.github.io/helm/explanation/commands/#starting-equipment-again), who say what they checked, and waits for whoever works on it | Holds |
| **Who hears** (Dispatch) | A trigger's `areas` say which role has which route, by where things sit in Lattice. A well added to a route is covered, and someone hears when Lattice doesn't answer | Holds, since [#343](https://github.com/areed145/relay/issues/343) |
| **Rules and roles** (Helm) | A site's own setup in Helm holds its rules, and its roles decide only there | Holds, since [#342](https://github.com/areed145/relay/issues/342) |
| **Operating mode** (Relay, Sigint) | A well, a pad or the whole site can have one, and an alarm goes by the nearest. One well in workover is quiet while the rest run | Holds, since [#344](https://github.com/areed145/relay/issues/344) |
| **Stopping commands** (Helm) | A hold for work on a compressor covers its valves until the mechanic says they are clear. Someone else can only override it, and a page rule tells the mechanic. It isolates nothing, so the lock on the breaker stays | Holds, since [#345](https://github.com/areed145/relay/issues/345) |
| **Did it take effect** (Helm) | A policy says how far from what was asked a number may be. A choke asked for 40 % reads 39.8, and that counts | Holds, since [#348](https://github.com/areed145/relay/issues/348) |
| **What comes first** (Dispatch, Conn) | Four priorities, and among cases of one priority what each is losing now, in the field's own unit. The field writes the numbers down; nothing works them out from readings ([decision 21](../explanation/decisions/0021-what-is-lost-orders-one-priority.md)) | Holds, since [#350](https://github.com/areed145/relay/issues/350) |
| **Alarms from elsewhere** (Relay, Sigint, Dispatch) | A field's control system raises its own. Each comes in as a reading, and Sigint marks its knock-ons. One that both raise is one alarm, if its record says so ([decision 20](../explanation/decisions/0020-a-control-systems-alarm-is-a-reading.md)) | Holds for alarms that are tags, since [#347](https://github.com/areed145/relay/issues/347). Others are missing ([#412](https://github.com/areed145/relay/issues/412)) |
| **Readings** (Relay) | Relay reads a control system over OPC UA, with quality and the device's time, and catches up after a dropped link. It has read a simulated one only. Sparkplug B isn't built | Holds over OPC UA, since [#346](https://github.com/areed145/relay/issues/346). Sparkplug B is missing ([#377](https://github.com/areed145/relay/issues/377)) |
| **Sites that work alone** (all) | Relay buffers through a link drop. A site with its own Dispatch goes on with its cases and pages ([decision 17](../explanation/decisions/0017-a-site-owns-its-cases.md)). A cut-off field has no commands of its own yet | Built in part, and proven in the pad drill ([#89](https://github.com/areed145/relay/issues/89)) |
| **Who is asking** (all) | Shared sign-in isn't in every piece, though Conn, Helm, Dispatch and Sigint have it | Partly built ([#35](https://github.com/areed145/relay/issues/35)) |
| **Records elsewhere** (Dispatch) | Work orders belong in the maintenance system, such as SAP. No connector exists | Missing ([#39](https://github.com/areed145/relay/issues/39)) |

Scale is not what stands in the way of one field. What broke at 600 wells was two lists, and both are fixed: Conn showed only the newest 50
cases ([#341](https://github.com/areed145/relay/issues/341)), and a case that affects more than 500 things said 500, where it now says that
there are more ([#349](https://github.com/areed145/relay/issues/349)).

## The safety line

Shutdowns, trips and permissives stay in the field's own controllers and safety systems, which work without Ops OS. Helm
adds a check on top of them and never stands in for one: see [Helm's safety line](https://areed145.github.io/helm/explanation/safety/).

## What to build next

1. **Shared sign-in in every piece** ([#35](https://github.com/areed145/relay/issues/35)). Two houses need it too, and everything that sends commands rests on it.
2. **Sites that work alone** ([#89](https://github.com/areed145/relay/issues/89)).
3. **Trying the OPC UA bridge on a real server**, its alarms too.
