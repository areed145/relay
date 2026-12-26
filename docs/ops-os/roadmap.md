# Ops OS roadmap

The roadmap is a view of the backlog, never a separate list. Every piece of work is a GitHub issue: Ops OS work in
[Relay's repo](https://github.com/areed145/relay/issues), with one [milestone](https://github.com/areed145/relay/milestones)
per phase and a label for each repo where it lands, and work inside one piece in that piece's repo. Each issue has a
type (bug, gap, feature, or pattern for an epic) and a priority, and drill-found bugs go ahead of new features. How
issues are filed, triaged and closed is in the [conventions](../conventions.md#work-tracking).

The part of this page between the markers below is generated from the issues by `tools/backlog.py roadmap`, and the
docs build runs it, so the published page is never older than a day. To change the roadmap, change the issues.

<!-- backlog:start -->

*Generated from the issues on 2026-12-26 by `tools/backlog.py roadmap`. Change an issue, its labels or its milestone, not this part of the page; the docs build regenerates it.*

## Fix first

Open bugs and everything at priority P0 or P1, in all seven repos, highest first. Drill-found bugs go ahead of new features.

| Priority | Type | Issue | Lands in | Phase |
|---|---|---|---|---|
| P1 | bug | [#295](https://github.com/areed145/relay/issues/295) The first replay on a new connection can come up short | relay | - |
| P1 | feature | [#35](https://github.com/areed145/relay/issues/35) Shared sign-in across the pieces | conn, dispatch, helm, relay, stack | Shared foundations |
| P2 | bug | [seer#24](https://github.com/areed145/seer/issues/24) A drafted alarm can move to another sensor of the same thing | seer | - |
| P2 | bug | [conn#38](https://github.com/areed145/conn/issues/38) The case page doesn't say which step was cancelled | conn | - |
| P2 | bug | [lattice#61](https://github.com/areed145/lattice/issues/61) Listing a hierarchy's roots is slow on a large namespace | lattice | - |
| P2 | bug | [conn#61](https://github.com/areed145/conn/issues/61) Alarm form: say locked and unlocked for a lock | conn | - |
| P2 | bug | [dispatch#74](https://github.com/areed145/dispatch/issues/74) A late agent's brief makes the next step ignore its recipient rule | dispatch | - |
| P2 | bug | [sigint#79](https://github.com/areed145/sigint/issues/79) Setting a threshold can overwrite what a run just saved | sigint | - |
| P2 | bug | [lattice#89](https://github.com/areed145/lattice/issues/89) A restored export or a renamed key can group records differently, because arrival order is lost | lattice | - |
| P2 | bug | [sigint#89](https://github.com/areed145/sigint/issues/89) The MCP server over HTTP lets anyone change a monitor | sigint | - |
| P2 | bug | [dispatch#90](https://github.com/areed145/dispatch/issues/90) Accepting or starting a case can get around the decision it needs | dispatch | - |
| P2 | bug | [sigint#96](https://github.com/areed145/sigint/issues/96) The sink test says a Relay sink failed when it delivered | sigint | - |
| P2 | bug | [#131](https://github.com/areed145/relay/issues/131) make lint fails on main in all seven repos: ruff format --check | conn, dispatch, helm, lattice, relay, seer, sigint | Shared foundations |
| P2 | bug | [#210](https://github.com/areed145/relay/issues/210) Pager: a service that takes the connection and then goes silent | relay | Shared foundations |
| P2 | bug | [#227](https://github.com/areed145/relay/issues/227) ${NAME} in nats.password and nats.token is sent to NATS as that text | - | Shared foundations |
| P2 | bug | [#231](https://github.com/areed145/relay/issues/231) ${NAME} with anything around it becomes the literal token in Helm, Dispatch, Conn and Seer | - | Shared foundations |
| P2 | bug | [#251](https://github.com/areed145/relay/issues/251) A password from openssl rand -hex can stop NATS from starting | relay | Home on Ops OS |
| P2 | bug | [#305](https://github.com/areed145/relay/issues/305) A read of the last values that is given up leaves its NATS subscription open | relay | - |
| P2 | bug | [#322](https://github.com/areed145/relay/issues/322) A house doesn't catch up after a link drop on nats-server 2.15 | relay | - |
| P2 | bug | [#328](https://github.com/areed145/relay/issues/328) The lake's wall power alarm watches a router that has battery backup | stack | - |
| P2 | bug | [#331](https://github.com/areed145/relay/issues/331) Simulated days fail since the lake's alarms have steps with a time limit | relay | - |
| P3 | bug | [seer#21](https://github.com/areed145/seer/issues/21) A draft stops looking after eight things Sigint can't read, though it answers for others | seer | - |
| P3 | bug | [seer#23](https://github.com/areed145/seer/issues/23) A restated place on a changed step can shift another step | seer | - |
| P3 | bug | [dispatch#28](https://github.com/areed145/dispatch/issues/28) Two Dispatch processes on one Postgres can both complete, release or hand off the same step | dispatch | - |
| P3 | bug | [seer#29](https://github.com/areed145/seer/issues/29) test_events_over_relay fails now and then | seer | - |
| P3 | bug | [seer#30](https://github.com/areed145/seer/issues/30) Looking at an old case again can miss an earlier decision | seer | - |
| P3 | bug | [dispatch#44](https://github.com/areed145/dispatch/issues/44) Editing a rule copied from a setup can lose the setup's alarms | dispatch | - |
| P3 | bug | [conn#52](https://github.com/areed145/conn/issues/52) Switching an alarm between a number and on or off loses its time or a hidden setting | conn | - |
| P3 | bug | [dispatch#59](https://github.com/areed145/dispatch/issues/59) A page about another site says "At" the hub's | dispatch | - |
| P3 | bug | [sigint#61](https://github.com/areed145/sigint/issues/61) A select can register a named asset twice while the asset is busy | sigint | - |
| P3 | bug | [lattice#65](https://github.com/areed145/lattice/issues/65) Switching namespace while Neighbors loads can keep the old namespace's thing | lattice | - |
| P3 | bug | [lattice#68](https://github.com/areed145/lattice/issues/68) The tree leaves out tops past 200 without saying so | lattice | - |
| P3 | bug | [sigint#69](https://github.com/areed145/sigint/issues/69) Held limits: a gap and a failed read together can hide or delay an event, and two limits can't share a tag | sigint | - |
| P3 | bug | [lattice#70](https://github.com/areed145/lattice/issues/70) Hierarchy tests fail now and then: a name depends on the clock crossing a second | lattice | - |
| P3 | bug | [conn#70](https://github.com/areed145/conn/issues/70) Editing an alarm drops "holds": false | conn | - |
| P3 | bug | [sigint#72](https://github.com/areed145/sigint/issues/72) A held limit can page again when its asset can't be saved | sigint | - |
| P3 | bug | [dispatch#75](https://github.com/areed145/dispatch/issues/75) A recipient rule and an agent's step disagree in three places | dispatch | - |
| P3 | bug | [lattice#80](https://github.com/areed145/lattice/issues/80) A refresh loses your place on the Queue, Tree and Neighbors tabs | lattice | - |
| P3 | bug | [dispatch#82](https://github.com/areed145/dispatch/issues/82) A page about someone's step can ring again after a restart, and stays on the phone | dispatch | - |
| P3 | bug | [lattice#83](https://github.com/areed145/lattice/issues/83) The Entities tab can lose its place when a load is slow or fails | lattice | - |
| P3 | bug | [sigint#83](https://github.com/areed145/sigint/issues/83) A monitor that can't save skips data older than the next run reads again | sigint | - |
| P3 | bug | [lattice#88](https://github.com/areed145/lattice/issues/88) The console's detail panes can miss an update after a namespace switch or a queue join | lattice | - |
| P3 | bug | [dispatch#91](https://github.com/areed145/dispatch/issues/91) A message sent by hand runs the process twice | dispatch | - |
| P3 | bug | [lattice#93](https://github.com/areed145/lattice/issues/93) Undoing a split: two rare orders leave a "different" listed but without effect, and big batches are slow | lattice | - |
| P3 | bug | [conn#93](https://github.com/areed145/conn/issues/93) The hierarchy test in the terminal console sometimes reads the table too early | conn | - |
| P3 | bug | [sigint#97](https://github.com/areed145/sigint/issues/97) Alarm records and the Relay sink: edges the review of set-aside alerts left | sigint | - |
| P3 | bug | [conn#101](https://github.com/areed145/conn/issues/101) Removing notifications on a shared device cuts off the other person | conn | - |
| P3 | bug | [sigint#103](https://github.com/areed145/sigint/issues/103) A held limit's alert can say the wrong 'since' after crossing the whole band | sigint | - |
| P3 | bug | [sigint#114](https://github.com/areed145/sigint/issues/114) Two runners can both take over a lapsed claim on a file store | sigint | - |
| P3 | bug | [#180](https://github.com/areed145/relay/issues/180) Removing every route and adding some back can page what an older Relay left behind | relay | Phase 1: Relay core |
| P3 | bug | [#204](https://github.com/areed145/relay/issues/204) A push to any branch cancels the docs publish for main | relay | Shared foundations |
| P3 | bug | [#247](https://github.com/areed145/relay/issues/247) A mode delivered again from a clock that is ahead can win over a newer one | - | Phase 2: Lattice and Sigint on Relay |
| P3 | bug | [#270](https://github.com/areed145/relay/issues/270) The home compose file's ha-registry service can't be built | stack | Home on Ops OS |
| P3 | bug | [#301](https://github.com/areed145/relay/issues/301) Rare cases that the piece watch still gets wrong | stack | - |
| P3 | bug | [#314](https://github.com/areed145/relay/issues/314) Simulated day: stopping InfluxDB may page 'Sigint stopped' on some runs | relay | - |
| P3 | bug | [#326](https://github.com/areed145/relay/issues/326) Terminal console: a draw while it is closing raises NoMatches | relay | Phase 1: Relay core |

## Epics

One epic per fix pattern; the findings it fixes are its sub-issues, and it is done when they are.

| Priority | Epic | Sub-issues done | Phase |
|---|---|---|---|
| P1 | [#123](https://github.com/areed145/relay/issues/123) Epic: Approval authority | 1 of 3 | Drill fixes |
| P1 | [#124](https://github.com/areed145/relay/issues/124) Epic: Site liveness | 3 of 5 | Drill fixes |

## Phases

| Phase | Done when | Issues closed |
|---|---|---|
| [Drill fixes](https://github.com/areed145/relay/milestone/10) | All five drills in relay/drill/ pass, with each finding they raised turned into a check | 23 of 26 |
| [Phase 1: Relay core](https://github.com/areed145/relay/milestone/1) | Home Assistant events from both houses reach the hub and survive a link drop | 3 of 8 |
| [Phase 2: Lattice and Sigint on Relay](https://github.com/areed145/relay/milestone/2) | A Sigint alert and a Lattice merge show in Relay's console with the right entity ids, and one alert runs end to end in the stack test | 14 of 18 |
| [Phase 3: Dispatch](https://github.com/areed145/relay/milestone/3) | A Sigint alert opens a triage case at home, and the case closes when the alert clears | 8 of 20 |
| [Phase 4: Fuzer onto the shared pieces](https://github.com/areed145/relay/milestone/4) | Fuzer's tests pass with its own workflow engine removed | 0 of 1 |
| [Phase 5: Helm](https://github.com/areed145/relay/milestone/5) | A light and a lock at the lake house change through Helm, the lock only after an approval | 3 of 15 |
| [Phase 6: Seer](https://github.com/areed145/relay/milestone/6) | Seer works a `diagnose` step on a real alert case at home, citing lessons | 2 of 15 |
| [Phase 7: Conn](https://github.com/areed145/relay/milestone/7) | The person on shift handles an alert, its case and a command from Conn at home | 7 of 9 |
| [Home on Ops OS](https://github.com/areed145/relay/milestone/9) | A simulated day on a copy of the lake's setup, then three real days in a row at the lake, with every alarm reaching a page and a closed case | 9 of 19 |
| [Shared foundations](https://github.com/areed145/relay/milestone/8) | Sign-in, paging, watching Ops OS, the home historian, systems of record, a simulation site and an alarm philosophy | 9 of 29 |

## Issues by phase

Open issues in Relay's repo, each phase highest priority first.

### Drill fixes

| Priority | Type | Issue | Lands in |
|---|---|---|---|
| P1 | pattern | [#123](https://github.com/areed145/relay/issues/123) Epic: Approval authority | conn, helm, relay, seer, stack |
| P1 | pattern | [#124](https://github.com/areed145/relay/issues/124) Epic: Site liveness | dispatch, helm, relay, sigint |
| P2 | gap | [#106](https://github.com/areed145/relay/issues/106) Generalize past the home: findings from the gas lift cascade drill | stack |

### Phase 1: Relay core

| Priority | Type | Issue | Lands in |
|---|---|---|---|
| P2 | feature | [#8](https://github.com/areed145/relay/issues/8) Run Relay at both houses | relay |
| P2 | feature | [#88](https://github.com/areed145/relay/issues/88) Relay as a mesh: no single hub | relay |
| P2 | gap | [#233](https://github.com/areed145/relay/issues/233) A house going quiet is forgotten after 7 days, and its case is not | relay |
| P3 | bug | [#180](https://github.com/areed145/relay/issues/180) Removing every route and adding some back can page what an older Relay left behind | relay |
| P3 | bug | [#326](https://github.com/areed145/relay/issues/326) Terminal console: a draw while it is closing raises NoMatches | relay |

### Phase 2: Lattice and Sigint on Relay

| Priority | Type | Issue | Lands in |
|---|---|---|---|
| P2 | feature | [#14](https://github.com/areed145/relay/issues/14) Version rules between pieces | relay |
| P2 | feature | [#76](https://github.com/areed145/relay/issues/76) Interfaces in Lattice ontologies | lattice |
| P2 | feature | [#77](https://github.com/areed145/relay/issues/77) Functional locations and equipment | lattice |
| P3 | bug | [#247](https://github.com/areed145/relay/issues/247) A mode delivered again from a clock that is ahead can win over a newer one | - |

### Phase 3: Dispatch

| Priority | Type | Issue | Lands in |
|---|---|---|---|
| P2 | feature | [#53](https://github.com/areed145/relay/issues/53) Playbooks: decisions made ahead of time | dispatch, seer |
| P3 | feature | [#16](https://github.com/areed145/relay/issues/16) BPMN process type | dispatch |
| P3 | feature | [#54](https://github.com/areed145/relay/issues/54) Acknowledge and shelve alerts | conn, dispatch, sigint |
| P3 | feature | [#55](https://github.com/areed145/relay/issues/55) Incident roles and severity | dispatch |
| P3 | feature | [#68](https://github.com/areed145/relay/issues/68) Deferred defects: running with known faults | dispatch, sigint |
| P3 | feature | [#73](https://github.com/areed145/relay/issues/73) Decision tables (DMN) for playbooks | dispatch |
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
| P2 | feature | [#19](https://github.com/areed145/relay/issues/19) Home Assistant adapter at the lake house | helm |
| P2 | feature | [#265](https://github.com/areed145/relay/issues/265) Before Helm can be reached from outside the house | conn, helm, stack |
| P3 | feature | [#21](https://github.com/areed145/relay/issues/21) State interlock from Relay | helm |
| P3 | feature | [#22](https://github.com/areed145/relay/issues/22) Command requests over Relay | helm |
| P3 | feature | [#23](https://github.com/areed145/relay/issues/23) Approvals as Dispatch tasks and in Conn | conn, dispatch, helm |
| P3 | feature | [#24](https://github.com/areed145/relay/issues/24) Write down Helm's safety line at work | helm |
| P3 | feature | [#25](https://github.com/areed145/relay/issues/25) OPC UA write adapter at work | helm |
| P3 | feature | [#57](https://github.com/areed145/relay/issues/57) Respect manual and local control | helm |
| P3 | feature | [#81](https://github.com/areed145/relay/issues/81) Helm action catalog per interface | helm, lattice |
| P3 | gap | [#102](https://github.com/areed145/relay/issues/102) Helm at a work site: an industrial adapter, live permissives, grouped commands | helm |
| P3 | feature | [#225](https://github.com/areed145/relay/issues/225) A workflow step that asks Helm for a command and waits for it | dispatch, helm |
| P3 | feature | [#249](https://github.com/areed145/relay/issues/249) Change a site's operating mode from Conn, through Helm | - |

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
| P3 | feature | [#219](https://github.com/areed145/relay/issues/219) Seer can use a model on the local network | seer |

### Phase 7: Conn

| Priority | Type | Issue | Lands in |
|---|---|---|---|
| P3 | feature | [#32](https://github.com/areed145/relay/issues/32) Entities in Conn | conn |
| P3 | feature | [#60](https://github.com/areed145/relay/issues/60) Screens for the abnormal (ISA-101) | conn |

### Home on Ops OS

| Priority | Type | Issue | Lands in |
|---|---|---|---|
| P2 | bug | [#251](https://github.com/areed145/relay/issues/251) A password from openssl rand -hex can stop NATS from starting | relay |
| P2 | feature | [#65](https://github.com/areed145/relay/issues/65) The first ten home alarms | sigint, stack |
| P2 | feature | [#66](https://github.com/areed145/relay/issues/66) The home test: a simulated day, then three real days at the lake | stack |
| P2 | gap | [#201](https://github.com/areed145/relay/issues/201) Keep the lake house's live setup in Git | stack |
| P2 | feature | [#213](https://github.com/areed145/relay/issues/213) Lattice replaces the homelab entity service | lattice, stack |
| P2 | feature | [#217](https://github.com/areed145/relay/issues/217) Turn off a Home Assistant notification once its Ops OS alarm is proven | stack |
| P2 | feature | [#263](https://github.com/areed145/relay/issues/263) Conn from anywhere: conn.kk6gpv.net behind Cloudflare Access | conn, relay, stack |
| P3 | bug | [#270](https://github.com/areed145/relay/issues/270) The home compose file's ha-registry service can't be built | stack |
| P3 | gap | [#218](https://github.com/areed145/relay/issues/218) Add the lake house's front door lock to Home Assistant | stack |
| P3 | feature | [#264](https://github.com/areed145/relay/issues/264) The other consoles from anywhere, one at a time behind Cloudflare Access | dispatch, lattice, relay, sigint, stack |

### Shared foundations

| Priority | Type | Issue | Lands in |
|---|---|---|---|
| P1 | feature | [#35](https://github.com/areed145/relay/issues/35) Shared sign-in across the pieces | conn, dispatch, helm, relay, stack |
| P2 | bug | [#131](https://github.com/areed145/relay/issues/131) make lint fails on main in all seven repos: ruff format --check | conn, dispatch, helm, lattice, relay, seer, sigint |
| P2 | bug | [#210](https://github.com/areed145/relay/issues/210) Pager: a service that takes the connection and then goes silent | relay |
| P2 | bug | [#227](https://github.com/areed145/relay/issues/227) ${NAME} in nats.password and nats.token is sent to NATS as that text | - |
| P2 | bug | [#231](https://github.com/areed145/relay/issues/231) ${NAME} with anything around it becomes the literal token in Helm, Dispatch, Conn and Seer | - |
| P2 | feature | [#64](https://github.com/areed145/relay/issues/64) An alarm philosophy and the loop's own measures | stack |
| P3 | bug | [#204](https://github.com/areed145/relay/issues/204) A push to any branch cancels the docs publish for main | relay |
| P3 | feature | [#39](https://github.com/areed145/relay/issues/39) Connectors to systems of record | dispatch |
| P3 | feature | [#75](https://github.com/areed145/relay/issues/75) Person actions as typed verbs | conn, relay |
| P3 | feature | [#80](https://github.com/areed145/relay/issues/80) Agent identities and scopes | relay, seer, stack |
| P3 | feature | [#83](https://github.com/areed145/relay/issues/83) Lattice and Sigint as standard Ops OS pieces | lattice, sigint, stack |
| P3 | feature | [#89](https://github.com/areed145/relay/issues/89) Every site runs the loop disconnected | conn, dispatch, helm, relay, stack |
| P3 | gap | [#152](https://github.com/areed145/relay/issues/152) The lake drill's compose file starts second copies of Lattice, Dispatch and Conn | relay |
| P3 | gap | [#177](https://github.com/areed145/relay/issues/177) onboard.py --check can't tell that a Lattice token may not write | - |
| P3 | feature | [#205](https://github.com/areed145/relay/issues/205) Page by text or phone call | relay |
| P3 | gap | [#228](https://github.com/areed145/relay/issues/228) Conventions: say what /healthz answers when a piece's own worker has ended | - |
| P3 | gap | [#266](https://github.com/areed145/relay/issues/266) Docs: a producer's refused message is a dead letter too | - |
| P3 | feature | [#267](https://github.com/areed145/relay/issues/267) Review Ops OS after 30 days at both houses (in the background) | stack |
| P3 | feature | [#287](https://github.com/areed145/relay/issues/287) Simulated day: a flood of alerts, and a disk that fills | relay |
| P3 | gap | [#290](https://github.com/areed145/relay/issues/290) Docs: the gaps pages and Relay's roadmap say nothing runs yet | relay |

### No phase yet

| Priority | Type | Issue | Lands in |
|---|---|---|---|
| P1 | bug | [#295](https://github.com/areed145/relay/issues/295) The first replay on a new connection can come up short | relay |
| P2 | bug | [#305](https://github.com/areed145/relay/issues/305) A read of the last values that is given up leaves its NATS subscription open | relay |
| P2 | bug | [#322](https://github.com/areed145/relay/issues/322) A house doesn't catch up after a link drop on nats-server 2.15 | relay |
| P2 | bug | [#328](https://github.com/areed145/relay/issues/328) The lake's wall power alarm watches a router that has battery backup | stack |
| P2 | bug | [#331](https://github.com/areed145/relay/issues/331) Simulated days fail since the lake's alarms have steps with a time limit | relay |
| P3 | bug | [#301](https://github.com/areed145/relay/issues/301) Rare cases that the piece watch still gets wrong | stack |
| P3 | bug | [#314](https://github.com/areed145/relay/issues/314) Simulated day: stopping InfluxDB may page 'Sigint stopped' on some runs | relay |
| P3 | gap | [#293](https://github.com/areed145/relay/issues/293) Say when a piece falls behind, not only when it stops | stack |
| P3 | gap | [#330](https://github.com/areed145/relay/issues/330) Say when a device the wall power alarm needs has been unplugged for a day | stack |

## Each piece's own backlog

Work inside one piece that no Ops OS phase waits on stays in that piece's repo.

| Repo | Open | P0 and P1 | Needs triage |
|---|---|---|---|
| [lattice](https://github.com/areed145/lattice/issues) | 23 | 0 | 0 |
| [sigint](https://github.com/areed145/sigint/issues) | 20 | 0 | 0 |
| [dispatch](https://github.com/areed145/dispatch/issues) | 12 | 0 | 0 |
| [helm](https://github.com/areed145/helm/issues) | 3 | 0 | 1 |
| [seer](https://github.com/areed145/seer/issues) | 5 | 0 | 0 |
| [conn](https://github.com/areed145/conn/issues) | 8 | 0 | 0 |

## Needs triage

Open issues without a type or a priority (or, in Relay's repo, a phase):

- [#293](https://github.com/areed145/relay/issues/293) Say when a piece falls behind, not only when it stops
- [#295](https://github.com/areed145/relay/issues/295) The first replay on a new connection can come up short
- [#301](https://github.com/areed145/relay/issues/301) Rare cases that the piece watch still gets wrong
- [#305](https://github.com/areed145/relay/issues/305) A read of the last values that is given up leaves its NATS subscription open
- [#314](https://github.com/areed145/relay/issues/314) Simulated day: stopping InfluxDB may page 'Sigint stopped' on some runs
- [#322](https://github.com/areed145/relay/issues/322) A house doesn't catch up after a link drop on nats-server 2.15
- [#328](https://github.com/areed145/relay/issues/328) The lake's wall power alarm watches a router that has battery backup
- [#330](https://github.com/areed145/relay/issues/330) Say when a device the wall power alarm needs has been unplugged for a day
- [#331](https://github.com/areed145/relay/issues/331) Simulated days fail since the lake's alarms have steps with a time limit
- [helm#47](https://github.com/areed145/helm/issues/47) A policy can limit who may hold a command where stopping does harm

<!-- backlog:end -->

## Where each piece stands

As of December 26, 2026, after that day's update at the lake house, from the records of what was installed, not a look at
the server. Three words, kept apart: **built** is merged, with its tests and drills passing; **installed** is on a house's own
server; **on** is doing its job there.

Relay, Lattice, Sigint, Dispatch and Conn are installed and on at the lake house, since December 22. Relay is also on at
the second house, Hewie, since December 23, and passes what Hewie's Home Assistant says to the lake
([#8](https://github.com/areed145/relay/issues/8) is still open). Helm is installed at the lake with nothing it may switch. Seer runs
there too, but doesn't look into cases by itself yet.

| Piece | Built | At the lake house | Its roadmap |
|---|---|---|---|
| Lattice | Version 0.2; its own scale and governance phases are in its repo | On: knows both houses' devices | [Lattice](https://areed145.github.io/lattice/project/roadmap/) |
| Relay | Phase 1, tested across a real link drop | On: the hub, with Hewie linked to it | [Relay](../project/roadmap.md) |
| Sigint | Version 0.1, with alarms made and changed in Conn | On: watches the lake's alarms and sends its alerts through Relay | [Sigint](https://areed145.github.io/sigint/project/roadmap/) |
| Dispatch | Cases, on call, processes, and steps of their own for the lake's six common alarms | On: opens cases and says who to page, with those steps; keeping what was decided on a case isn't installed | [Dispatch](https://areed145.github.io/dispatch/project/roadmap/) |
| Helm | Approvals, holds and confirmed commands; Home Assistant only against a pretend house | Installed, read only: an earlier version with no devices set up | [Helm](https://areed145.github.io/helm/project/roadmap/) |
| Seer | Answers, lessons, drafts and investigations; not yet tested against a real model | Installed and running, at [the version of December 22](https://github.com/areed145/seer/commit/c3642f2), from before investigations. No model is set up, so it lists lessons and can't draft | [Seer](https://areed145.github.io/seer/project/roadmap/) |
| Conn | Cases, alarms, processes, places and pages, and asking for a command | On: at home, and from anywhere behind Cloudflare Access; without commands or what was decided | [Conn](https://areed145.github.io/conn/project/roadmap/) |

The main things that are built, and how far each one is:

| What | Built | Installed | On | What is left |
|---|---|---|---|---|
| Steps of their own for the lake's six common alarms ([#53](https://github.com/areed145/relay/issues/53)) | Yes | Yes | Yes, for five | The sixth, a power cut, waits for its alarm ([#328](https://github.com/areed145/relay/issues/328)); Seer citing the steps isn't built |
| A look back on each big case, whose lesson shows on the next one like it ([#59](https://github.com/areed145/relay/issues/59)) | Yes | No | No | Installing Dispatch, Seer and Conn at the lake; a model that drafts it |
| A page when a piece of Ops OS stops ([#37](https://github.com/areed145/relay/issues/37)) | Yes | At the lake | At the lake | Hewie's part, which notices when the whole lake server is gone |
| What a person decided on a case, and why ([#52](https://github.com/areed145/relay/issues/52)) | Yes | No | No | The next update at the lake |
| Control from Conn ([#19](https://github.com/areed145/relay/issues/19)) | Yes, against a pretend house | No | No | A yes to install it for the first real device, the kitchen lights; from outside the house, also [#265](https://github.com/areed145/relay/issues/265) |
| Seer's investigations ([#67](https://github.com/areed145/relay/issues/67)) | Yes, tested without a real model | No | No | Control working first, a newer Seer at the lake, and a model there to judge a real case ([#31](https://github.com/areed145/relay/issues/31)) |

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

Playbooks (step 5) are on at the lake. Control from Conn (step 7), Seer's investigations (step 8), and decision records and reviews (step 9)
are built and not installed: see
[Where each piece stands](#where-each-piece-stands).
