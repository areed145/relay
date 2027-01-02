# Ops OS architecture

**Ops OS** is a small operating system for running operations: a **decision system** that sits above a control
layer and helps people sense, understand, decide, act and learn. The same code serves two houses and an oil and gas
operations center, and the same shape fits mission control and an airport or airline operations center, because only
configuration changes. It has nine pieces, and each one owns exactly one question. A new capability goes in the
first piece whose question it answers.

The [product page](https://areed145.github.io/ops-os/) shows it at work: a replayed upset, screens of every piece, diagrams,
and what it promises with how true each promise is today.

| Piece | Owns | Loop stage | Owns nothing about | Docs |
|---|---|---|---|---|
| **Lattice** (identity) | What things exist, which records are the same thing, and how they connect | Knowledge | What things do over time | [Lattice](https://areed145.github.io/lattice/) |
| **Relay** (messages) | How the pieces, and what they listen to, reach each other: events on NATS, requests over HTTP | Sense | What is said, or what anyone does about it | [Relay](index.md) |
| **Sigint** (behavior) | What's normal, what changed, why, and what comes next | Understand | What things are, or what anyone does about it | [Sigint](https://areed145.github.io/sigint/) |
| **Dispatch** (work) | Who does what about it, and by when | Decide, and act through people | What things are or how they behave | [Dispatch](https://areed145.github.io/dispatch/) |
| **Helm** (control) | Changing the world safely: approvals, interlocks, limits and a record of every command | Act on equipment | Deciding to change it | [Helm](https://areed145.github.io/helm/) |
| **Seer** (reasoning) | Reasoning over the other pieces, the calculations it needs, and memory of lessons | Advise and learn | Any state the other pieces own | [Seer](https://areed145.github.io/seer/) |
| **Dossier** (documents) | What documents and other systems say, and where they say it | Knowledge | Whether it is true, which thing is meant, or what to do about it | [Dossier](https://areed145.github.io/dossier/) |
| **Badge** (identity of who acts) | Who is acting: every person, agent and service, and how each proves it | Knowledge | What they may do, or what work they are given | [Decision 32](explanation/decisions/0032-badge-says-who-is-acting.md) |
| **Conn** (console) | One screen over all of it | The person's window on every stage | Any data of its own | [Conn](https://areed145.github.io/conn/) |

Three more layers are adopted, not built. The **control layer** (Home Assistant at home; the DCS, PLCs and safety
systems at a plant; the certified ground or air traffic system in mission control or a tower) owns reflexes, safety
and the operating mode. The **time series store** (PI and ADX at work, InfluxDB or TimescaleDB at home) owns what was
measured and when. **Sign-in** (Microsoft at work, Pocket ID at home, both OpenID Connect) owns who someone is, person or
agent, and what they may touch.

[Lessons](ops-os/lessons.md) has the operations centers, standards and products this design draws on, and
[Components](ops-os/components.md) has what each piece changes to fit it.

## Layers

```mermaid
flowchart TB
  subgraph PEOPLE[People and agents]
    P[Person on watch] --- A[Agents, as themselves]
  end
  subgraph OPS[Ops OS: the decision layer]
    CONN[Conn: one screen]
    LAT[Lattice] --- SIG[Sigint] --- DIS[Dispatch] --- HELM[Helm] --- SEER[Seer] --- DOS[Dossier] --- BAD[Badge]
    R{{Relay}}
  end
  subgraph CTRL[Control layer: reflexes, safety, the operating mode]
    HA[Home Assistant] --- DCS[DCS, PLCs, safety systems] --- GS[Certified ground or ATC systems]
  end
  TS[(Historian)]
  PEOPLE <--> CONN
  CTRL -- state, readings, liveness --> R
  CTRL -- readings --> TS --> SIG
  HELM -- approved, confirmed commands --> CTRL
```

Ops OS never sits in a fast control loop and never replaces a safety system, a certified flight or air traffic
system, or management of change. Anything that must work with the network down stays in the control layer. Losing
Ops OS loses help, never safety. In mission control and a tower, Helm stays out of the commanding path and Ops OS
serves the operations center around it.

## The loop

```mermaid
flowchart LR
  S["Sense<br/>Relay"] --> U["Understand<br/>Sigint"] --> D["Decide<br/>Dispatch and a person<br/>Seer proposes"] --> A["Act<br/>Helm, or a Dispatch task"] --> L["Learn<br/>Seer, Sigint, Dispatch"]
  L -- lessons, tuned alarms, playbooks --> S
  K[("Knowledge<br/>Lattice")] -.- S & U & D & A & L
```

The loop is MAPE-K (monitor, analyze, plan, execute over shared knowledge) with a person in the decide step and
learn made explicit. Sense follows Sparkplug and OPC UA (liveness and quality on every value). Understand follows
Endsley's situation awareness (what is happening, what it means, what happens next) and ISA-18.2 (every alarm has a
response). Decide follows the decision ladder: playbooks and flight rules are the shortcuts experts take, written
down, and a decision that wasn't pre-made is recorded. Act is confirmed, like an air traffic readback. Learn runs on
every case, not only the bad ones.

## The shared model: nouns and verbs

Ops OS has an ontology the way Palantir Foundry and Cognite do, but it is federated: each piece owns its part, and
Lattice ids join them.

| | What | Owner |
|---|---|---|
| **Nouns** | Entities, their kinds, interfaces (`lockable`, `pump`) and relationships; positions and installed equipment | Lattice |
| **Live properties** | Latest state as components, each with its source, time, quality and expiry; liveness of each source; the operating mode | Relay, from the control layer |
| **History** | Readings | The historian |
| **Judgments** | Alerts, each tied to an alarm record (cause, consequence, response, time to respond, priority) | Sigint |
| **Work** | Cases with status, severity and intent; tasks in one status vocabulary; decisions, playbooks, on-call and shifts, handovers, deferrals, briefs | Dispatch |
| **Verbs on people's work** | Claim, accept, decline, merge, shelve, defer, hand over, decide | Dispatch, as typed verbs |
| **Verbs on the world** | Actions per interface (`lockable.lock`), with typed parameters, preconditions and the effect to confirm; holds | Helm's action catalog |
| **Advice** | Hypotheses, answers and proposed actions, with evidence | Seer |
| **Memory** | Lessons, and what is known about each thing | Seer |
| **Documents** | What drawings, procedures and other systems' tables say, each with its place | Dossier, with the names matched in Lattice |

An interface is how a piece works with a kind of thing it has never seen. A namespace's ontology in Lattice declares it: the
signals a thing has and the verbs it takes. Its kinds say which they have, and which reading gives each signal. At the houses
everything with the domain `lock` is `lockable`; in the field a well is `gas_lifted`, and its casing pressure is the tag that is part
of it. `GET /api/ns/<ns>/entities?interface=lockable` lists them, and `GET /api/ns/<ns>/interfaces` says what lacks a signal.
Helm's action catalog goes by them, where a site's config has one; Sigint and Conn don't yet.

A place in the process and the equipment that fills it are two entities: a position, such as P-101, and the pump installed there now.
Alarms, readings and commands should be about the position, so they go on when the pump is swapped. An ontology says with `history: true` that
installations are kept. When a source's next full load has another pump there and no longer has the first, Lattice ends the first installation and keeps it, so both
the position and each pump can say what was where, and when. Lattice's example for an industrial site has ISA-95's levels and ISO
14224's equipment. The pieces don't follow equipment to its next position by themselves yet: a lesson or a case names what it is about.

Conn shows where things are with what they last said: it reads each hierarchy from Lattice (`GET
/api/ns/<ns>/hierarchies/<name>/tree`) and the last values from Relay (`GET /api/state`), and joins them by Lattice id. Lattice still has no
readings, Relay still doesn't know what is in which room, and Conn keeps neither.

**Everything that a person can see and tap in Conn is a thing in Lattice,** with a kind and a place in a hierarchy. So it has one page, its
cases, alarms, holds and documents hang on it, and it is the same thing on the map, in a list and on a drawing. A site's register therefore
has its pipelines, leases and taxiways as well as its machines, and a map file names them, so that Dossier matches each shape. What a
document names and Lattice doesn't have is still only Dossier's, and Conn draws such a shape as no thing in Lattice. It is to be offered for
adding, which a person then does ([#830](https://github.com/areed145/relay/issues/830)).

Conn draws a map of each site: where things are from Lattice (`GET /api/ns/<ns>/map`, GeoJSON in longitude and latitude), the open cases with their next step from Dispatch, what is
alarming from Sigint's alerts on Relay, and what waits for a yes or is on hold from Helm. Dossier reads map files,
GeoJSON and shapefiles, and serves what in them matches nothing, such as a road that nobody has added ([#586](https://github.com/areed145/relay/issues/586)). A background from a map service shows that
service which area is looked at, so Conn asks one only for the projects its config names, and for none by default.

What is coming in the next hours is on one page of Conn's ([decision 30](explanation/decisions/0030-relay-carries-what-is-expected.md)): what a source outside expects from
Relay's last values, and the next change of shift, what is shelved or put off, the check-ins and the person's reminders from Dispatch.

Conn's page for one thing puts together what every piece has on it, the way an object view does in Foundry. Each piece offers that as cards in one shape
(`GET /api/cards?entity=<id>`, [cards](reference/cards.md)), which Conn puts in order without knowing what is on them
([decision 39](explanation/decisions/0039-a-piece-offers-cards.md)). Lattice and Dispatch have some; the rest of the page is still written in Conn. Every verb, for a
person or an agent, is typed: named parameters, who may, the checks that must pass, its side effects and a log entry
on its owner. Agents use the same verbs under their own identity and a scope no wider than the person they work for.

## How the pieces fit

```mermaid
flowchart TB
  TS[(Time series<br/>PI, ADX, InfluxDB)] -- readings --> SIG
  HA[Home Assistant, MQTT,<br/>OPC UA, webhooks] -- bridges: state, quality, liveness --> R
  subgraph R[Relay: one envelope, subjects, schemas, sites, last values]
    direction LR
    BUS{{NATS JetStream}}
  end
  LAT[Lattice<br/>identity] -- merges, review items --> R
  SIG[Sigint<br/>behavior] -- alerts --> R
  R -- events start cases --> DIS[Dispatch<br/>work]
  DIS -- cases, tasks, decisions, handovers --> R
  DIS -- triage labels --> SIG
  DIS -- investigate --> SEER[Seer<br/>reasoning]
  SEER -- proposed actions --> CONN
  DIS -- requested change, who follows it now --> HELM[Helm<br/>control]
  HELM -- approved command --> EQ[Control layer<br/>through adapters]
  HELM -- commands, confirmations, holds --> R
  SEER -- answers, hypotheses --> R
  R -- updates, pages --> NOTIFY[Phones, Teams, email]
  CONN[Conn<br/>one screen] -. reads every API .-> LAT & SIG & DIS & HELM & SEER & R
  DOS[Dossier<br/>documents] -- names to match, accepted connections, key facts --> LAT
  DOS -- what a document says --> SEER
  DOS -- limits in documents --> SIG
  DOS -- what was read, what waits --> R
  BAD[Badge<br/>who is acting] -- who is at a practice site, who is off --> DIS
  BAD -- who came, left or was switched off --> R
  LAT -. entity ids .- SIG & DIS & HELM & SEER
  LAT -- what a failure reaches --> SIG & DIS & SEER
  LAT -- a target's site, its Home Assistant entity --> HELM
```

The pieces connect through Relay ([decision 27](explanation/decisions/0027-events-on-nats-requests-over-http.md)). What happened goes on NATS, once, for whoever
cares. A question, or something asked of one piece, goes straight to that piece over HTTP, or MCP for an agent, and it answers, refuses or isn't heard. One piece asks
another directly, not through Relay's own program. Conn and agents sit on top and use every piece. Only Helm's adapters touch equipment.

A new site [joins with a code and a person's yes](how-to/add-a-site.md): its machine asks the hub's Relay, a person there says yes, and the hub's installer lets it in
([decision 41](explanation/decisions/0041-a-site-joins-with-a-code.md)).

Conn is the front door: it asks every piece's `/healthz` and lists them with a link to each one's console, and `0` in any
console goes to another ([decision 9](explanation/decisions/0009-one-key-to-another-piece.md)).

Helm asks Lattice which site a command's target is at, and, for an adapter with a `site`, which Home Assistant entity it
is. It refuses when Lattice doesn't answer or the answer isn't one thing, and fails a command whose entity changed after
it was asked for.

Conn asks Helm what a person can ask of one thing, `GET /actions`, and forwards what they ask for as `POST /commands`
([#33](https://github.com/areed145/relay/issues/33)). Helm decides whether it runs, waits or is refused. On a device its policy lists,
the person's own approval is enough ([Helm's decision 1](https://areed145.github.io/helm/explanation/decisions/0001-own-approval/)).
While a command waits, Helm says what it is checked for and why whoever looks couldn't approve it, and Conn shows that beside the
equipment's latest readings from Sigint and the title of its case from Dispatch.

Where a site's gateway has Badge's door, people sign in there once for the pieces' own pages: Relay's, Sigint's, Dispatch's, Helm's and Badge's so far. The gateway asks the door about each request and passes the person's own token on, and
the piece checks it with the provider ([decision 42](explanation/decisions/0042-one-sign-in-at-the-front-door.md)).

Where people sign in, Conn asks Helm and Dispatch with the person's own sign-in, and they check it with the provider. Somebody made up for an
exercise has a token of their own at Conn and at those two instead, and Dispatch and Helm refuse them anything outside exercises.
Seer asks each with a token of its own. See [Who is asking](explanation/decisions/0006-who-is-asking.md).

A person can practice at a made-up site from Conn ([decision 36](explanation/decisions/0036-a-seat-in-an-exercise-is-being-on-call.md)). Conn asks the site's simulator, which is no piece of
Ops OS, to hold an upset (`POST /practice` at its door, with a key of its own), puts the person on call for a made-up role in Dispatch with their own sign-in, and then lets it
begin. Dispatch rings a real person for an exercise only while they have put themselves on call for it. The simulator keeps the answer key and tells it at the end.

One alarm can be saved without sending the whole site: Sigint takes what it watches and means, and Dispatch who hears about
it. Conn has a form for it on the phone: it lists the things from Lattice, what each one measures from Sigint and who can hear
from Dispatch, tries the alarm on the past through Sigint, and forwards the two saves to their owners. See [An alarm made on a screen](explanation/decisions/0011-an-alarm-on-its-own.md).

Conn's terminal console charts readings too. Sigint gives the past of each with the limits its alarms have (`GET /ops/history`), and which
ones a person picked stays in their browser ([decision 16](explanation/decisions/0016-a-browser-keeps-the-layout.md)).
A panel can be about a thing in Lattice, such as a room or a well. Sigint walks Lattice for what is in it and answers with each reading,
what watches it, the alert open about it and whether it stands out (`GET /ops/things`). Conn lists them and charts one.

A site's own views are drawn by a Grafana that Conn starts beside it ([decision 33](explanation/decisions/0033-conn-has-a-grafana-of-its-own.md)). It is at `/charts/` of Conn's
address, and its views ask Conn's API for what they show, so nothing else reads a piece.

A case can show a still from the nearest camera ([decision 37](explanation/decisions/0037-a-picture-stays-with-whoever-has-the-camera.md)). Lattice says what each camera sees, and
Conn asks whoever has the camera, such as Home Assistant or a recorder, for the picture. Only cameras that Conn's config lists are asked, and nothing in Ops OS keeps a picture.

It explains an alert the same way. Sigint walks Lattice from the thing in alarm, picks the readings around it that moved, says which
moved first (`GET /ops/events/<id>/story`), and Conn draws them on one time axis. That is an order in time, not a cause.

Everything else that can page a person or open a case shows on the same page in Conn, so nobody is told something they can't
find. Sigint lists the alarms a site came with (`GET /ops/site-alarms`), and Dispatch its page rules and triggers
(`GET /api/standing-rules`), such as "a door opened". Conn forwards a person's change to the owner, which keeps it beside the
site's setup and lays it over: sending the setup again leaves the change, and restoring takes it away. An agent can't make one.
Dispatch says so on Relay (`work.<site>.rule.*`). A monitor that Sigint finds by itself, and what another system sends without Ops OS, aren't
listed.

Whether the alarms are any good is counted by each owner: how many there are and whether they come in floods by Sigint
(`GET /ops/measures`), what people did about them by Dispatch and how the commands went by Helm (both `GET /api/measures`). Conn puts them
beside the targets in its own config, which come from the [alarm philosophy](ops-os/alarm-philosophy.md).

A sentence can become such an alarm too. Conn sends it to Seer (`POST /drafts/alarm`), Seer looks up what it is about in Lattice and
Sigint and, when it finds a reading to watch, keeps a draft in Sigint as `agent:seer`. Conn opens it in its form. Sigint refuses an agent anything but a
draft, so a person turns it on.

An alarm can join conditions on several things in Lattice, such as "the front door is open and it is freezing outside". Sigint
judges them, and its alert is about one of the things and lists every condition with whether it was met.

How a case is worked can be changed the same way. Conn draws a Dispatch process on the phone with a form for each step, and
Dispatch keeps the change: a draft first, then on for the next case, while open cases keep their steps.

A sentence can become such a change too. Conn sends it to Seer (`POST /drafts/process`), Seer reads the steps and who can do one from
Dispatch, and keeps the change there as `agent:seer`. Dispatch refuses an agent anything but a draft, and a draft in place of a
person's, so a person turns it on.

Seer hears Dispatch's events on Relay (`work.<site>.task.*`, `work.<site>.case.*` and `work.<site>.retrospective.*`) and only then asks
Dispatch what there is to do. It also asks every five minutes, in case it missed one. While it has no Relay it asks every 15 seconds
([seer#94](https://github.com/areed145/seer/issues/94)).

Seer looks into each case as it opens. It asks Dispatch for new cases (`GET /cases`) and reads what could explain one: commands from Helm
(`GET /commands`), mode changes, changed settings and last values from Relay (`GET /api/messages`, `/api/modes`, `/api/state`), what the
case depends on from Lattice, and other cases from Dispatch. It keeps what it found, posts each possible cause on Relay, and Conn shows it on
the case from `GET /investigations`. It changes nothing.

At a shift change Dispatch asks Helm which commands wait on the person leaving, and asks it to reassign them once the next
person has accepted. See [A handover is an offer](explanation/decisions/0007-a-handover-is-an-offer.md).

A step of a case can ask Helm for a command (`POST /commands`, as `service:dispatch`, with the step's id as the `key`) and wait for it
([#225](https://github.com/areed145/relay/issues/225)). Dispatch looks at it with `GET /commands/{id}` until Helm saw it take effect, and then
the case goes on. When it is refused, or never seen to work, the case goes to the step for that and says why. When the case ends first,
Dispatch withdraws it with `POST /commands/{id}/cancel`. Helm's policy alone says who approves. See
[Dispatch's decision 3](https://areed145.github.io/dispatch/explanation/decisions/0003-a-step-asks-helm-once/).

## One alert, end to end

1. **Relay** carries the furnace's state and readings from Home Assistant, with quality, and knows the bridge is
   alive. The house is in `away` mode.
2. **Sigint** sees the furnace short-cycling. Its alarm record says: consequence, no heat; response, check the
   filter and the flame sensor; respond within 2 hours; priority normal in `away`. It publishes
   `sigint.<site>.alert.opened` with the furnace's Lattice id and the time until the house falls below 10 °C.
3. **Dispatch** opens a case in triage, sets its impact from Lattice (the furnace heats the whole house), and pages
   whoever is on call: it reads the rota, writes the page, and Relay's notify bridge delivers it, the way each person
   chose in Conn. With no answer, the
   page climbs to the next level. The person accepts it from their phone; time to accept starts there.
4. **Seer** starts investigating as the case opens: recent commands, mode changes, past cases on this furnace and its
   linked manual. It posts hypotheses marked validated or not, each with evidence, and proposes the playbook's next
   step as a typed action.
5. The person **decides**. Dispatch records the decision, its evidence and the playbook rule. If the fix is a
   thermostat setback to protect the pipes, it is a **Helm** request: policy, limits, interlocks, a preview, a
   person's approval, then the adapter. Helm watches Relay until the thermostat shows the new setpoint and marks the
   command confirmed. Anyone on watch can call a hold.
6. **Conn** shows all of it on one phone screen, with the case's timeline built from every event that shares its
   `correlation`. Status updates go to the household on the severity's cadence.
7. When Sigint publishes `sigint.<site>.alert.closed`, the case closes. A person can close it sooner, and an alarm that is still on
   an hour later opens a case again. If it was a big one, Dispatch asks whoever worked it to
   look back: it has written what happened from the case itself, and the person adds the lesson, why, and what is left to
   do, which becomes cases of its own. Seer remembers the lesson, and Conn shows it on the next case like it. A declined triage would
   instead have told Sigint the alarm was false. A monitoring status before the close, and a model that drafts the look back,
   are planned.

A field has more than one person to ring. A trigger in Dispatch can name `areas`: places in Lattice, such as a pumper's route, and the
role that has each. Dispatch asks Lattice for the path above the thing the alarm is about (`GET /api/ns/<ns>/hierarchies/<name>/path`),
and the case goes to the role of the nearest one. An alarm in no area, or that Lattice doesn't answer for, goes where its process says
([decision 18](explanation/decisions/0018-an-alarm-goes-to-its-area.md)).

A site can keep who is out at a place ([#577](https://github.com/areed145/relay/issues/577)). People say it themselves, or somebody who hears them does: no phone or badge
is followed. Dispatch reminds whoever is due to check in, and one that is missed opens a case that pages somebody other than them. A case says who said that they
are where it is, or at something it affects, and why there may be others. It is off until a site's setup turns it on. See
[Dispatch's decision 7](https://areed145.github.io/dispatch/explanation/decisions/0007-where-people-are-is-what-they-say/).

A page about an event can name the thing it is about: `{thing}` in Dispatch's page rules is what Lattice calls it, so the control room reads
"compressor.start on northfield/GLC-B".

## One failure, one case

A compressor trips and every well it feeds alarms. Lattice's ontology marks the relations a failure travels along
(`impact: upstream` on `lift_gas_from` and `powered_by`), and four pieces read them from `GET
/api/ns/<ns>/entities/<id>/impact`, or from what the piece before them made of it:

| Piece | Reads | Does |
|---|---|---|
| Sigint | Lattice: what is upstream of each asset | Marks an alert that opens while something upstream is alerting: `consequence_of`, `root_entity` and `root_correlation` name the first alert in the chain. One alarm seen two ways, by a limit and by the site's control system, is `same_as` the first. An alert carries its `loss` when its record says what is lost while it stands. It still publishes every alert. |
| Dispatch | `root_entity` on the alert; Lattice: what is downstream of the case | With `group_by: data.root_entity`, puts the knock-on in its root's open case with no page of its own unless it is more urgent than the case, and lists what the case affects. One that is `same_as` another joins that one's case. With `settle`, one that comes just after that case closed opens a case only if it lasts. Adds up the `loss` of the case's open alerts |
| Dispatch | Sigint: `POST /ops/recovery`, for the things a case took down | Says on the case how many are back and which aren't, and keeps it open until all are, when the trigger says so ([decision 8](https://areed145.github.io/dispatch/explanation/decisions/0008-a-case-waits-until-things-are-back/)). While Sigint can't answer, the case waits |
| Seer | Lattice: both ways from the case's entities; Dispatch: which of those have an open case | Picks a lesson about something upstream only while that is failing too, and was by the time this case began |
| Seer | Dossier: `GET /api/facts` about a thing | Drafts what is known about it, and marks a statement as in doubt when a document no longer says what it said |
| Seer | Sigint: `GET /ops/history`, for the tags a [method](explanation/decisions/0025-seer-holds-the-methods.md) is given | Works out a decline, a remaining life or how far a machine is off its curve, when asked |
| Seer | Dispatch: the case's `loss`, the `estimates`, `worth` and `loses` of the decision it waits for, and which options are `unsafe` now | [Compares the options](explanation/decisions/0026-the-site-says-what-options-cost.md) by what each is expected to cost, whenever someone asks, and keeps nothing |
| Conn | Seer: `GET /cases/{id}/options` | Shows what each option would cost where a person decides. Without Seer it shows the site's estimates, with no totals |
| Conn | Seer: `GET /methods`, `POST /methods/{name}`; Sigint: `GET /ops/history` | Lets a person run a method from the phone. Conn reads the readings with the person's own access and hands them to Seer, so Seer needs no Sigint token for it |
| Sigint | Dossier: `GET /api/limits` | Shows each limit that a document gives beside its own, at `GET /ops/document-limits`. A person takes it or turns it down, on the phone in Conn; a document never sets an alarm by itself |
| Conn | Dossier: `GET /api/facts` about a thing, and a page as a picture | Shows what documents say on the page of a thing and of a case, and the thing marked on its drawing |
| Conn | Dispatch: the case's `alerts`, `impact` and `loss`; Seer: the case's answers | Draws the knock-ons as one block and one line of the timeline, with the first line of the answer. Lists cases by priority, and those of one priority by [what they are losing](explanation/decisions/0021-what-is-lost-orders-one-priority.md) |

A control system's own alarm takes the same path, as a tag that is true while it stands: Relay reads it, the historian keeps it, and Sigint makes the
alert ([decision 20](explanation/decisions/0020-a-control-systems-alarm-is-a-reading.md)).

Why it is split this way, and what it can't tell, is in
[One failure is one case](explanation/decisions/0002-one-failure-one-case.md).

## The rules that keep them separate

1. **Contracts, not imports.** The pieces connect through Relay, with events on NATS and requests over HTTP, never by importing each other's code. The only
   shared code is Relay's client: `relay.client`, `relay.envelope`, `relay.registry` and `relay.subjects`.
2. **Lattice ids are the only shared keys.** A message, an alert, a case, a command and a lesson all point at the
   same entity id.
3. **Every piece runs alone.** Each has a local mode with an embedded store and a `demo` command.
4. **Optional neighbors.** A piece works without the others and gets better with them. Sigint without Dispatch
   still writes alerts; with it, alerts become cases. Conn with a neighbor missing empties only that neighbor's
   panels.
5. **One guiding sentence and a scope page** in each repo, with the same "first yes decides" test.
6. **No domain in code.** Sites, kinds, ontologies, interfaces, alarm records, playbooks, processes, policies and
   panels are configuration.
7. **Plug-ins at the edges.** Bridges, connectors, sinks, triggers, process types, adapters, interlocks, providers
   and panels are plug-ins under entry-point groups, so a deployment adds what it needs without forking the core.
8. **Same look, same ops.** Each piece ships docs and a console in the shared style, a container image, health
   checks, an HTTP API and an MCP server for agents.
9. **Above the control layer.** Reflexes and safety stay below; Ops OS supervises, decides with people, and asks.
10. **Typed verbs only.** Every change a person or an agent makes is a declared verb on its owner, checked and logged.
11. **One status vocabulary for all work.** A task to a person and a command to a machine report the same way:
    acknowledged, will comply, executing, done or not done.
12. **Advice is labeled, autonomy is earned.** Seer proposes with evidence; a person, or a rule a person wrote,
    decides. A decision type runs without review only after a track record, and loses that on one overrule.
13. **Done means confirmed.** A command is done when the world shows it took; a case is done when its review is.
14. **A protection takes two people to weaken, where a site says so.** The owner of the setting holds the change until somebody else agrees, and an alarm or a rule that is off comes back by
    itself ([decision 40](explanation/decisions/0040-two-people-to-weaken-a-protection.md)). A house leaves it off.
15. **Nobody starts equipment again alone, where a site says so.** After a trip, a power cut or work on it, a start takes a reason and a second person, and both say what they
    checked. It waits for every person's own hold, on the equipment or on what it feeds, and somebody else's comes off only with two people. An agent is never one of them
    ([Helm's decision 6](https://areed145.github.io/helm/explanation/decisions/0006-starting-equipment-again/)). It doesn't replace the locks and tags on the equipment itself, and a house leaves it off.

## On the wire

Every message carries the same [envelope](explanation/envelope.md): `id`, `source`, `kind`, `schema`, `time`,
`entities` (Lattice ids), `correlation` and `data`. It follows the shape of CloudEvents. `time` is the source's
time and `sent` is Relay's, so hosts keep time with NTP.

Subjects are `<domain>.<site>.<kind>.<event>` ([Subjects](explanation/subjects.md)):

| Piece | Publishes | Status |
|---|---|---|
| Lattice | `lattice.<site>.entity.*` (minted, merged, split, retired), `lattice.<site>.review.*`, with the namespace in the payload | Built ([#9](https://github.com/areed145/relay/issues/9)): published from Lattice's event tables through Relay's HTTP API. The subject carries Relay's site, not the namespace, because a subject's second token must be a known site. Two pieces act on a thing that is retired, or back ([#381](https://github.com/areed145/relay/issues/381)): Sigint reads its assets again within seconds and closes the alerts of what is gone with `reason: retired`, and Dispatch says on every case about it who retired it and why, and leaves closing the case to a person. |
| Sigint | `sigint.<site>.alert.opened`, `.updated`, `.closed`, with the alarm record (class, priority, response), the reading past a limit, which Dispatch's page repeats, on a knock-on, the alert that caused it, and the `site` it is about, since one Sigint may watch several | Built ([#10](https://github.com/areed145/relay/issues/10)): a `relay+nats://` sink through an outbox. Sigint reads `work.<site>.case.triaged` back as labels, at a leaf through its Relay's `from_hub` ([#109](https://github.com/areed145/relay/issues/109)). |
| Sigint | `sigint.<site>.alarm_change.*`: a change that would weaken an alarm its site lists waits for a second person. `sigint.<site>.alarm.weakened`, `.restored`: such an alarm is off or looser, who wanted it and until when, and it is back | Built ([#748](https://github.com/areed145/relay/issues/748)). Conn lists what waits from `GET /ops/waiting-changes`, and forwards a person's yes or no |
| Dispatch | `work.<site>.case.*` (including `case.triaged`: accepted, declined or merged, with the label for the source), `work.<site>.task.*`, `work.<site>.page.*`, `work.<site>.rota.*`, `work.<site>.handover.*`, `work.<site>.setup.*` | Built. Each that is about a case says its `site`, since one Dispatch may work several ([#559](https://github.com/areed145/relay/issues/559)) |
| Dispatch | `work.<site>.alarm.shelved`, `.returned` and `work.<site>.case.deferred`, `.resumed`: a person took an alarm out of service for a while, or put a repair off to a date, and it is back | Built ([#54](https://github.com/areed145/relay/issues/54), [#68](https://github.com/areed145/relay/issues/68)). Sigint is unchanged: it still opens and closes the alert, and Dispatch keeps what it hears until the time is up. Conn forwards a person's shelve and defer, and lists both. |
| Dispatch | `work.<site>.change.*`: shelving or putting off a listed alarm, or turning off a listed rule or process, waits for a second person, who is paged when the list names a `role` | Built ([#748](https://github.com/areed145/relay/issues/748)). Conn lists them from `GET /waiting-changes`, and forwards a person's yes or no |
| Dispatch | `work.<site>.note.written`, `.reminded`, `.done`: what a person noted on a case, a thing or their shift | Built ([#580](https://github.com/areed145/relay/issues/580)). Whoever has the note then is paged at its time. Conn writes and lists them |
| Dispatch | `work.<site>.visit.started`, `.checked_in`, `.missed`, `.ended`: who said that they are at a place, and whether they were heard from | Built ([#577](https://github.com/areed145/relay/issues/577)), and off until a site's setup has `visits`. Dispatch asks Lattice what a place and a case are both at. Conn forwards what a person says, and shows who is out and who is where a case is. |
| Dispatch | `work.<site>.decision.made`: what a person decided on a case, why, what else there was, what it rests on and whether it followed the playbook | Built ([#52](https://github.com/areed145/relay/issues/52)). Conn takes it from a person, and Seer reads past ones through Dispatch's `GET /decisions` when it looks into a case about the same thing. |
| Dispatch | `rpc.work.<site>.copy.read` and `rpc.work.<site>.answer.pass` (requests, never stored): the hub's Dispatch asks a site's for the cases that changed, and passes on an answer to one | Built ([#351](https://github.com/areed145/relay/issues/351)) |
| Dispatch | `work.<site>.retrospective.*`: a big case asked someone to look back (`asked`), what they learned (`written`), that there was nothing to learn (`skipped`), and a change to which cases are big (`rule_changed`) | Built ([#59](https://github.com/areed145/relay/issues/59)). Dispatch reads `control.<site>.command.unconfirmed` for it. Conn takes it from a person. Seer reads them through Dispatch's `GET /retrospectives` and keeps each lesson, and Conn shows what bears on a case from Seer's `GET /cases/{id}/lessons`. |
| Dispatch | `work.<site>.update.posted` | Planned ([#86](https://github.com/areed145/relay/issues/86)) |
| Helm | `control.<site>.command.*`, `control.<site>.hold.*` ([#69](https://github.com/areed145/relay/issues/69)), `control.<site>.setup.*` | Built; `command.confirmed` and `.unconfirmed` say whether it took effect ([#56](https://github.com/areed145/relay/issues/56)) |
| Helm | `control.<site>.setup_change.*`: a setup that would loosen a listed policy waits for a second person, and the old one holds | Built ([#748](https://github.com/areed145/relay/issues/748)). Conn lists them from `GET /waiting-changes`, and forwards a person's yes or no |
| Seer | `agents.<site>.*`, such as `agents.<site>.answer.given`, with the project it is about (`namespace`) | Built, with `hypothesis.posted`, a possible cause of a case with its evidence ([#67](https://github.com/areed145/relay/issues/67)); `proposal.*` planned ([#79](https://github.com/areed145/relay/issues/79)) |
| Dossier | `records.<site>.*`, such as `records.<site>.document.read` and `.connection.accepted`, with the site and project it is about | Built ([#587](https://github.com/areed145/relay/issues/587)) |
| Badge | `identity.<site>.actor.*` (added, changed, left, switched off or on) and `identity.<site>.site.*`, with the site and project it is about | Built ([#750](https://github.com/areed145/relay/issues/750)) for made-up people at practice sites, and for the real ones that Pocket ID sends ([#752](https://github.com/areed145/relay/issues/752)). Dispatch asks Badge over HTTP (`GET /api/actors`) and keeps a copy, so nothing waits on Badge. |
| Relay | `relay.<site>.source.online`, `relay.<site>.source.offline` (live), and last values in `GET /api/state` and `GET /api/sources` | Built ([#44](https://github.com/areed145/relay/issues/44), [#45](https://github.com/areed145/relay/issues/45), [#87](https://github.com/areed145/relay/issues/87)) |
| Relay | `rpc.relay.<hub>.reach.read` (a request, never stored): a site that delivers its own pages asks the hub how people chose to be reached | Built ([#354](https://github.com/areed145/relay/issues/354)) |
| Relay | `rpc.relay.<neighbor>.page.send` (a request, never stored): a site that works alone asks a neighbor to send a page that none of its own ways took | Built ([#88](https://github.com/areed145/relay/issues/88)) |
| Relay | `relay.<site>.site.heartbeat` from every node (live), with the project the site is part of (`namespace`, `exercise`), which the hub sorts its lists by; `relay.<hub>.site.quiet` and `.back` from the hub, stored there, when a site's heartbeats stop and return | Built ([#110](https://github.com/areed145/relay/issues/110)). A Dispatch trigger opens a case, Sigint marks the site's open alerts stale, Conn marks its open cases, and Helm's `site_reachable` interlock refuses commands to it. |
| Relay | `relay.<hub>.space.low` and `.ok` from the hub, stored there, when a site is running out of room for messages and has room again | Built ([#235](https://github.com/areed145/relay/issues/235)). A Dispatch trigger opens a case, and Conn shows Relay's `/healthz`. |
| Relay | `relay.<hub>.piece.stopped` and `.back` from the hub, stored there, when a piece of Ops OS stops working and works again | Built ([#37](https://github.com/areed145/relay/issues/37)). A Dispatch trigger opens a case. For Dispatch, NATS and the hub itself Relay pages without one, and Conn lists every watch and changes it through Relay's `/api/pieces`. |
| Relay | `relay.<hub>.mode.changed` from the hub, stored there, when a site's operating mode changes | Built ([#48](https://github.com/areed145/relay/issues/48)). |
| Relay | `relay.<hub>.entity_mode.changed` from the hub, stored there, when the operating mode of one thing changes, such as a well's. Sigint goes by it before the site's | Built ([#344](https://github.com/areed145/relay/issues/344)). |
| Conn | Nothing. It reads APIs and has no Relay connection. | Built |
| Bridges | `ha.<site>.state.changed` and the like, from Home Assistant, MQTT and webhooks; `scada.<site>.tag.changed` from a control system over OPC UA, read only; `tracks.<site>.scan.taken` from ADS-B receivers and radars, which Conn's map draws from the last values in `GET /api/state`; `outlook.<site>.report.issued` from a weather office, which Conn puts beside the next shift; out to InfluxDB (the home historian) and to people through Conn (web push), ntfy, Teams, email or Home Assistant | Built |

## Sites

Every site runs the whole loop and keeps running when cut off: the lake NUC and the other house at home, a node per
field site and an operations center at work. Sites link to a hub, and can link to
neighbors, so losing the hub or one link doesn't stop the rest: a neighbor sends a page that a site can't ([#88](https://github.com/areed145/relay/issues/88)). Another
site becomes the hub when a person [restores its backup there](how-to/rebuild-from-a-backup.md). Each site stays authoritative for its own
subjects and chooses which cross; under limited bandwidth, alerts, commands and pages go before readings. A site with
its own Dispatch works its own cases, link or no link, and pages its own people. The hub keeps copies and passes answers on
([decision 17](explanation/decisions/0017-a-site-owns-its-cases.md), [#89](https://github.com/areed145/relay/issues/89)). Plant networks send data up and out through a DMZ; anything that writes
back to equipment is a Helm command with its own approval, never an ordinary subscription. See
[Sites and streams](explanation/topology.md).

## Shared stack

Python, typed throughout; FastAPI for HTTP; FastMCP for agents; nats-py for Relay; Pydantic models per message
kind; Postgres, or SQLite for local runs. Relay's broker is NATS, written in Go, so heavy routing never runs in
Python.

[Conventions](conventions.md) has the rest: the stack, the UI, APIs, messages and operations every piece follows,
and where each piece differs today.

## Plan, roadmap and gaps

The plan for Ops OS as a whole lives beside this page:

- [Plan](ops-os/plan.md): what Ops OS is for, the releases it's built in, and the decisions already made.
- [Roadmap](ops-os/roadmap.md): the phases, where each piece stands, and the issues for each phase.
- [Components](ops-os/components.md): what each of the pieces changes, with its issues.
- [Gaps](ops-os/gaps.md): what the design doesn't cover yet, as seams between pieces and jobs no piece owns.
- [Lessons](ops-os/lessons.md): what operations centers, standards and decision platforms teach Ops OS.
- [At an oilfield](ops-os/oilfield.md): which concepts hold at a field, and which still assume a house.
- [Replacing Fuzer](ops-os/fuzer.md): where each of Fuzer's capabilities goes, and what it takes to retire it.

Each piece's docs have the same three pages under Project, for its own share of the work.

## Roadmap

One [milestone](https://github.com/areed145/relay/milestones) per phase in Relay's repo, with an issue for each
piece of work, labeled with the repo where it lands. The phases come together in six releases: a thin loop at home,
deciding well, the home on Ops OS, three projects, work, and Fuzer retired. See the [plan](ops-os/plan.md#releases) and the
[roadmap](ops-os/roadmap.md).

## Gaps

The first four gaps, about joining the pieces, are closed: at the lake house, an alert opens a case and pages a person,
on a phone since December 22, 2026 ([#62](https://github.com/areed145/relay/issues/62)). Helm switches lights there. Seer's part of
[one alert, end to end](#one-alert-end-to-end) waits for the key to its model. What is left is mostly shared sign-in and version
rules between pieces, and what proven operations centers and decision platforms do that Ops OS doesn't yet.
See [Gaps](ops-os/gaps.md).
