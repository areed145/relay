# Ops OS roadmap

The roadmap is a view of the backlog, never a separate list. Every piece of work is a GitHub issue: Ops OS work in
[Relay's repo](https://github.com/areed145/relay/issues), with one [milestone](https://github.com/areed145/relay/milestones)
per phase and a label for each repo where it lands, and work inside one piece in that piece's repo. Each issue has a
type (bug, gap, feature, or pattern for an epic) and a priority, and drill-found bugs go ahead of new features. How
issues are filed, triaged and closed is in the [conventions](../conventions.md#work-tracking).

The part of this page between the markers below is generated from the issues by `tools/backlog.py roadmap`, and the
docs build runs it, so the published page is never older than a day. To change the roadmap, change the issues.

<!-- backlog:start -->

*Generated from the issues on 2026-12-21 by `tools/backlog.py roadmap`. Change an issue, its labels or its milestone, not this part of the page; the docs build regenerates it.*

## Fix first

Open bugs and everything at priority P0 or P1, in all seven repos, highest first. Drill-found bugs go ahead of new features.

| Priority | Type | Issue | Lands in | Phase |
|---|---|---|---|---|
| P0 | bug | [#108](https://github.com/areed145/relay/issues/108) Dispatch: a close that beats its open after a backlog leaves the case open forever | dispatch | Drill fixes |
| P0 | bug | [#117](https://github.com/areed145/relay/issues/117) The shift-change drill fails on main: MW-04 never alarms | sigint, stack | Drill fixes |
| P1 | bug | [#99](https://github.com/areed145/relay/issues/99) A case with merged alerts stays open until they clear | dispatch | Drill fixes |
| P1 | bug | [#109](https://github.com/areed145/relay/issues/109) Sigint at a leaf site never hears triage | relay, sigint | Drill fixes |
| P1 | bug | [#111](https://github.com/areed145/relay/issues/111) Helm refuses an agent's approval under every policy | helm | Drill fixes |
| P1 | bug | [#113](https://github.com/areed145/relay/issues/113) Escalations and expired commands reach someone who can act | dispatch, helm, relay | Drill fixes |
| P1 | feature | [#35](https://github.com/areed145/relay/issues/35) Shared sign-in across the pieces | conn, dispatch, helm, relay, stack | Shared foundations |
| P1 | feature | [#49](https://github.com/areed145/relay/issues/49) On-call schedules and shifts | dispatch | Phase 3: Dispatch |
| P1 | feature | [#50](https://github.com/areed145/relay/issues/50) Shift handover | conn, dispatch | Phase 3: Dispatch |
| P1 | feature | [#72](https://github.com/areed145/relay/issues/72) Impact from Lattice relationships | dispatch, lattice | Phase 3: Dispatch |
| P1 | gap | [#98](https://github.com/areed145/relay/issues/98) Sigint marks consequential alarms from Lattice relationships | lattice, sigint | Drill fixes |
| P1 | gap | [#100](https://github.com/areed145/relay/issues/100) Pager: a work-site target and one page per flood | relay | Drill fixes |
| P1 | gap | [#110](https://github.com/areed145/relay/issues/110) The hub notices when a site goes quiet | relay | Drill fixes |
| P2 | bug | [#103](https://github.com/areed145/relay/issues/103) Conn forwards refusals unchanged and shows a cascade on the case page | conn | Drill fixes |

## Epics

One epic per fix pattern; the findings it fixes are its sub-issues, and it is done when they are.

| Priority | Epic | Sub-issues done | Phase |
|---|---|---|---|
| P0 | [#120](https://github.com/areed145/relay/issues/120) Epic: One ordered life per case | 0 of 2 | Drill fixes |
| P1 | [#119](https://github.com/areed145/relay/issues/119) Epic: Consequence chains | 0 of 4 | Drill fixes |
| P1 | [#121](https://github.com/areed145/relay/issues/121) Epic: Notification policy | 0 of 3 | Drill fixes |
| P1 | [#123](https://github.com/areed145/relay/issues/123) Epic: Approval authority | 0 of 3 | Drill fixes |
| P1 | [#124](https://github.com/areed145/relay/issues/124) Epic: Site liveness | 0 of 5 | Drill fixes |
| P1 | [#125](https://github.com/areed145/relay/issues/125) Epic: Time to respond from the alarm | 0 of 1 | Drill fixes |
| P2 | [#122](https://github.com/areed145/relay/issues/122) Epic: Handover | 0 of 2 | Drill fixes |
| P2 | [#126](https://github.com/areed145/relay/issues/126) Epic: Monitors from the asset model | 0 of 2 | Drill fixes |
| P2 | [#127](https://github.com/areed145/relay/issues/127) Epic: Onboarding through APIs | 0 of 1 | Drill fixes |

## Phases

| Phase | Done when | Issues closed |
|---|---|---|
| [Drill fixes](https://github.com/areed145/relay/milestone/10) | All five drills in relay/drill/ pass, with each finding they raised turned into a check | 1 of 25 |
| [Phase 1: Relay core](https://github.com/areed145/relay/milestone/1) | Home Assistant events from both houses reach the hub and survive a link drop | 0 of 5 |
| [Phase 2: Lattice and Sigint on Relay](https://github.com/areed145/relay/milestone/2) | A Sigint alert and a Lattice merge show in Relay's console with the right entity ids, and one alert runs end to end in the stack test | 0 of 12 |
| [Phase 3: Dispatch](https://github.com/areed145/relay/milestone/3) | A Sigint alert opens a triage case at home, and the case closes when the alert clears | 0 of 20 |
| [Phase 4: Fuzer onto the shared pieces](https://github.com/areed145/relay/milestone/4) | Fuzer's tests pass with its own workflow engine removed | 0 of 1 |
| [Phase 5: Helm](https://github.com/areed145/relay/milestone/5) | A light and a lock at the lake house change through Helm, the lock only after an approval | 0 of 12 |
| [Phase 6: Seer](https://github.com/areed145/relay/milestone/6) | Seer works a `diagnose` step on a real alert case at home, citing lessons | 0 of 13 |
| [Phase 7: Conn](https://github.com/areed145/relay/milestone/7) | The person on shift handles an alert, its case and a command from Conn at home | 0 of 5 |
| [Home on Ops OS](https://github.com/areed145/relay/milestone/9) | Both houses run on Ops OS for 30 days: every alarm has a written response, every page is acknowledged, every handover accepted, every command confirmed | 0 of 2 |
| [Shared foundations](https://github.com/areed145/relay/milestone/8) | Sign-in, paging, watching Ops OS, the home historian, systems of record, a simulation site and an alarm philosophy | 0 of 12 |

## Issues by phase

Open issues in Relay's repo, each phase highest priority first.

### Drill fixes

| Priority | Type | Issue | Lands in |
|---|---|---|---|
| P0 | bug | [#108](https://github.com/areed145/relay/issues/108) Dispatch: a close that beats its open after a backlog leaves the case open forever | dispatch |
| P0 | bug | [#117](https://github.com/areed145/relay/issues/117) The shift-change drill fails on main: MW-04 never alarms | sigint, stack |
| P0 | pattern | [#120](https://github.com/areed145/relay/issues/120) Epic: One ordered life per case | dispatch, relay |
| P1 | bug | [#99](https://github.com/areed145/relay/issues/99) A case with merged alerts stays open until they clear | dispatch |
| P1 | bug | [#109](https://github.com/areed145/relay/issues/109) Sigint at a leaf site never hears triage | relay, sigint |
| P1 | bug | [#111](https://github.com/areed145/relay/issues/111) Helm refuses an agent's approval under every policy | helm |
| P1 | bug | [#113](https://github.com/areed145/relay/issues/113) Escalations and expired commands reach someone who can act | dispatch, helm, relay |
| P1 | gap | [#98](https://github.com/areed145/relay/issues/98) Sigint marks consequential alarms from Lattice relationships | lattice, sigint |
| P1 | gap | [#100](https://github.com/areed145/relay/issues/100) Pager: a work-site target and one page per flood | relay |
| P1 | gap | [#110](https://github.com/areed145/relay/issues/110) The hub notices when a site goes quiet | relay |
| P1 | pattern | [#119](https://github.com/areed145/relay/issues/119) Epic: Consequence chains | conn, dispatch, lattice, seer, sigint |
| P1 | pattern | [#121](https://github.com/areed145/relay/issues/121) Epic: Notification policy | dispatch, relay |
| P1 | pattern | [#123](https://github.com/areed145/relay/issues/123) Epic: Approval authority | conn, helm, relay, seer, stack |
| P1 | pattern | [#124](https://github.com/areed145/relay/issues/124) Epic: Site liveness | dispatch, helm, relay, sigint |
| P1 | pattern | [#125](https://github.com/areed145/relay/issues/125) Epic: Time to respond from the alarm | dispatch, sigint |
| P2 | bug | [#103](https://github.com/areed145/relay/issues/103) Conn forwards refusals unchanged and shows a cascade on the case page | conn |
| P2 | gap | [#101](https://github.com/areed145/relay/issues/101) Sigint's Lattice assets for a work site: selectors, roles, defaults | sigint |
| P2 | gap | [#106](https://github.com/areed145/relay/issues/106) Generalize past the home: findings from the gas lift cascade drill | stack |
| P2 | gap | [#112](https://github.com/areed145/relay/issues/112) A case's time limits come from its alarm's time to respond | dispatch, sigint |
| P2 | gap | [#114](https://github.com/areed145/relay/issues/114) Sigint's Lattice assets can watch trends, not only limits | sigint |
| P2 | gap | [#115](https://github.com/areed145/relay/issues/115) Onboard a site through each piece's API | dispatch, helm, sigint |
| P2 | pattern | [#122](https://github.com/areed145/relay/issues/122) Epic: Handover | conn, dispatch, helm |
| P2 | pattern | [#126](https://github.com/areed145/relay/issues/126) Epic: Monitors from the asset model | sigint |
| P2 | pattern | [#127](https://github.com/areed145/relay/issues/127) Epic: Onboarding through APIs | dispatch, helm, lattice, relay, seer, sigint |

### Phase 1: Relay core

| Priority | Type | Issue | Lands in |
|---|---|---|---|
| P2 | feature | [#8](https://github.com/areed145/relay/issues/8) Run Relay at both houses | relay |
| P2 | feature | [#44](https://github.com/areed145/relay/issues/44) Source liveness and data quality on Relay | relay |
| P2 | feature | [#45](https://github.com/areed145/relay/issues/45) Last-value view of state on Relay | conn, helm, relay |
| P2 | feature | [#87](https://github.com/areed145/relay/issues/87) Live state as components with provenance and expiry | relay |
| P2 | feature | [#88](https://github.com/areed145/relay/issues/88) Relay as a mesh: no single hub | relay |

### Phase 2: Lattice and Sigint on Relay

| Priority | Type | Issue | Lands in |
|---|---|---|---|
| P2 | feature | [#9](https://github.com/areed145/relay/issues/9) Publish Lattice's events on Relay | lattice |
| P2 | feature | [#10](https://github.com/areed145/relay/issues/10) Publish Sigint's alerts on Relay | sigint |
| P2 | feature | [#11](https://github.com/areed145/relay/issues/11) Serve kind schemas from Relay's registry | relay |
| P2 | feature | [#12](https://github.com/areed145/relay/issues/12) Write the correlation rule and follow it | dispatch, helm, relay |
| P2 | feature | [#13](https://github.com/areed145/relay/issues/13) Stack repo with an end-to-end alert test | stack |
| P2 | feature | [#14](https://github.com/areed145/relay/issues/14) Version rules between pieces | relay |
| P2 | feature | [#46](https://github.com/areed145/relay/issues/46) Load Home Assistant's registry into Lattice | lattice, stack |
| P2 | feature | [#47](https://github.com/areed145/relay/issues/47) Rationalized alarms: response, consequence, time to respond | sigint |
| P2 | feature | [#48](https://github.com/areed145/relay/issues/48) Operating modes and mode-aware alarms | helm, sigint |
| P2 | feature | [#76](https://github.com/areed145/relay/issues/76) Interfaces in Lattice ontologies | lattice |
| P2 | feature | [#77](https://github.com/areed145/relay/issues/77) Functional locations and equipment | lattice |
| P2 | feature | [#78](https://github.com/areed145/relay/issues/78) Sigint reads its asset hierarchy and tag map from Lattice | lattice, sigint |

### Phase 3: Dispatch

| Priority | Type | Issue | Lands in |
|---|---|---|---|
| P1 | feature | [#49](https://github.com/areed145/relay/issues/49) On-call schedules and shifts | dispatch |
| P1 | feature | [#50](https://github.com/areed145/relay/issues/50) Shift handover | conn, dispatch |
| P1 | feature | [#72](https://github.com/areed145/relay/issues/72) Impact from Lattice relationships | dispatch, lattice |
| P3 | feature | [#15](https://github.com/areed145/relay/issues/15) Run the alert-to-case flow at home | dispatch |
| P3 | feature | [#16](https://github.com/areed145/relay/issues/16) BPMN process type | dispatch |
| P3 | feature | [#17](https://github.com/areed145/relay/issues/17) Dispatch console: claim, complete, hand off | dispatch |
| P3 | feature | [#51](https://github.com/areed145/relay/issues/51) Handoffs that need acceptance | dispatch |
| P3 | feature | [#52](https://github.com/areed145/relay/issues/52) Decision records on cases | dispatch, seer |
| P3 | feature | [#53](https://github.com/areed145/relay/issues/53) Playbooks: decisions made ahead of time | dispatch, seer |
| P3 | feature | [#54](https://github.com/areed145/relay/issues/54) Acknowledge and shelve alerts | conn, dispatch, sigint |
| P3 | feature | [#55](https://github.com/areed145/relay/issues/55) Incident roles and severity | dispatch |
| P3 | feature | [#68](https://github.com/areed145/relay/issues/68) Deferred defects: running with known faults | dispatch, sigint |
| P3 | feature | [#73](https://github.com/areed145/relay/issues/73) Decision tables (DMN) for playbooks | dispatch |
| P3 | feature | [#84](https://github.com/areed145/relay/issues/84) Triage: accept, decline or merge, and teach Sigint | dispatch, sigint |
| P3 | feature | [#85](https://github.com/areed145/relay/issues/85) Case lifecycle: statuses, timestamps and the post-incident flow | conn, dispatch |
| P3 | feature | [#86](https://github.com/areed145/relay/issues/86) Status updates to the people affected | conn, dispatch, relay |
| P3 | feature | [#90](https://github.com/areed145/relay/issues/90) One task status vocabulary and capability catalogs | dispatch, helm |
| P3 | feature | [#91](https://github.com/areed145/relay/issues/91) Intent on playbooks and cases | dispatch, seer |
| P3 | feature | [#92](https://github.com/areed145/relay/issues/92) Critical information requirements | conn, dispatch |
| P3 | feature | [#93](https://github.com/areed145/relay/issues/93) A battle rhythm: briefs on a schedule | conn, dispatch, seer |

### Phase 4: Fuzer onto the shared pieces

| Priority | Type | Issue | Lands in |
|---|---|---|---|
| P3 | feature | [#18](https://github.com/areed145/relay/issues/18) Move Fuzer's work onto Dispatch | dispatch |

### Phase 5: Helm

| Priority | Type | Issue | Lands in |
|---|---|---|---|
| P3 | feature | [#19](https://github.com/areed145/relay/issues/19) Home Assistant adapter at the lake house | helm |
| P3 | feature | [#20](https://github.com/areed145/relay/issues/20) Map Helm targets from Lattice | helm |
| P3 | feature | [#21](https://github.com/areed145/relay/issues/21) State interlock from Relay | helm |
| P3 | feature | [#22](https://github.com/areed145/relay/issues/22) Command requests over Relay | helm |
| P3 | feature | [#23](https://github.com/areed145/relay/issues/23) Approvals as Dispatch tasks and in Conn | conn, dispatch, helm |
| P3 | feature | [#24](https://github.com/areed145/relay/issues/24) Write down Helm's safety line at work | helm |
| P3 | feature | [#25](https://github.com/areed145/relay/issues/25) OPC UA write adapter at work | helm |
| P3 | feature | [#56](https://github.com/areed145/relay/issues/56) Confirm that a command took effect | helm |
| P3 | feature | [#57](https://github.com/areed145/relay/issues/57) Respect manual and local control | helm |
| P3 | feature | [#69](https://github.com/areed145/relay/issues/69) Anyone on watch can call a hold | conn, helm |
| P3 | feature | [#81](https://github.com/areed145/relay/issues/81) Helm action catalog per interface | helm, lattice |
| P3 | gap | [#102](https://github.com/areed145/relay/issues/102) Helm at a work site: an industrial adapter, live permissives, grouped commands | helm |

### Phase 6: Seer

| Priority | Type | Issue | Lands in |
|---|---|---|---|
| P3 | feature | [#26](https://github.com/areed145/relay/issues/26) Lattice MCP server | lattice |
| P3 | feature | [#27](https://github.com/areed145/relay/issues/27) Run Seer's tool loop against the real pieces | seer |
| P3 | feature | [#28](https://github.com/areed145/relay/issues/28) Propose lessons from closed cases | seer |
| P3 | feature | [#29](https://github.com/areed145/relay/issues/29) Embeddings retrieval and document readers | seer |
| P3 | feature | [#30](https://github.com/areed145/relay/issues/30) Seer evals | seer |
| P3 | feature | [#31](https://github.com/areed145/relay/issues/31) Run Seer at home | seer |
| P3 | feature | [#58](https://github.com/areed145/relay/issues/58) Answers that show evidence, confidence and the rule used | seer |
| P3 | feature | [#59](https://github.com/areed145/relay/issues/59) After-action reviews | dispatch, seer |
| P3 | feature | [#67](https://github.com/areed145/relay/issues/67) Seer starts investigating when a case opens | dispatch, seer |
| P3 | feature | [#74](https://github.com/areed145/relay/issues/74) Graduated autonomy per decision type | dispatch, helm, seer |
| P3 | feature | [#79](https://github.com/areed145/relay/issues/79) Seer proposes typed actions, staged for review | conn, dispatch, seer |
| P3 | feature | [#82](https://github.com/areed145/relay/issues/82) Documents linked to entities | lattice, seer |
| P3 | gap | [#104](https://github.com/areed145/relay/issues/104) Seer recalls lessons by entity and relationship, not only words | seer |

### Phase 7: Conn

| Priority | Type | Issue | Lands in |
|---|---|---|---|
| P3 | feature | [#32](https://github.com/areed145/relay/issues/32) Entities in Conn | conn |
| P3 | feature | [#33](https://github.com/areed145/relay/issues/33) Forms in Conn | conn |
| P3 | feature | [#34](https://github.com/areed145/relay/issues/34) Run Conn at home and at the hub | conn |
| P3 | feature | [#60](https://github.com/areed145/relay/issues/60) Screens for the abnormal (ISA-101) | conn |
| P3 | feature | [#61](https://github.com/areed145/relay/issues/61) Conn on the phone at home | conn |

### Home on Ops OS

| Priority | Type | Issue | Lands in |
|---|---|---|---|
| P2 | feature | [#65](https://github.com/areed145/relay/issues/65) The first ten home alarms | sigint, stack |
| P3 | feature | [#66](https://github.com/areed145/relay/issues/66) Thirty days on Ops OS at both houses | stack |

### Shared foundations

| Priority | Type | Issue | Lands in |
|---|---|---|---|
| P1 | feature | [#35](https://github.com/areed145/relay/issues/35) Shared sign-in across the pieces | conn, dispatch, helm, relay, stack |
| P2 | feature | [#38](https://github.com/areed145/relay/issues/38) Readings into the home historian | relay |
| P2 | feature | [#64](https://github.com/areed145/relay/issues/64) An alarm philosophy and the loop's own measures | stack |
| P3 | feature | [#36](https://github.com/areed145/relay/issues/36) Paging and notifications | stack |
| P3 | feature | [#37](https://github.com/areed145/relay/issues/37) Watch Ops OS itself | stack |
| P3 | feature | [#39](https://github.com/areed145/relay/issues/39) Connectors to systems of record | dispatch |
| P3 | feature | [#62](https://github.com/areed145/relay/issues/62) Home pager through Home Assistant's phone app | relay |
| P3 | feature | [#63](https://github.com/areed145/relay/issues/63) Simulation site and drills | relay, stack |
| P3 | feature | [#75](https://github.com/areed145/relay/issues/75) Person actions as typed verbs | conn, relay |
| P3 | feature | [#80](https://github.com/areed145/relay/issues/80) Agent identities and scopes | relay, seer, stack |
| P3 | feature | [#83](https://github.com/areed145/relay/issues/83) Lattice and Sigint as standard Ops OS pieces | lattice, sigint, stack |
| P3 | feature | [#89](https://github.com/areed145/relay/issues/89) Every site runs the loop disconnected | conn, dispatch, helm, relay, stack |

## Each piece's own backlog

Work inside one piece that no Ops OS phase waits on stays in that piece's repo.

| Repo | Open | P0 and P1 | Needs triage |
|---|---|---|---|
| [lattice](https://github.com/areed145/lattice/issues) | 13 | 0 | 0 |
| [sigint](https://github.com/areed145/sigint/issues) | 4 | 0 | 0 |
| [dispatch](https://github.com/areed145/dispatch/issues) | 0 | 0 | 0 |
| [helm](https://github.com/areed145/helm/issues) | 0 | 0 | 0 |
| [seer](https://github.com/areed145/seer/issues) | 0 | 0 | 0 |
| [conn](https://github.com/areed145/conn/issues) | 1 | 0 | 0 |

## Needs triage

Nothing waiting.

<!-- backlog:end -->

## Where each piece stands

As of December 26, 2026, from the records of what was installed, not a look at the server. Three words, kept apart:
**built** is merged, with its tests and drills passing; **installed** is on a house's own server; **on** is doing its job
there.

Relay, Lattice, Sigint, Dispatch and Conn are installed and on at the lake house, since December 22. Relay is also on at
the second house, Hewie, since December 23, and passes what Hewie's Home Assistant says to the lake
([#8](https://github.com/areed145/relay/issues/8) is still open). No record shows Helm or Seer installed, or anything set up to switch a real device.

| Piece | Built | At the lake house | Its roadmap |
|---|---|---|---|
| Lattice | Version 0.2; its own scale and governance phases are in its repo | On: knows both houses' devices | [Lattice](https://areed145.github.io/lattice/project/roadmap/) |
| Relay | Phase 1, tested across a real link drop | On: the hub, with Hewie linked to it | [Relay](../project/roadmap.md) |
| Sigint | Version 0.1, with alarms made and changed in Conn | On: watches the lake's alarms and sends its alerts through Relay | [Sigint](https://areed145.github.io/sigint/project/roadmap/) |
| Dispatch | Cases, on call, processes, and steps of their own for the lake's six common alarms | On: opens cases and says who to page; those steps aren't installed | [Dispatch](https://areed145.github.io/dispatch/project/roadmap/) |
| Helm | Approvals, holds and confirmed commands; Home Assistant only against a pretend house | No record of an install | [Helm](https://areed145.github.io/helm/project/roadmap/) |
| Seer | Answers, lessons, drafts and investigations; never run against a real model | No record of an install | [Seer](https://areed145.github.io/seer/project/roadmap/) |
| Conn | Cases, alarms, processes, places and pages, and asking for a command | On: at home, and from anywhere behind Cloudflare Access; without commands | [Conn](https://areed145.github.io/conn/project/roadmap/) |

The main things that are built and waiting to be installed:

| What | Built | Installed | On | What is left |
|---|---|---|---|---|
| Steps of their own for the lake's six common alarms ([#53](https://github.com/areed145/relay/issues/53)) | Yes | No | No | The next update at the lake; one of the six, a power cut, waits for its alarm; Seer citing the steps isn't built |
| A page when a piece of Ops OS stops ([#37](https://github.com/areed145/relay/issues/37)) | Yes | No | No | The next update at the lake, then Hewie's part, which notices when the whole lake server is gone |
| Control from Conn ([#19](https://github.com/areed145/relay/issues/19)) | Yes, against a pretend house | No | No | A yes to install it for the first real device, the kitchen lights; from outside the house, also [#265](https://github.com/areed145/relay/issues/265) |
| Seer's investigations ([#67](https://github.com/areed145/relay/issues/67)) | Yes, tested without a real model | No | No | Control working first, Seer installed at the lake ([#31](https://github.com/areed145/relay/issues/31)), and a model to judge a real case |

## The path to running the home

The order the home gets there, from [Lessons](lessons.md). Home Assistant keeps devices, integrations, the operating
mode and every reflex that must work with the network down; Ops OS supervises and decides with the person.

1. **Sense:** Relay at both houses ([#8](https://github.com/areed145/relay/issues/8)), with liveness and quality
   ([#44](https://github.com/areed145/relay/issues/44)), last values ([#45](https://github.com/areed145/relay/issues/45))
   and the home historian ([#38](https://github.com/areed145/relay/issues/38)).
2. **Know what exists:** both houses' Home Assistant registries in Lattice ([#46](https://github.com/areed145/relay/issues/46)).
3. **Write the alarm philosophy and the first ten alarms** ([#64](https://github.com/areed145/relay/issues/64),
   [#65](https://github.com/areed145/relay/issues/65)), each with a response and a playbook.
4. **Understand:** Sigint's alerts on Relay ([#10](https://github.com/areed145/relay/issues/10)), rationalized
   ([#47](https://github.com/areed145/relay/issues/47)) and mode-aware ([#48](https://github.com/areed145/relay/issues/48)),
   with rules over several things ([#197](https://github.com/areed145/relay/issues/197)) and a designer in Conn to make
   them ([#200](https://github.com/areed145/relay/issues/200)).
5. **Decide:** cases from alerts ([#15](https://github.com/areed145/relay/issues/15)), on call at home
   ([#49](https://github.com/areed145/relay/issues/49)) and playbooks ([#53](https://github.com/areed145/relay/issues/53)).
6. **Reach the person:** the home pager ([#62](https://github.com/areed145/relay/issues/62)) opening Conn on the
   phone ([#61](https://github.com/areed145/relay/issues/61), [#34](https://github.com/areed145/relay/issues/34)).
7. **Act:** Helm at the lake house ([#19](https://github.com/areed145/relay/issues/19)), with commands requested in Conn
   ([#33](https://github.com/areed145/relay/issues/33)), every command confirmed
   ([#56](https://github.com/areed145/relay/issues/56)) and a hold one tap away ([#69](https://github.com/areed145/relay/issues/69)).
8. **Investigate:** Seer at home ([#31](https://github.com/areed145/relay/issues/31)), looking into each case as it opens
   ([#67](https://github.com/areed145/relay/issues/67)).
9. **Hand over and learn:** handover ([#50](https://github.com/areed145/relay/issues/50)), decision records
   ([#52](https://github.com/areed145/relay/issues/52)) and reviews ([#59](https://github.com/areed145/relay/issues/59)).
10. **Simulate, then run:** a simulated day on a copy of the lake's setup ([#63](https://github.com/areed145/relay/issues/63)),
    then three real days ([#66](https://github.com/areed145/relay/issues/66)).

Playbooks (step 5), control from Conn (step 7) and Seer's investigations (step 8) are built, with no record of an install: see
[Where each piece stands](#where-each-piece-stands).
