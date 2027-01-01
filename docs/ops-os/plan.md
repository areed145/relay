# Ops OS plan

## Goal

One small operating system of services for running operations, at home and at work. It is a **decision system that
sits above a control layer**: it helps people sense, understand, decide, act and learn, and leaves reflexes and
safety to the layer below (Home Assistant at home; the DCS, PLCs and safety systems at a plant). The same code serves
two houses and an oil and gas operations center, and the same shape fits mission control and an airport or airline
operations center, because only configuration changes. Seven pieces each own one question, and a new capability goes
in the first piece whose question it answers. See the [architecture](../ops-os.md) for the pieces and
[Lessons](lessons.md) for what proven operations centers taught the design.

**The loop.** Sense (Relay), understand (Sigint), decide (Dispatch and a person, with Seer advising), act (Helm for
equipment, Dispatch tasks for people) and learn (Seer, with Sigint and Dispatch), over shared knowledge (Lattice).
Conn is the person's window on every stage. This is MAPE-K with a person in the decide step and learn made explicit.

**Done at home when** a simulated day on a copy of the lake's setup, with weeks' worth of trouble in it, brings every
alarm to a page and a closed case ([#63](https://github.com/areed145/relay/issues/63)), and then three real days in a row at the lake
pass without a missed page ([#66](https://github.com/areed145/relay/issues/66)). Home Assistant keeps every reflex it has today
([Home on Ops OS](https://github.com/areed145/relay/milestone/9)). A review after 30 days at both houses runs in the
background and blocks nothing ([#267](https://github.com/areed145/relay/issues/267)). Along the way, the person on watch
handles an alert end to end from one screen: Sigint raises it, Dispatch opens a case, Seer suggests a cause and a fix,
Helm makes the change after a person approves it, and Conn shows all of it
([one alert, end to end](../ops-os.md#one-alert-end-to-end)).

**Done as one system for any operation when** a synthetic oilfield and a synthetic airport run beside the homes on the same pieces,
with something going wrong at each about once a week, and what that teaches makes Ops OS more general for all three
([Three projects, one Ops OS](projects.md)).

**Done at work when** the same flow runs in the operations center, with Ops OS doing what Fuzer did ([Replacing Fuzer](fuzer.md)) and Helm
writing to equipment only inside the approved network zones, behind the plant's own approval.

## The order it's built in

Home first, because it's safe to learn on; work once the seams have run for real. Each phase has a done-when test,
tracked as a [milestone](https://github.com/areed145/relay/milestones) in Relay's repo.

1. **Relay core.** Everything else talks through it.
2. **Lattice and Sigint on Relay.** The two pieces that already run on real data start publishing, so the alert flow
   has something to carry.
3. **Dispatch.** Alerts become cases and tasks.
4. **Ops OS replaces Fuzer.** What Fuzer does for Ocant, its offshore field, moves to the piece that owns it or to an oil and gas pack, and Fuzer is retired
   ([the plan](fuzer.md)). It is worked last, after 9, because the synthetic sites are where it is tested.
5. **Helm.** Changes to equipment, behind approvals.
6. **Seer.** Reasoning over the other pieces, and lessons.
7. **Conn.** One screen over all of it.
8. **Home on Ops OS.** A simulated day, then three real days at the lake. This is the test that the phases add up to a system.

9. **Three projects, one Ops OS.** A synthetic oilfield and airport beside the homes. The homes come first: neither runs there until nothing in
   it can reach a house, a phone or a device ([the plan](projects.md)).

**Shared foundations** run beside the phases: sign-in, paging, watching Ops OS itself, the home historian, systems
of record, a simulation site for drills, and an alarm philosophy with measures of the loop itself. Shared sign-in, paging and Helm's written safety line come before Helm writes anything at work.

Dispatch, Helm, Seer and Conn were built ahead of phase 2 as first cuts against stand-ins. Since phase 2, Dispatch, Seer and
Conn run at the lake house with Relay, Lattice and Sigint. See the [roadmap](roadmap.md#where-each-piece-stands) for where each stands.

## Releases

The phases are how the work is filed; the releases are the order it comes together, so that a whole loop runs early
and gets deeper, rather than seven pieces finishing one at a time. Each release has a done-when test at home.

| Release | Done when | Issues |
|---|---|---|
| **1. A thin loop at home** | The lake house's kitchen dropping below 60 °F pages the phone; the case is accepted in Conn, closes when the alert clears, and a decline would teach Sigint the alarm was false | [#8](https://github.com/areed145/relay/issues/8), [#44](https://github.com/areed145/relay/issues/44), [#45](https://github.com/areed145/relay/issues/45), [#38](https://github.com/areed145/relay/issues/38), [#9](https://github.com/areed145/relay/issues/9), [#46](https://github.com/areed145/relay/issues/46), [#78](https://github.com/areed145/relay/issues/78), [#47](https://github.com/areed145/relay/issues/47), [#10](https://github.com/areed145/relay/issues/10), [#11](https://github.com/areed145/relay/issues/11), [#12](https://github.com/areed145/relay/issues/12), [#13](https://github.com/areed145/relay/issues/13), [#15](https://github.com/areed145/relay/issues/15), [#84](https://github.com/areed145/relay/issues/84), [#62](https://github.com/areed145/relay/issues/62), [#61](https://github.com/areed145/relay/issues/61), [#34](https://github.com/areed145/relay/issues/34), [#87](https://github.com/areed145/relay/issues/87) |
| **2. Deciding well** | The first ten home alarms run with modes, on-call, playbooks, decisions, handovers, confirmed commands and Seer investigating each case | [#48](https://github.com/areed145/relay/issues/48), [#197](https://github.com/areed145/relay/issues/197), [#198](https://github.com/areed145/relay/issues/198), [#199](https://github.com/areed145/relay/issues/199), [#200](https://github.com/areed145/relay/issues/200), [#201](https://github.com/areed145/relay/issues/201), [#49](https://github.com/areed145/relay/issues/49), [#50](https://github.com/areed145/relay/issues/50), [#51](https://github.com/areed145/relay/issues/51), [#52](https://github.com/areed145/relay/issues/52), [#53](https://github.com/areed145/relay/issues/53), [#73](https://github.com/areed145/relay/issues/73), [#54](https://github.com/areed145/relay/issues/54), [#68](https://github.com/areed145/relay/issues/68), [#55](https://github.com/areed145/relay/issues/55), [#85](https://github.com/areed145/relay/issues/85), [#86](https://github.com/areed145/relay/issues/86), [#72](https://github.com/areed145/relay/issues/72), [#19](https://github.com/areed145/relay/issues/19), [#33](https://github.com/areed145/relay/issues/33), [#20](https://github.com/areed145/relay/issues/20), [#21](https://github.com/areed145/relay/issues/21), [#56](https://github.com/areed145/relay/issues/56), [#57](https://github.com/areed145/relay/issues/57), [#69](https://github.com/areed145/relay/issues/69), [#81](https://github.com/areed145/relay/issues/81), [#76](https://github.com/areed145/relay/issues/76), [#26](https://github.com/areed145/relay/issues/26), [#27](https://github.com/areed145/relay/issues/27), [#67](https://github.com/areed145/relay/issues/67), [#58](https://github.com/areed145/relay/issues/58), [#79](https://github.com/areed145/relay/issues/79), [#31](https://github.com/areed145/relay/issues/31), [#32](https://github.com/areed145/relay/issues/32), [#60](https://github.com/areed145/relay/issues/60), [#64](https://github.com/areed145/relay/issues/64), [#65](https://github.com/areed145/relay/issues/65), [#35](https://github.com/areed145/relay/issues/35), [#80](https://github.com/areed145/relay/issues/80), [#83](https://github.com/areed145/relay/issues/83), [#14](https://github.com/areed145/relay/issues/14), [#37](https://github.com/areed145/relay/issues/37), [#88](https://github.com/areed145/relay/issues/88), [#90](https://github.com/areed145/relay/issues/90), [#91](https://github.com/areed145/relay/issues/91), [#92](https://github.com/areed145/relay/issues/92), [#93](https://github.com/areed145/relay/issues/93) |
| **3. The home on Ops OS** | A simulated day and three real days at the lake, with every alarm reaching a page and a closed case | [#66](https://github.com/areed145/relay/issues/66), [#59](https://github.com/areed145/relay/issues/59), [#28](https://github.com/areed145/relay/issues/28), [#74](https://github.com/areed145/relay/issues/74), [#82](https://github.com/areed145/relay/issues/82), [#29](https://github.com/areed145/relay/issues/29), [#30](https://github.com/areed145/relay/issues/30), [#63](https://github.com/areed145/relay/issues/63), [#75](https://github.com/areed145/relay/issues/75), [#23](https://github.com/areed145/relay/issues/23), [#89](https://github.com/areed145/relay/issues/89) |
| **4. Three projects** | A house, an oilfield and an airport run on one set of pieces for four weeks, with an upset at each synthetic site every week and none of it reaching a house | [#450](https://github.com/areed145/relay/issues/450) and its sub-issues, [#460](https://github.com/areed145/relay/issues/460), [#461](https://github.com/areed145/relay/issues/461), [#462](https://github.com/areed145/relay/issues/462), [#463](https://github.com/areed145/relay/issues/463), [#464](https://github.com/areed145/relay/issues/464) |
| **5. Work** | The alert flow runs in the operations center, behind sign-in, paging, the safety line and the plant's approval | [#16](https://github.com/areed145/relay/issues/16), [#77](https://github.com/areed145/relay/issues/77), [#24](https://github.com/areed145/relay/issues/24), [#25](https://github.com/areed145/relay/issues/25), [#39](https://github.com/areed145/relay/issues/39), [#36](https://github.com/areed145/relay/issues/36), [#22](https://github.com/areed145/relay/issues/22), [#17](https://github.com/areed145/relay/issues/17) |
| **6. Fuzer retired** | Every kind of work Fuzer closes at Ocant, its made-up offshore field, closes on Ops OS | [#506](https://github.com/areed145/relay/issues/506) and its sub-issues, [#18](https://github.com/areed145/relay/issues/18) |

Release 1 is deliberately narrow: one alarm, one house, every piece touched once. It proves the seams before any
piece goes deep.

## Decisions already made

- **Names:** Lattice, Relay, Sigint, Dispatch, Helm, Seer, Conn. Together they're Ops OS.
- **Separate repos, contracts not imports.** The pieces connect through Relay: events on NATS, requests over HTTP. The only shared code is Relay's
  client: `relay.client`, `relay.envelope`, `relay.registry` and `relay.subjects`. Each piece runs on its own and
  gets better with neighbors.
- **Lattice ids are the only shared keys.**
- **One guiding sentence per piece,** shown under the logo on its docs home page, with a scope page that uses the
  "first yes decides" test.
- **Relay is NATS JetStream,** with an envelope in the CloudEvents shape, subjects as
  `<domain>.<site>.<kind>.<event>` and a schema registry. The hub is on the lake NUC with a leaf node at the other
  house, and it can move to the cloud later.
- **Shared stack:** typed Python 3.11+ (mypy strict, ruff), FastAPI, FastMCP, nats-py, Pydantic, and Postgres or
  SQLite. Plug-ins go under entry-point groups. Every change writes its event through an outbox in the same
  transaction.
- **Dispatch is designed fresh.** Fuzer's engine is a reference for requirements and tests, not code to copy.
- **Dispatch holds the plan of the work ahead, and Seer the skills**
  ([decision 34](../explanation/decisions/0034-dispatch-holds-the-plan.md), [decision 35](../explanation/decisions/0035-seer-holds-the-skills.md)).
- **Helm is safe by default:** refuse by default, the requester can't approve their own command except on a device
  the policy lists, agents can preview but never approve, and the audit log is hash-chained.
- **Docs:** MkDocs Material in the shared areed145 style, in the same [Diátaxis](https://diataxis.fr/) structure in
  every repo: Tutorials, How-to guides, Reference, Explanation, and Project (plan, roadmap and gaps).
- **Relay hosts the overall buildout:** this plan, the roadmap milestones and the cross-repo issues.
- **A decision system above the control layer.** Ops OS never sits in a fast control loop or replaces a safety
  system, a certified flight or air traffic system, or management of change. Reflexes that must work with the network
  down stay in the control layer. Losing Ops OS loses help, never safety.
- **An alarm needs a response** (ISA-18.2). Each alarm Sigint raises has a written cause, consequence, response, time
  to respond and priority; anything without a response is an alert or an event.
- **Advice is labeled as advice.** Seer recommends with its evidence; a person, or a rule a person wrote, decides.
- **An action is done when its effect is confirmed,** not when it is sent.
- **The operating mode lives in the control layer,** is changed through Helm and travels on Relay as state.
- **A federated ontology.** Lattice holds the nouns (entities, interfaces, relationships), Relay the live properties,
  Dispatch and Helm the verbs, Seer the advice. Conn assembles one entity from all of them. No piece becomes a
  platform that holds everything.
- **Every verb is typed,** for people and agents alike, and agents act under their own identity and a scope no wider
  than the person they work for.
- **Upsets follow incident.io's lifecycle:** triage (accept, decline, merge), statuses apart from severity, timestamps,
  and a post-incident flow before a case closes.
- **Sites are a mesh, and each runs the loop alone** when cut off, as Anduril's edge nodes and command posts do.
- **One status vocabulary for all work,** to people and machines alike: acknowledged, will comply, executing, done.
- **One set of pieces, several projects.** A project is a namespace in Lattice and its sites. Nothing crosses from one to another, and a need becomes
  part of a piece only when at least two projects have it.
- **Autonomy is earned per decision type,** from a track record of accepted proposals, and lost on one overrule.

## Each piece's plan

Each piece keeps its own plan, roadmap and gaps under Project in its docs:
[Lattice](https://areed145.github.io/lattice/project/plan/), [Relay](../project/plan.md),
[Sigint](https://areed145.github.io/sigint/project/plan/), [Dispatch](https://areed145.github.io/dispatch/project/plan/),
[Helm](https://areed145.github.io/helm/project/plan/), [Seer](https://areed145.github.io/seer/project/plan/) and
[Conn](https://areed145.github.io/conn/project/plan/).
