# Ops OS roadmap

The roadmap is a view of the backlog, never a separate list. Every piece of work is a GitHub issue: Ops OS work in
[Relay's repo](https://github.com/areed145/relay/issues), with one [milestone](https://github.com/areed145/relay/milestones)
per phase and a label for each repo where it lands, and work inside one piece in that piece's repo. Each issue has a
type (bug, gap, feature, or pattern for an epic) and a priority, and drill-found bugs go ahead of new features. How
issues are filed, triaged and closed is in the [conventions](../conventions.md#work-tracking).

The part of this page between the markers below is generated from the issues by `tools/backlog.py roadmap`, and the
docs build runs it, so the published page is never older than a day. To change the roadmap, change the issues.

<!-- backlog:start -->

*Generated from the issues on 2027-01-01 by `tools/backlog.py roadmap`. Change an issue, its labels or its milestone, not this part of the page; the docs build regenerates it.*

## Fix first

Open bugs and everything at priority P0 or P1, in all seven repos, highest first. Drill-found bugs go ahead of new features.

| Priority | Type | Issue | Lands in | Phase |
|---|---|---|---|---|
| P1 | bug | [#765](https://github.com/areed145/relay/issues/765) A site on a new machine: the hub skips its first messages, and nobody is told | relay | - |
| P1 | feature | [#28](https://github.com/areed145/relay/issues/28) Propose lessons from closed cases | seer | Phase 6: Seer |
| P1 | feature | [#35](https://github.com/areed145/relay/issues/35) Shared sign-in across the pieces | conn, dispatch, helm, relay, stack | Shared foundations |
| P1 | ? | [conn#307](https://github.com/areed145/conn/issues/307) What the lake showed on the first page: search, narrow screens, sign-in and speed | conn | - |
| P1 | feature | [#508](https://github.com/areed145/relay/issues/508) Load records from other systems on a schedule, and hold a bad load | stack | Phase 4: Ops OS replaces Fuzer |
| P1 | feature | [#514](https://github.com/areed145/relay/issues/514) A register of calculations, each with its standard and its limits | seer | Phase 4: Ops OS replaces Fuzer |
| P1 | feature | [#589](https://github.com/areed145/relay/issues/589) Show what the documents say about a case's things | conn, seer, stack | Phase 4: Ops OS replaces Fuzer |
| P1 | feature | [#599](https://github.com/areed145/relay/issues/599) Keep what is known about a thing, drafted by Seer and approved by a person | seer | Phase 6: Seer |
| P1 | feature | [#637](https://github.com/areed145/relay/issues/637) Methods for a home: freezing pipes, heating against the weather, watering | seer | Phase 6: Seer |
| P1 | ? | [#782](https://github.com/areed145/relay/issues/782) Reading every value of a busy hub takes 1.5 seconds | relay | - |
| P2 | bug | [lattice#61](https://github.com/areed145/lattice/issues/61) Listing a hierarchy's roots is slow on a large namespace | lattice | - |
| P2 | bug | [helm#87](https://github.com/areed145/helm/issues/87) A command isn't confirmed when the readings of its target are entities of their own | helm | - |
| P2 | bug | [lattice#89](https://github.com/areed145/lattice/issues/89) A restored export or a renamed key can group records differently, because arrival order is lost | lattice | - |
| P2 | bug | [helm#90](https://github.com/areed145/helm/issues/90) A waiting command keeps its old number of approvals when its policy changes under the same name | helm | - |
| P2 | bug | [lattice#104](https://github.com/areed145/lattice/issues/104) A dry run that retires most of a big source takes minutes | lattice | - |
| P2 | bug | [lattice#105](https://github.com/areed145/lattice/issues/105) A key given to another record in the same load can swap two things | lattice | - |
| P2 | bug | [lattice#107](https://github.com/areed145/lattice/issues/107) Several keys renamed and reused in one load can stop it, once something is retired | lattice | - |
| P2 | bug | [#131](https://github.com/areed145/relay/issues/131) make lint fails on main in all seven repos: ruff format --check | conn, dispatch, helm, lattice, relay, seer, sigint | Shared foundations |
| P2 | bug | [lattice#140](https://github.com/areed145/lattice/issues/140) Records stay unresolved when a load is sent again after its resolve failed | lattice | - |
| P2 | bug | [dispatch#159](https://github.com/areed145/dispatch/issues/159) The cases list shows the node's site, not the site the case is about | dispatch | - |
| P2 | bug | [dispatch#186](https://github.com/areed145/dispatch/issues/186) After a missed check-in, the next step pages the person who is missing | dispatch | - |
| P2 | bug | [dispatch#192](https://github.com/areed145/dispatch/issues/192) With sign-in on, a step can be handed to a name nobody has | dispatch | - |
| P2 | bug | [#210](https://github.com/areed145/relay/issues/210) Pager: a service that takes the connection and then goes silent | relay | Shared foundations |
| P2 | bug | [#322](https://github.com/areed145/relay/issues/322) A house doesn't catch up after a link drop on nats-server 2.15 | relay | Phase 1: Relay core |
| P2 | bug | [#376](https://github.com/areed145/relay/issues/376) Gas lift field: one failed well is said to take down the whole field | relay | Drill fixes |
| P2 | bug | [#414](https://github.com/areed145/relay/issues/414) A signed-in person's token crosses the broker when Dispatch passes a step to a site | dispatch | Shared foundations |
| P2 | bug | [#448](https://github.com/areed145/relay/issues/448) A plain build of Sigint, Helm, Dispatch or Seer takes whatever Relay client is on main that day | dispatch, helm, seer, sigint | Shared foundations |
| P2 | bug | [#537](https://github.com/areed145/relay/issues/537) The automatic review finds nothing, may not say so, and fails | relay | Shared foundations |
| P2 | bug | [#710](https://github.com/areed145/relay/issues/710) test_a_key_is_made_kept_and_never_shown fails about one run in ten | relay | Shared foundations |
| P2 | bug | [#758](https://github.com/areed145/relay/issues/758) The site key test fails by chance, about one run in ten | relay | - |
| P2 | bug | [#768](https://github.com/areed145/relay/issues/768) The pad drill once gave up waiting for Seer's brief | seer | - |
| P2 | bug | [#775](https://github.com/areed145/relay/issues/775) test_a_key_is_made_kept_and_never_shown fails about one run in ten | - | Phase 1: Relay core |
| P2 | bug | [#778](https://github.com/areed145/relay/issues/778) A hub on a new machine: its sites skip its first messages | relay | - |
| P3 | bug | [seer#21](https://github.com/areed145/seer/issues/21) A draft stops looking after eight things Sigint can't read, though it answers for others | seer | - |
| P3 | bug | [seer#23](https://github.com/areed145/seer/issues/23) A restated place on a changed step can shift another step | seer | - |
| P3 | bug | [dispatch#28](https://github.com/areed145/dispatch/issues/28) Two Dispatch processes on one Postgres can both complete, release or hand off the same step | dispatch | - |
| P3 | bug | [seer#29](https://github.com/areed145/seer/issues/29) test_events_over_relay fails now and then | seer | - |
| P3 | bug | [seer#30](https://github.com/areed145/seer/issues/30) Looking at an old case again can miss an earlier decision | seer | - |
| P3 | bug | [dispatch#44](https://github.com/areed145/dispatch/issues/44) Editing a rule copied from a setup can lose the setup's alarms | dispatch | - |
| P3 | bug | [sigint#61](https://github.com/areed145/sigint/issues/61) A select can register a named asset twice while the asset is busy | sigint | - |
| P3 | bug | [lattice#65](https://github.com/areed145/lattice/issues/65) Switching namespace while Neighbors loads can keep the old namespace's thing | lattice | - |
| P3 | bug | [lattice#68](https://github.com/areed145/lattice/issues/68) The tree leaves out tops past 200 without saying so | lattice | - |
| P3 | bug | [sigint#69](https://github.com/areed145/sigint/issues/69) Held limits: a gap and a failed read together can hide or delay an event, and two limits can't share a tag | sigint | - |
| P3 | bug | [lattice#70](https://github.com/areed145/lattice/issues/70) Hierarchy tests fail now and then: a name depends on the clock crossing a second | lattice | - |
| P3 | bug | [sigint#72](https://github.com/areed145/sigint/issues/72) A held limit can page again when its asset can't be saved | sigint | - |
| P3 | bug | [dispatch#75](https://github.com/areed145/dispatch/issues/75) A recipient rule and an agent's step disagree in three places | dispatch | - |
| P3 | bug | [lattice#80](https://github.com/areed145/lattice/issues/80) A refresh loses your place on the Queue, Tree and Neighbors tabs | lattice | - |
| P3 | bug | [lattice#83](https://github.com/areed145/lattice/issues/83) The Entities tab can lose its place when a load is slow or fails | lattice | - |
| P3 | bug | [sigint#83](https://github.com/areed145/sigint/issues/83) A monitor that can't save skips data older than the next run reads again | sigint | - |
| P3 | bug | [lattice#88](https://github.com/areed145/lattice/issues/88) The console's detail panes can miss an update after a namespace switch or a queue join | lattice | - |
| P3 | bug | [dispatch#91](https://github.com/areed145/dispatch/issues/91) A message sent by hand runs the process twice | dispatch | - |
| P3 | bug | [seer#91](https://github.com/areed145/seer/issues/91) Fewer wrong or missed finds when names and places are left out | seer | - |
| P3 | bug | [lattice#93](https://github.com/areed145/lattice/issues/93) Undoing a split: two rare orders leave a "different" listed but without effect, and big batches are slow | lattice | - |
| P3 | bug | [helm#93](https://github.com/areed145/helm/issues/93) List an adapter's own action when the catalog's left-out one needs nothing, and let the log adapter say what it was sent | helm | - |
| P3 | bug | [dispatch#95](https://github.com/areed145/dispatch/issues/95) A second process that writes can hold up a site's Dispatch while the hub reads | dispatch | - |
| P3 | bug | [sigint#97](https://github.com/areed145/sigint/issues/97) Alarm records and the Relay sink: edges the review of set-aside alerts left | sigint | - |
| P3 | bug | [lattice#101](https://github.com/areed145/lattice/issues/101) A dry run can miss that a thing comes back | lattice | - |
| P3 | bug | [conn#101](https://github.com/areed145/conn/issues/101) Removing notifications on a shared device cuts off the other person | conn | - |
| P3 | bug | [helm#102](https://github.com/areed145/helm/issues/102) Terminal console: a reading that arrives while it closes raises NoMatches | helm | - |
| P3 | bug | [sigint#103](https://github.com/areed145/sigint/issues/103) A held limit's alert can say the wrong 'since' after crossing the whole band | sigint | - |
| P3 | bug | [lattice#111](https://github.com/areed145/lattice/issues/111) Console: a typed name should win over names that only start with it or differ in capitals | lattice | - |
| P3 | bug | [dispatch#112](https://github.com/areed145/dispatch/issues/112) A step can open on a case that another process is closing | dispatch | - |
| P3 | bug | [sigint#114](https://github.com/areed145/sigint/issues/114) Two runners can both take over a lapsed claim on a file store | sigint | - |
| P3 | bug | [lattice#118](https://github.com/areed145/lattice/issues/118) An edit that alternates adds and relations is slow with probabilistic scoring | lattice | - |
| P3 | bug | [lattice#121](https://github.com/areed145/lattice/issues/121) Retiring: a parent whose load waits isn't seen, and year-only end dates read two ways | lattice | - |
| P3 | bug | [lattice#123](https://github.com/areed145/lattice/issues/123) Taking back an edit that added many things is slow with many relations added by hand | lattice | - |
| P3 | bug | [sigint#124](https://github.com/areed145/sigint/issues/124) A console test fails now and then on a slow runner | sigint | - |
| P3 | bug | [dispatch#142](https://github.com/areed145/dispatch/issues/142) A queue's page stays on the other phones once someone has the step | dispatch | - |
| P3 | bug | [sigint#159](https://github.com/areed145/sigint/issues/159) An alarm seen three ways can name itself as its cause | sigint | - |
| P3 | bug | [sigint#164](https://github.com/areed145/sigint/issues/164) Around a thing: say when Lattice listed only 500 of what depends on it | sigint | - |
| P3 | bug | [sigint#177](https://github.com/areed145/sigint/issues/177) test_a_claim_that_couldnt_be_released_is_taken_back[memory] fails now and then | sigint | - |
| P3 | bug | [dispatch#177](https://github.com/areed145/dispatch/issues/177) The terminal console can fail when a fetch finishes without its panes there | dispatch | - |
| P3 | bug | [#180](https://github.com/areed145/relay/issues/180) Removing every route and adding some back can page what an older Relay left behind | relay | Phase 1: Relay core |
| P3 | bug | [sigint#180](https://github.com/areed145/sigint/issues/180) A fault labeled while it goes on is only left out up to that moment | sigint | - |
| P3 | bug | [sigint#182](https://github.com/areed145/sigint/issues/182) Taking a label back doesn't reach the monitor | sigint | - |
| P3 | bug | [sigint#186](https://github.com/areed145/sigint/issues/186) Planned work that ends in the same moment as the mode changes back isn't held back | sigint | - |
| P3 | bug | [sigint#200](https://github.com/areed145/sigint/issues/200) Trends of a site with its own historian miss readings that no alarm watches | sigint | - |
| P3 | bug | [#204](https://github.com/areed145/relay/issues/204) A push to any branch cancels the docs publish for main | relay | Shared foundations |
| P3 | bug | [conn#209](https://github.com/areed145/conn/issues/209) "Your Accept didn't go through" can show while it is still going | conn | - |
| P3 | bug | [conn#233](https://github.com/areed145/conn/issues/233) A passing refusal while Conn looks at the last save can make an alarm twice | conn | - |
| P3 | bug | [#247](https://github.com/areed145/relay/issues/247) A mode delivered again from a clock that is ahead can win over a newer one | - | Phase 2: Lattice and Sigint on Relay |
| P3 | bug | [#270](https://github.com/areed145/relay/issues/270) The home compose file's ha-registry service can't be built | stack | Home on Ops OS |
| P3 | bug | [#301](https://github.com/areed145/relay/issues/301) Rare cases that the piece watch still gets wrong | stack | Shared foundations |
| P3 | bug | [#314](https://github.com/areed145/relay/issues/314) Simulated day: stopping InfluxDB may page 'Sigint stopped' on some runs | relay | Shared foundations |
| P3 | bug | [#366](https://github.com/areed145/relay/issues/366) A console test fails on a slow machine: test_messages_follow_hold_the_selection_and_filter | relay | Phase 1: Relay core |
| P3 | bug | [#397](https://github.com/areed145/relay/issues/397) deploy/nats/leaf.conf doesn't start on NATS 2.10.0 | relay | Phase 1: Relay core |
| P3 | bug | [#409](https://github.com/areed145/relay/issues/409) A test of how people are reached fails when two stamps share a millisecond | relay | Shared foundations |
| P3 | bug | [#425](https://github.com/areed145/relay/issues/425) A drill that fails to start leaves NATS and Lattice running, and the next run reads their state | relay | Drill fixes |
| P3 | bug | [#568](https://github.com/areed145/relay/issues/568) Consoles: a tap on the project picker's key does nothing, only one on the name | conn, dispatch, helm, relay, seer, sigint | Three projects, one Ops OS |
| P3 | bug | [#572](https://github.com/areed145/relay/issues/572) Terminal console: live messages that arrive while it closes raise NoMatches | relay | Phase 1: Relay core |
| P3 | bug | [#706](https://github.com/areed145/relay/issues/706) The simulator stops when the historian takes longer than a second | relay | Three projects, one Ops OS |
| P3 | bug | [#715](https://github.com/areed145/relay/issues/715) A test of the site keys fails now and then with nothing wrong | relay | Phase 1: Relay core |
| P3 | bug | [#732](https://github.com/areed145/relay/issues/732) Closing the terminal console while it reads can raise an IndexError | relay | Shared foundations |
| P3 | bug | [#774](https://github.com/areed145/relay/issues/774) add-site: try an earlier change to the hub's Relay config before loading it | relay | - |

## Epics

One epic per fix pattern; the findings it fixes are its sub-issues, and it is done when they are.

| Priority | Epic | Sub-issues done | Phase |
|---|---|---|---|
| P1 | [#123](https://github.com/areed145/relay/issues/123) Epic: Approval authority | 1 of 3 | Drill fixes |
| P1 | [#124](https://github.com/areed145/relay/issues/124) Epic: Site liveness | 3 of 5 | Drill fixes |
| P1 | [#450](https://github.com/areed145/relay/issues/450) Epic: Several projects on one Ops OS, kept apart | 16 of 18 | Three projects, one Ops OS |
| P2 | [#506](https://github.com/areed145/relay/issues/506) Epic: Ops OS replaces Fuzer | 1 of 34 | Phase 4: Ops OS replaces Fuzer |
| P2 | [#720](https://github.com/areed145/relay/issues/720) Epic: Conn with a Grafana of its own, as one site | 3 of 6 | Phase 7: Conn |

## Phases

| Phase | Done when | Issues closed |
|---|---|---|
| [Drill fixes](https://github.com/areed145/relay/milestone/10) | Every drill in relay/drill/ passes, with each finding they raised turned into a check | 24 of 29 |
| [Phase 1: Relay core](https://github.com/areed145/relay/milestone/1) | Home Assistant events from both houses reach the hub and survive a link drop | 8 of 22 |
| [Phase 2: Lattice and Sigint on Relay](https://github.com/areed145/relay/milestone/2) | A Sigint alert and a Lattice merge show in Relay's console with the right entity ids, and one alert runs end to end in the stack test | 18 of 21 |
| [Phase 3: Dispatch](https://github.com/areed145/relay/milestone/3) | A Sigint alert opens a triage case at home, and the case closes when the alert clears | 17 of 29 |
| [Phase 5: Helm](https://github.com/areed145/relay/milestone/5) | A light and a lock at the lake house change through Helm, the lock only after an approval | 10 of 18 |
| [Phase 6: Seer](https://github.com/areed145/relay/milestone/6) | Seer works a `diagnose` step on a real alert case at home, citing lessons | 4 of 23 |
| [Phase 7: Conn](https://github.com/areed145/relay/milestone/7) | The person on shift handles an alert, its case and a command from Conn at home | 13 of 22 |
| [Home on Ops OS](https://github.com/areed145/relay/milestone/9) | A simulated day on a copy of the lake's setup, then three real days in a row at the lake, with every alarm reaching a page and a closed case | 11 of 31 |
| [Shared foundations](https://github.com/areed145/relay/milestone/8) | Sign-in, paging, watching Ops OS, the home historian, systems of record, a simulation site and an alarm philosophy | 29 of 68 |
| [Three projects, one Ops OS](https://github.com/areed145/relay/milestone/11) | A house, an oilfield and an airport run on one set of components for four weeks, a synthetic upset at each work site every week, with none of it reaching a house, its phones or its measures, and each upset's findings filed | 41 of 65 |
| [Phase 4: Ops OS replaces Fuzer](https://github.com/areed145/relay/milestone/4) | Every kind of work Fuzer closes at Ocant, its made-up offshore field, closes on Ops OS, every row of the Replacing Fuzer page but 3D and contracts is done or dropped by a decision, and Fuzer's repository is archived | 11 of 59 |

## Issues by phase

Open issues in Relay's repo, each phase highest priority first.

### Drill fixes

| Priority | Type | Issue | Lands in |
|---|---|---|---|
| P1 | pattern | [#123](https://github.com/areed145/relay/issues/123) Epic: Approval authority | conn, helm, relay, seer, stack |
| P1 | pattern | [#124](https://github.com/areed145/relay/issues/124) Epic: Site liveness | dispatch, helm, relay, sigint |
| P2 | bug | [#376](https://github.com/areed145/relay/issues/376) Gas lift field: one failed well is said to take down the whole field | relay |
| P2 | gap | [#106](https://github.com/areed145/relay/issues/106) Generalize past the home: findings from the gas lift cascade drill | stack |
| P3 | bug | [#425](https://github.com/areed145/relay/issues/425) A drill that fails to start leaves NATS and Lattice running, and the next run reads their state | relay |

### Phase 1: Relay core

| Priority | Type | Issue | Lands in |
|---|---|---|---|
| P2 | bug | [#322](https://github.com/areed145/relay/issues/322) A house doesn't catch up after a link drop on nats-server 2.15 | relay |
| P2 | bug | [#775](https://github.com/areed145/relay/issues/775) test_a_key_is_made_kept_and_never_shown fails about one run in ten | - |
| P2 | feature | [#8](https://github.com/areed145/relay/issues/8) Run Relay at both houses | relay |
| P2 | feature | [#88](https://github.com/areed145/relay/issues/88) Relay as a mesh: no single hub | relay |
| P2 | gap | [#233](https://github.com/areed145/relay/issues/233) A house going quiet is forgotten after 7 days, and its case is not | relay |
| P3 | bug | [#180](https://github.com/areed145/relay/issues/180) Removing every route and adding some back can page what an older Relay left behind | relay |
| P3 | bug | [#366](https://github.com/areed145/relay/issues/366) A console test fails on a slow machine: test_messages_follow_hold_the_selection_and_filter | relay |
| P3 | bug | [#397](https://github.com/areed145/relay/issues/397) deploy/nats/leaf.conf doesn't start on NATS 2.10.0 | relay |
| P3 | bug | [#572](https://github.com/areed145/relay/issues/572) Terminal console: live messages that arrive while it closes raise NoMatches | relay |
| P3 | bug | [#715](https://github.com/areed145/relay/issues/715) A test of the site keys fails now and then with nothing wrong | relay |
| P3 | gap | [#377](https://github.com/areed145/relay/issues/377) Read a field that publishes Sparkplug B | relay |
| P3 | gap | [#398](https://github.com/areed145/relay/issues/398) Reading all last values takes one request per value | relay |
| P3 | gap | [#412](https://github.com/areed145/relay/issues/412) Read a control system's alarms that aren't tags | relay |
| P3 | gap | [#698](https://github.com/areed145/relay/issues/698) A site with its own key doesn't get what the hub decided about its alarms | relay |

### Phase 2: Lattice and Sigint on Relay

| Priority | Type | Issue | Lands in |
|---|---|---|---|
| P2 | feature | [#14](https://github.com/areed145/relay/issues/14) Version rules between pieces | relay |
| P3 | bug | [#247](https://github.com/areed145/relay/issues/247) A mode delivered again from a clock that is ahead can win over a newer one | - |
| P3 | gap | [#378](https://github.com/areed145/relay/issues/378) A mode read from a control system's tag lands on the tag, not the well | relay |

### Phase 3: Dispatch

| Priority | Type | Issue | Lands in |
|---|---|---|---|
| P2 | feature | [#53](https://github.com/areed145/relay/issues/53) Playbooks: decisions made ahead of time | dispatch, seer |
| P2 | gap | [#657](https://github.com/areed145/relay/issues/657) Shelve or put off an alarm that no alarm record covers | dispatch, sigint |
| P3 | feature | [#16](https://github.com/areed145/relay/issues/16) BPMN process type | dispatch |
| P3 | feature | [#55](https://github.com/areed145/relay/issues/55) Incident roles and severity | dispatch |
| P3 | feature | [#73](https://github.com/areed145/relay/issues/73) Decision tables (DMN) for playbooks | dispatch |
| P3 | feature | [#85](https://github.com/areed145/relay/issues/85) Case lifecycle: statuses, timestamps and the post-incident flow | conn, dispatch |
| P3 | feature | [#86](https://github.com/areed145/relay/issues/86) Status updates to the people affected | conn, dispatch, relay |
| P3 | feature | [#90](https://github.com/areed145/relay/issues/90) One task status vocabulary and capability catalogs | dispatch, helm |
| P3 | feature | [#91](https://github.com/areed145/relay/issues/91) Intent on playbooks and cases | dispatch, seer |
| P3 | feature | [#92](https://github.com/areed145/relay/issues/92) Critical information requirements | conn, dispatch |
| P3 | feature | [#93](https://github.com/areed145/relay/issues/93) A battle rhythm: briefs on a schedule | conn, dispatch, seer |
| P3 | gap | [#747](https://github.com/areed145/relay/issues/747) Let an outsider into one case with a link that expires | conn, dispatch |

### Phase 5: Helm

| Priority | Type | Issue | Lands in |
|---|---|---|---|
| P2 | feature | [#19](https://github.com/areed145/relay/issues/19) Home Assistant adapter at the lake house | helm |
| P3 | feature | [#21](https://github.com/areed145/relay/issues/21) State interlock from Relay | helm |
| P3 | feature | [#22](https://github.com/areed145/relay/issues/22) Command requests over Relay | helm |
| P3 | feature | [#23](https://github.com/areed145/relay/issues/23) Approvals as Dispatch tasks and in Conn | conn, dispatch, helm |
| P3 | feature | [#25](https://github.com/areed145/relay/issues/25) OPC UA write adapter at work | helm |
| P3 | feature | [#57](https://github.com/areed145/relay/issues/57) Respect manual and local control | helm |
| P3 | gap | [#102](https://github.com/areed145/relay/issues/102) Helm at a work site: an industrial adapter, live permissives, grouped commands | helm |
| P3 | feature | [#249](https://github.com/areed145/relay/issues/249) Change a site's operating mode from Conn, through Helm | - |

### Phase 6: Seer

| Priority | Type | Issue | Lands in |
|---|---|---|---|
| P1 | feature | [#28](https://github.com/areed145/relay/issues/28) Propose lessons from closed cases | seer |
| P1 | feature | [#599](https://github.com/areed145/relay/issues/599) Keep what is known about a thing, drafted by Seer and approved by a person | seer |
| P1 | feature | [#637](https://github.com/areed145/relay/issues/637) Methods for a home: freezing pipes, heating against the weather, watering | seer |
| P2 | feature | [#82](https://github.com/areed145/relay/issues/82) Documents linked to entities | lattice, seer |
| P2 | feature | [#600](https://github.com/areed145/relay/issues/600) Raise an alarm on what a method works out | seer, sigint |
| P2 | feature | [#601](https://github.com/areed145/relay/issues/601) Let a method find its curve, limits and failures by itself | seer |
| P2 | feature | [#639](https://github.com/areed145/relay/issues/639) More methods for homes and airports | seer |
| P3 | feature | [#26](https://github.com/areed145/relay/issues/26) Lattice MCP server | lattice |
| P3 | feature | [#27](https://github.com/areed145/relay/issues/27) Run Seer's tool loop against the real pieces | seer |
| P3 | feature | [#29](https://github.com/areed145/relay/issues/29) Embeddings retrieval and document readers | seer |
| P3 | feature | [#30](https://github.com/areed145/relay/issues/30) Seer evals | seer |
| P3 | feature | [#31](https://github.com/areed145/relay/issues/31) Run Seer at home | seer |
| P3 | feature | [#58](https://github.com/areed145/relay/issues/58) Answers that show evidence, confidence and the rule used | seer |
| P3 | feature | [#67](https://github.com/areed145/relay/issues/67) Seer starts investigating when a case opens | dispatch, seer |
| P3 | feature | [#74](https://github.com/areed145/relay/issues/74) Graduated autonomy per decision type | dispatch, helm, seer |
| P3 | feature | [#79](https://github.com/areed145/relay/issues/79) Seer proposes typed actions, staged for review | conn, dispatch, seer |
| P3 | feature | [#219](https://github.com/areed145/relay/issues/219) Seer can use a model on the local network | seer |
| P3 | feature | [#438](https://github.com/areed145/relay/issues/438) Lessons and lists still show a retired thing by its bare id | conn, seer |
| P3 | feature | [#673](https://github.com/areed145/relay/issues/673) Methods for the offshore field | seer |

### Phase 7: Conn

| Priority | Type | Issue | Lands in |
|---|---|---|---|
| P2 | pattern | [#720](https://github.com/areed145/relay/issues/720) Epic: Conn with a Grafana of its own, as one site | conn, sigint, stack |
| P2 | feature | [#729](https://github.com/areed145/relay/issues/729) Conn starts a Grafana of its own | conn, stack |
| P2 | gap | [#746](https://github.com/areed145/relay/issues/746) A still from the nearest camera on a case | conn, lattice, stack |
| P3 | feature | [#32](https://github.com/areed145/relay/issues/32) Entities in Conn | conn |
| P3 | feature | [#60](https://github.com/areed145/relay/issues/60) Screens for the abnormal (ISA-101) | conn |
| P3 | gap | [#360](https://github.com/areed145/relay/issues/360) Say when a list of cases is cut short | conn |
| P3 | gap | [#705](https://github.com/areed145/relay/issues/705) What Sigint expects belongs in the next 12 hours too | conn, sigint |
| P3 | feature | [#730](https://github.com/areed145/relay/issues/730) Charts on cases and places, cases on the dashboards, and views for the synthetic sites | conn, sigint |
| P3 | feature | [#760](https://github.com/areed145/relay/issues/760) Move the homes' Trends views to Conn's Grafana | conn, stack |

### Home on Ops OS

| Priority | Type | Issue | Lands in |
|---|---|---|---|
| P2 | feature | [#65](https://github.com/areed145/relay/issues/65) The first ten home alarms | sigint, stack |
| P2 | feature | [#66](https://github.com/areed145/relay/issues/66) The home test: a simulated day, then three real days at the lake | stack |
| P2 | gap | [#201](https://github.com/areed145/relay/issues/201) Keep the lake house's live setup in Git | stack |
| P2 | feature | [#213](https://github.com/areed145/relay/issues/213) Lattice replaces the homelab entity service | lattice, stack |
| P2 | feature | [#217](https://github.com/areed145/relay/issues/217) Turn off a Home Assistant notification once its Ops OS alarm is proven | stack |
| P2 | feature | [#263](https://github.com/areed145/relay/issues/263) Conn from anywhere: conn.kk6gpv.net behind Cloudflare Access | conn, relay, stack |
| P2 | gap | [#647](https://github.com/areed145/relay/issues/647) Hewie says when the whole lake server is gone | relay, stack |
| P2 | feature | [#650](https://github.com/areed145/relay/issues/650) Turn on the wall power alarm at the lake | sigint, stack |
| P2 | gap | [#666](https://github.com/areed145/relay/issues/666) Install notes, putting an alarm off and cases that wait at the lake | conn, dispatch, stack |
| P2 | gap | [#701](https://github.com/areed145/relay/issues/701) Say that the page from the other house can't reach the phone before the lake is gone | relay |
| P2 | gap | [#721](https://github.com/areed145/relay/issues/721) Grafana's alert rules watch the homes beside Sigint, and open no case | sigint, stack |
| P3 | bug | [#270](https://github.com/areed145/relay/issues/270) The home compose file's ha-registry service can't be built | stack |
| P3 | gap | [#218](https://github.com/areed145/relay/issues/218) Add the lake house's front door lock to Home Assistant | stack |
| P3 | feature | [#264](https://github.com/areed145/relay/issues/264) The other consoles from anywhere, one at a time behind Cloudflare Access | dispatch, lattice, relay, sigint, stack |
| P3 | gap | [#330](https://github.com/areed145/relay/issues/330) Say when a device the wall power alarm needs has been unplugged for a day | stack |
| P3 | feature | [#648](https://github.com/areed145/relay/issues/648) Hewie works its own cases and pages while it is cut off from the lake | stack |
| P3 | feature | [#649](https://github.com/areed145/relay/issues/649) Load Hewie into Lattice every 10 minutes, as the lake is | lattice, stack |
| P3 | feature | [#704](https://github.com/areed145/relay/issues/704) Weather warnings for the houses in the next 12 hours | relay |
| P3 | gap | [#722](https://github.com/areed145/relay/issues/722) The homes' readings from before Ops OS are only in the homelab's historian | sigint, stack |
| P3 | gap | [#726](https://github.com/areed145/relay/issues/726) A power cut at a house isn't over until its devices are back | dispatch, lattice, sigint, stack |

### Shared foundations

| Priority | Type | Issue | Lands in |
|---|---|---|---|
| P1 | feature | [#35](https://github.com/areed145/relay/issues/35) Shared sign-in across the pieces | conn, dispatch, helm, relay, stack |
| P2 | bug | [#131](https://github.com/areed145/relay/issues/131) make lint fails on main in all seven repos: ruff format --check | conn, dispatch, helm, lattice, relay, seer, sigint |
| P2 | bug | [#210](https://github.com/areed145/relay/issues/210) Pager: a service that takes the connection and then goes silent | relay |
| P2 | bug | [#414](https://github.com/areed145/relay/issues/414) A signed-in person's token crosses the broker when Dispatch passes a step to a site | dispatch |
| P2 | bug | [#448](https://github.com/areed145/relay/issues/448) A plain build of Sigint, Helm, Dispatch or Seer takes whatever Relay client is on main that day | dispatch, helm, seer, sigint |
| P2 | bug | [#537](https://github.com/areed145/relay/issues/537) The automatic review finds nothing, may not say so, and fails | relay |
| P2 | bug | [#710](https://github.com/areed145/relay/issues/710) test_a_key_is_made_kept_and_never_shown fails about one run in ten | relay |
| P2 | feature | [#403](https://github.com/areed145/relay/issues/403) Drop the old names once every site has the new ones | conn, seer, sigint |
| P2 | feature | [#723](https://github.com/areed145/relay/issues/723) Badge: one piece for who is acting, with Pocket ID for passkeys | conn, dispatch, helm, stack |
| P2 | feature | [#737](https://github.com/areed145/relay/issues/737) A standard gateway: one Caddy setup that gives each piece a name | relay |
| P2 | gap | [#744](https://github.com/areed145/relay/issues/744) Rebuild all of Ops OS from a backup, on an empty machine | relay, stack |
| P2 | gap | [#748](https://github.com/areed145/relay/issues/748) A tag and a second person before a protection is turned off | conn, dispatch, helm, sigint |
| P2 | gap | [#749](https://github.com/areed145/relay/issues/749) Open a case when Ops OS itself is misused | conn, dispatch, helm, relay, sigint |
| P3 | bug | [#204](https://github.com/areed145/relay/issues/204) A push to any branch cancels the docs publish for main | relay |
| P3 | bug | [#301](https://github.com/areed145/relay/issues/301) Rare cases that the piece watch still gets wrong | stack |
| P3 | bug | [#314](https://github.com/areed145/relay/issues/314) Simulated day: stopping InfluxDB may page 'Sigint stopped' on some runs | relay |
| P3 | bug | [#409](https://github.com/areed145/relay/issues/409) A test of how people are reached fails when two stamps share a millisecond | relay |
| P3 | bug | [#732](https://github.com/areed145/relay/issues/732) Closing the terminal console while it reads can raise an IndexError | relay |
| P3 | feature | [#39](https://github.com/areed145/relay/issues/39) Connectors to systems of record | dispatch |
| P3 | feature | [#75](https://github.com/areed145/relay/issues/75) Person actions as typed verbs | conn, relay |
| P3 | feature | [#80](https://github.com/areed145/relay/issues/80) Agent identities and scopes | relay, seer, stack |
| P3 | feature | [#83](https://github.com/areed145/relay/issues/83) Lattice and Sigint as standard Ops OS pieces | lattice, sigint, stack |
| P3 | feature | [#89](https://github.com/areed145/relay/issues/89) Every site runs the loop disconnected | conn, dispatch, helm, relay, stack |
| P3 | gap | [#152](https://github.com/areed145/relay/issues/152) The lake drill's compose file starts second copies of Lattice, Dispatch and Conn | relay |
| P3 | gap | [#177](https://github.com/areed145/relay/issues/177) onboard.py --check can't tell that a Lattice token may not write | - |
| P3 | feature | [#205](https://github.com/areed145/relay/issues/205) Page by text or phone call | relay |
| P3 | gap | [#228](https://github.com/areed145/relay/issues/228) Conventions: say what /healthz answers when a piece's own worker has ended | - |
| P3 | ? | [#266](https://github.com/areed145/relay/issues/266) Docs: a producer's refused message is a dead letter too | - |
| P3 | feature | [#267](https://github.com/areed145/relay/issues/267) Review Ops OS after 30 days at both houses (in the background) | stack |
| P3 | feature | [#287](https://github.com/areed145/relay/issues/287) Simulated day: a flood of alerts, and a disk that fills | relay |
| P3 | gap | [#293](https://github.com/areed145/relay/issues/293) Say when a piece falls behind, not only when it stops | stack |
| P3 | gap | [#651](https://github.com/areed145/relay/issues/651) Choose a license for the public repositories | relay |
| P3 | gap | [#658](https://github.com/areed145/relay/issues/658) Pause my own pages for a while, instead of removing the phone | conn, dispatch, relay |
| P3 | gap | [#659](https://github.com/areed145/relay/issues/659) Pause the watch on one piece for planned work | conn, relay |
| P3 | gap | [#697](https://github.com/areed145/relay/issues/697) The shared kit tests on NATS 2.12.3, and the hub needs 2.14.10 | relay |
| P3 | feature | [#738](https://github.com/areed145/relay/issues/738) Agents reach each piece's MCP server through the gateway | relay |
| P3 | feature | [#752](https://github.com/areed145/relay/issues/752) Badge: real people, from where they sign in | dispatch, stack |
| P3 | feature | [#753](https://github.com/areed145/relay/issues/753) Conn: one page for people and agents | conn, stack |
| P3 | feature | [#754](https://github.com/areed145/relay/issues/754) Badge: projects and qualifications | dispatch, helm, stack |

### Three projects, one Ops OS

| Priority | Type | Issue | Lands in |
|---|---|---|---|
| P1 | pattern | [#450](https://github.com/areed145/relay/issues/450) Epic: Several projects on one Ops OS, kept apart | conn, dispatch, helm, lattice, relay, seer, sigint |
| P2 | gap | [#454](https://github.com/areed145/relay/issues/454) Two projects can't use the same name for a role, a rule or a process | dispatch, relay |
| P2 | gap | [#457](https://github.com/areed145/relay/issues/457) Measures and lessons are counted over every project together | conn, dispatch, helm, seer, sigint |
| P2 | feature | [#461](https://github.com/areed145/relay/issues/461) The synthetic oilfield | relay, stack |
| P2 | feature | [#462](https://github.com/areed145/relay/issues/462) The synthetic airport | relay, stack |
| P2 | feature | [#463](https://github.com/areed145/relay/issues/463) Each week's upset ends in an improvement that isn't about its domain | relay, stack |
| P2 | feature | [#464](https://github.com/areed145/relay/issues/464) Put the synthetic oilfield and airport beside the homes at the lake | stack |
| P2 | feature | [#470](https://github.com/areed145/relay/issues/470) Carry records that start and end, such as a work order or a flight | relay |
| P2 | gap | [#503](https://github.com/areed145/relay/issues/503) At the synthetic airport nobody can approve what the duty manager asks for | - |
| P2 | gap | [#629](https://github.com/areed145/relay/issues/629) What a failure reaches depends on which valves and breakers are open | relay, stack |
| P2 | gap | [#630](https://github.com/areed145/relay/issues/630) Start a whole facility again as one approved sequence | relay, stack |
| P2 | feature | [#632](https://github.com/areed145/relay/issues/632) A synthetic offshore field: Ocant | relay, stack |
| P2 | feature | [#695](https://github.com/areed145/relay/issues/695) Run the offshore field beside the homes | relay, stack |
| P2 | feature | [#696](https://github.com/areed145/relay/issues/696) The offshore field's drawing, procedures and lists for Dossier | relay, stack |
| P2 | gap | [#745](https://github.com/areed145/relay/issues/745) Practice an upset: start it from Conn, see how you did, do it again | conn, relay |
| P3 | bug | [#568](https://github.com/areed145/relay/issues/568) Consoles: a tap on the project picker's key does nothing, only one on the name | conn, dispatch, helm, relay, seer, sigint |
| P3 | bug | [#706](https://github.com/areed145/relay/issues/706) The simulator stops when the historian takes longer than a second | relay |
| P3 | gap | [#489](https://github.com/areed145/relay/issues/489) A synthetic site can't leave a word out of a step | relay |
| P3 | gap | [#605](https://github.com/areed145/relay/issues/605) Nobody is told when a site's traffic sensor stops | relay, stack |
| P3 | gap | [#631](https://github.com/areed145/relay/issues/631) Places on several levels: decks, floors | relay, stack |
| P3 | feature | [#633](https://github.com/areed145/relay/issues/633) Mark an exercise beside its project's name in every terminal console | - |
| P3 | gap | [#660](https://github.com/areed145/relay/issues/660) The oilfield can open one well, not only a whole pad | helm |
| P3 | gap | [#725](https://github.com/areed145/relay/issues/725) Count who is accounted for when a place is cleared | conn, dispatch |
| P3 | gap | [#727](https://github.com/areed145/relay/issues/727) Look three days ahead, for a storm or a hard freeze | conn, relay |

### Phase 4: Ops OS replaces Fuzer

| Priority | Type | Issue | Lands in |
|---|---|---|---|
| P1 | feature | [#508](https://github.com/areed145/relay/issues/508) Load records from other systems on a schedule, and hold a bad load | stack |
| P1 | feature | [#514](https://github.com/areed145/relay/issues/514) A register of calculations, each with its standard and its limits | seer |
| P1 | feature | [#589](https://github.com/areed145/relay/issues/589) Show what the documents say about a case's things | conn, seer, stack |
| P2 | pattern | [#506](https://github.com/areed145/relay/issues/506) Epic: Ops OS replaces Fuzer | relay |
| P2 | feature | [#512](https://github.com/areed145/relay/issues/512) An oil and gas pack, outside the pieces | dispatch, lattice, seer, sigint |
| P2 | feature | [#513](https://github.com/areed145/relay/issues/513) Give the synthetic oilfield the records Fuzer's made-up facilities have | relay, stack |
| P2 | feature | [#519](https://github.com/areed145/relay/issues/519) One plan of the work ahead, on the cases themselves | conn, dispatch |
| P2 | feature | [#523](https://github.com/areed145/relay/issues/523) Do a field job on a phone with no signal | conn, dispatch |
| P2 | feature | [#531](https://github.com/areed145/relay/issues/531) Maps, networks and drawings with live work on them | conn, lattice |
| P2 | feature | [#532](https://github.com/areed145/relay/issues/532) Read drawings, datasheets and curves | lattice, stack |
| P2 | gap | [#588](https://github.com/areed145/relay/issues/588) Make Ops OS eight pieces in the shared pages, tools and dev kit | stack |
| P2 | gap | [#593](https://github.com/areed145/relay/issues/593) Give Dossier a sign-in, and say who may read which project | stack |
| P2 | feature | [#610](https://github.com/areed145/relay/issues/610) Dossier reads SQL Server and Oracle tables | - |
| P2 | feature | [#611](https://github.com/areed145/relay/issues/611) Dossier reads DXF and DEXPI drawings | - |
| P2 | feature | [#612](https://github.com/areed145/relay/issues/612) Dossier reads KML and GeoPackage | - |
| P2 | feature | [#672](https://github.com/areed145/relay/issues/672) Leave an option out of the comparison when Helm would refuse its command | conn, helm, seer |
| P2 | gap | [#674](https://github.com/areed145/relay/issues/674) A decline needs years of daily rates, and history ends at 31 days | sigint, stack |
| P2 | feature | [#784](https://github.com/areed145/relay/issues/784) Start work at a set time: routines in Dispatch | dispatch |
| P3 | feature | [#18](https://github.com/areed145/relay/issues/18) Fuzer's processes as a Dispatch process pack | dispatch |
| P3 | feature | [#509](https://github.com/areed145/relay/issues/509) Match records to things with a measured confidence | lattice |
| P3 | feature | [#510](https://github.com/areed145/relay/issues/510) Problems with data arrive as cases | conn, dispatch, lattice |
| P3 | feature | [#511](https://github.com/areed145/relay/issues/511) Write to another system only what a person approved | conn, dispatch |
| P3 | feature | [#515](https://github.com/areed145/relay/issues/515) Carry over Fuzer's detectors, scored on known upsets | sigint |
| P3 | feature | [#516](https://github.com/areed145/relay/issues/516) Raise work from a record: a date that passed, or two records that disagree | dispatch, sigint |
| P3 | feature | [#517](https://github.com/areed145/relay/issues/517) Production, lost production and wells | conn, seer, sigint |
| P3 | feature | [#518](https://github.com/areed145/relay/issues/518) Equipment health, reliability and integrity | conn, seer, sigint |
| P3 | feature | [#520](https://github.com/areed145/relay/issues/520) Crews, shared resources and clashes on the plan | conn, dispatch |
| P3 | feature | [#521](https://github.com/areed145/relay/issues/521) Say what a job is still waiting for before anyone is sent | conn, dispatch |
| P3 | feature | [#522](https://github.com/areed145/relay/issues/522) Show what protection is out of service, before anyone acts | conn, dispatch, helm, seer |
| P3 | feature | [#524](https://github.com/areed145/relay/issues/524) Rounds and other work that repeats | conn, dispatch |
| P3 | feature | [#525](https://github.com/areed145/relay/issues/525) Compare the options on a case, and replan when something breaks | conn, dispatch, seer |
| P3 | feature | [#526](https://github.com/areed145/relay/issues/526) A message in plain words becomes a case about the right thing | conn, dispatch, relay, seer |
| P3 | feature | [#527](https://github.com/areed145/relay/issues/527) Close a case with what it was, what fixed it, and whether that held | conn, dispatch, seer |
| P3 | feature | [#528](https://github.com/areed145/relay/issues/528) One register of measures, compared across sites and against a target | conn, dispatch, helm, sigint |
| P3 | feature | [#529](https://github.com/areed145/relay/issues/529) Reports that a person signs | conn, dispatch, seer |
| P3 | feature | [#530](https://github.com/areed145/relay/issues/530) An engineer's view of a thing: grouped trends, events beneath, and studies | conn, sigint |
| P3 | feature | [#533](https://github.com/areed145/relay/issues/533) Skills for Seer, each with a score | seer |
| P3 | feature | [#534](https://github.com/areed145/relay/issues/534) One standard way of working for several sites, with named differences | conn, dispatch, helm, relay, sigint |
| P3 | feature | [#535](https://github.com/areed145/relay/issues/535) Close every kind of work Fuzer closes, then retire Fuzer | relay, stack |
| P3 | feature | [#592](https://github.com/areed145/relay/issues/592) Read scanned drawings and photos with a model, once its cost is agreed | stack |
| P3 | feature | [#613](https://github.com/areed145/relay/issues/613) Dossier reads an airport's AIXM data | - |
| P3 | feature | [#614](https://github.com/areed145/relay/issues/614) Dossier reads saved email and its attachments | - |
| P3 | feature | [#668](https://github.com/areed145/relay/issues/668) Compare what an option was expected to take and cost with what it took | dispatch, seer |
| P3 | feature | [#669](https://github.com/areed145/relay/issues/669) Let an option end only part of the loss, or start it later | dispatch, seer |
| P3 | feature | [#770](https://github.com/areed145/relay/issues/770) What an outage costs the customers it hits | dispatch, seer, stack |
| P3 | feature | [#771](https://github.com/areed145/relay/issues/771) A 3D view of a site, drawn from what Lattice knows | conn, lattice |
| P3 | feature | [#772](https://github.com/areed145/relay/issues/772) Say how each process is doing, and where its work waits | conn, dispatch |
| P3 | gap | [#773](https://github.com/areed145/relay/issues/773) No limit on how many sent events Dispatch, Helm and Seer keep | dispatch, helm, seer |

### No phase yet

| Priority | Type | Issue | Lands in |
|---|---|---|---|
| P1 | bug | [#765](https://github.com/areed145/relay/issues/765) A site on a new machine: the hub skips its first messages, and nobody is told | relay |
| P1 | ? | [#782](https://github.com/areed145/relay/issues/782) Reading every value of a busy hub takes 1.5 seconds | relay |
| P2 | bug | [#758](https://github.com/areed145/relay/issues/758) The site key test fails by chance, about one run in ten | relay |
| P2 | bug | [#768](https://github.com/areed145/relay/issues/768) The pad drill once gave up waiting for Seer's brief | seer |
| P2 | bug | [#778](https://github.com/areed145/relay/issues/778) A hub on a new machine: its sites skip its first messages | relay |
| P2 | gap | [#716](https://github.com/areed145/relay/issues/716) Run a new image once against its mounted files before swapping it in | relay |
| P2 | feature | [#733](https://github.com/areed145/relay/issues/733) Release all the pieces together: one list of versions that passed the drills | relay, stack |
| P2 | gap | [#761](https://github.com/areed145/relay/issues/761) The developer kit, the conventions checker and releases know Badge | - |
| P2 | feature | [#762](https://github.com/areed145/relay/issues/762) Run Badge at the lake, and give it the oilfield's ten | - |
| P2 | gap | [#783](https://github.com/areed145/relay/issues/783) Put Badge in the release, once its repository can be read | relay, stack |
| P3 | bug | [#774](https://github.com/areed145/relay/issues/774) add-site: try an earlier change to the hub's Relay config before loading it | relay |
| P3 | gap | [#719](https://github.com/areed145/relay/issues/719) A copied site key can stop the hub from copying that site, unseen | relay |
| P3 | feature | [#735](https://github.com/areed145/relay/issues/735) The site bundle's other two sizes: a site that works alone, and a hub | relay, stack |
| P3 | feature | [#736](https://github.com/areed145/relay/issues/736) Sites follow releases, and Conn shows which one each site runs | relay, stack |
| P3 | gap | [#740](https://github.com/areed145/relay/issues/740) The /release skill says that a tag publishes an image | relay, stack |

## Each piece's own backlog

Work inside one piece that no Ops OS phase waits on stays in that piece's repo.

| Repo | Open | P0 and P1 | Needs triage |
|---|---|---|---|
| [lattice](https://github.com/areed145/lattice/issues) | 36 | 0 | 0 |
| [sigint](https://github.com/areed145/sigint/issues) | 25 | 0 | 0 |
| [dispatch](https://github.com/areed145/dispatch/issues) | 22 | 0 | 0 |
| [helm](https://github.com/areed145/helm/issues) | 6 | 0 | 0 |
| [seer](https://github.com/areed145/seer/issues) | 6 | 0 | 0 |
| [conn](https://github.com/areed145/conn/issues) | 12 | 1 | 3 |

## Needs triage

Open issues without a type or a priority (or, in Relay's repo, a phase):

- [#266](https://github.com/areed145/relay/issues/266) Docs: a producer's refused message is a dead letter too
- [#716](https://github.com/areed145/relay/issues/716) Run a new image once against its mounted files before swapping it in
- [#719](https://github.com/areed145/relay/issues/719) A copied site key can stop the hub from copying that site, unseen
- [#733](https://github.com/areed145/relay/issues/733) Release all the pieces together: one list of versions that passed the drills
- [#735](https://github.com/areed145/relay/issues/735) The site bundle's other two sizes: a site that works alone, and a hub
- [#736](https://github.com/areed145/relay/issues/736) Sites follow releases, and Conn shows which one each site runs
- [#740](https://github.com/areed145/relay/issues/740) The /release skill says that a tag publishes an image
- [#758](https://github.com/areed145/relay/issues/758) The site key test fails by chance, about one run in ten
- [#761](https://github.com/areed145/relay/issues/761) The developer kit, the conventions checker and releases know Badge
- [#762](https://github.com/areed145/relay/issues/762) Run Badge at the lake, and give it the oilfield's ten
- [#765](https://github.com/areed145/relay/issues/765) A site on a new machine: the hub skips its first messages, and nobody is told
- [#768](https://github.com/areed145/relay/issues/768) The pad drill once gave up waiting for Seer's brief
- [#774](https://github.com/areed145/relay/issues/774) add-site: try an earlier change to the hub's Relay config before loading it
- [#778](https://github.com/areed145/relay/issues/778) A hub on a new machine: its sites skip its first messages
- [#782](https://github.com/areed145/relay/issues/782) Reading every value of a busy hub takes 1.5 seconds
- [#783](https://github.com/areed145/relay/issues/783) Put Badge in the release, once its repository can be read
- [conn#116](https://github.com/areed145/conn/issues/116) Conn's lake config leaves out Seer, and the lake's script patches it in by its text
- [conn#305](https://github.com/areed145/conn/issues/305) The Readings view takes 10 to 18 seconds to fill in
- [conn#307](https://github.com/areed145/conn/issues/307) What the lake showed on the first page: search, narrow screens, sign-in and speed

<!-- backlog:end -->

## Where each piece stands

As of December 29, 2026, 6 AM Central, from the records of what was installed. Three words, kept apart: **built** is merged,
with its tests and drills passing; **installed** is on a house's own server; **on** is doing its job there. This is the one page that keeps
what runs at the lake: each piece's own roadmap points here.

Relay, Lattice, Sigint, Dispatch and Conn have been on at the lake house since December 22, and Helm since December 26. Relay is also on at
the second house, Hewie, since December 23, and passes what Hewie's Home Assistant says to the lake
([#8](https://github.com/areed145/relay/issues/8) is still open). Seer runs at the lake and waits for the key to its model. Dossier runs there since December 29.

| Piece | Built | At the lake house | Its roadmap |
|---|---|---|---|
| Lattice | Version 0.2; its own scale and governance phases are in its repo | On: knows both houses' devices, and loads the lake's again every 10 minutes | [Lattice](https://areed145.github.io/lattice/project/roadmap/) |
| Relay | Phase 1, tested across a link drop between pretend sites, and a key of its own for each site's link ([#690](https://github.com/areed145/relay/issues/690)), and a second link for the readings that catch up after an outage ([#689](https://github.com/areed145/relay/issues/689)) | On: the hub, with Hewie linked to it | [Relay](../project/roadmap.md) |
| Sigint | Version 0.1, with alarms made and changed in Conn | On: watches the lake's alarms and sends its alerts through Relay | [Sigint](https://areed145.github.io/sigint/project/roadmap/) |
| Dispatch | Cases, on call, processes, decisions, a look back on a big case, visits, notes with reminders, and several teams on one case | On: opens cases, pages, and pages again while an alarm stays on, and keeps notes. Visits are on for the synthetic airport only. Several teams on one case isn't installed | [Dispatch](https://areed145.github.io/dispatch/project/roadmap/) |
| Helm | Approvals, holds and confirmed commands | On: the lake's kitchen lights, and one light and the thermostat at Hewie, each with a person's yes | [Helm](https://areed145.github.io/helm/project/roadmap/) |
| Seer | Answers, lessons, investigations, ten methods and what is known about each thing; not yet tested against a real model | On, and set to Claude Sonnet with a monthly limit, but without its key: it gathers a case's facts and lists lessons, and can't answer. The methods are installed, the homes' three among them. Drafting lessons and pages about things is off | [Seer](https://areed145.github.io/seer/project/roadmap/) |
| Conn | Cases, alarms, processes, places, pages, commands, notes, methods, the map, the project picker and the next 12 hours | On: at home, and from anywhere behind Cloudflare Access. The next 12 hours isn't installed | [Conn](https://areed145.github.io/conn/project/roadmap/) |
| Dossier | A first version, for drawings, procedures, tables, maps and scans | On for the synthetic oilfield and airport, with their made-up papers. It has none of the homes' | [Dossier](https://areed145.github.io/dossier/project/roadmap/) |

The main things that are built, and how far each one is:

| What | Built | Installed | On | What is left |
|---|---|---|---|---|
| Control from Conn ([#19](https://github.com/areed145/relay/issues/19)) | Yes | Yes | Yes: both lights work, and the kitchen's were switched from outside the house, behind Cloudflare Access and the person's own sign-in, which Helm checks ([#265](https://github.com/areed145/relay/issues/265)); the thermostat hasn't been used yet | A lock behind an approval |
| Steps of their own for the lake's six common alarms ([#53](https://github.com/areed145/relay/issues/53)) | Yes | Yes | Yes, for five | The sixth, a power cut, waits for its alarm ([#650](https://github.com/areed145/relay/issues/650)); Seer citing the steps isn't built |
| A look back on each big case, whose lesson shows on the next one like it ([#59](https://github.com/areed145/relay/issues/59)) | Yes | Yes | The look back is, and hasn't been asked for yet: no big case has closed since. Seer doesn't learn from it there, so its lesson wouldn't show on the next case | Seer learning from it, and a model that drafts it |
| What a person decided on a case, and why ([#52](https://github.com/areed145/relay/issues/52)) | Yes | Yes | Yes | Nothing |
| A page when a piece of Ops OS stops ([#37](https://github.com/areed145/relay/issues/37)) | Yes | At the lake | At the lake | Hewie's part, which notices when the whole lake server is gone ([#647](https://github.com/areed145/relay/issues/647)). Adam has agreed to it |
| A site that works alone when its link is down ([#89](https://github.com/areed145/relay/issues/89)) | Yes, in the pad drill | No | No | A yes to set it up at Hewie ([#648](https://github.com/areed145/relay/issues/648)) |
| Seer's investigations ([#67](https://github.com/areed145/relay/issues/67)) | Yes, tested without a real model | Yes | For the homes' cases, with the facts only | The model's key, and a real case to judge it by ([#31](https://github.com/areed145/relay/issues/31)) |
| Sign-in shared by the pieces ([#35](https://github.com/areed145/relay/issues/35)) | In Conn, Helm, Dispatch and Sigint | At the lake | In Conn and Helm | Seer, Lattice and Relay's own API |
| One project at a time ([#550](https://github.com/areed145/relay/issues/550)) | Yes | Yes | Yes | Counting by project in Dispatch and Helm ([#457](https://github.com/areed145/relay/issues/457)) |
| Who is out at a place, and a page about somebody who misses a check-in ([#577](https://github.com/areed145/relay/issues/577)) | Yes, against made-up people | Yes | At the synthetic airport | Nothing for the homes, which keep it off. The oilfield gets it with the shale gas field |
| Notes with reminders, and putting an alarm off ([#580](https://github.com/areed145/relay/issues/580)) | Yes | Yes | Yes | A real reminder that comes on its day ([#666](https://github.com/areed145/relay/issues/666)) |
| A case that waits until things are back ([#578](https://github.com/areed145/relay/issues/578)), and what each option costs ([#635](https://github.com/areed145/relay/issues/635)) | Yes | Yes | No | The synthetic sites use them from their next update. The homes keep closing cases as before |
| Several teams on one case at once ([#579](https://github.com/areed145/relay/issues/579)) | Yes | No | No | The new Dispatch and Conn, then the airport's update |
| The next 12 hours on one page ([#581](https://github.com/areed145/relay/issues/581)) | Yes | No | No | The new Conn, and the synthetic sites' forecast, which comes with the shale gas field. Weather warnings for the houses wait for a yes ([#704](https://github.com/areed145/relay/issues/704)) |
| The oilfield as a shale gas field ([#626](https://github.com/areed145/relay/issues/626)) | Yes | No | No | A rehearsal on a copy of the lake's, and the updates that come before it |

## The path to running the home

The order the home gets there, from [Lessons](lessons.md). Home Assistant keeps devices, integrations, the operating
mode and every reflex that must work with the network down; Ops OS supervises and decides with the person.

1. **Sense:** Relay at both houses ([#8](https://github.com/areed145/relay/issues/8)), with liveness and quality
   ([#44](https://github.com/areed145/relay/issues/44)), last values ([#45](https://github.com/areed145/relay/issues/45))
   and the home historian ([#38](https://github.com/areed145/relay/issues/38)).
2. **Know what exists:** both houses' Home Assistant registries in Lattice ([#46](https://github.com/areed145/relay/issues/46)).
3. **Write the [alarm philosophy](alarm-philosophy.md) and the first ten alarms** ([#64](https://github.com/areed145/relay/issues/64),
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

Steps 1 to 7 and 9 are on at the lake, with parts left: a pull of the real link (step 1), a few alarms (step 3), the operating mode, which the lake's setup doesn't name yet (step 4), and a lock (step 7). Seer's
investigations (step 8) wait for the model's key, and the three real days (step 10) haven't been run: see
[Where each piece stands](#where-each-piece-stands).

## Beside the homes

Two synthetic projects, an oilfield and an airport, run on the same pieces as the homes since December 28, 2026, with an upset at each about once a week.
[Three projects, one Ops OS](projects.md) has the plan and its order. Every console can show one project at a time ([#550](https://github.com/areed145/relay/issues/550)), and this is on at the lake.

The oilfield is now built as a shale gas field onshore ([#626](https://github.com/areed145/relay/issues/626)); the lake still runs the older field with gas lift. The [offshore field](projects.md#then-an-offshore-field)
is Ocant, which Fuzer was tried on ([#743](https://github.com/areed145/relay/issues/743)): it has its world, its documents and records, a crew and seven upsets, and isn't at the lake yet ([#695](https://github.com/areed145/relay/issues/695)).

## After that: Fuzer

What Fuzer does for Ocant, its made-up offshore field, moves to Ops OS, and then Fuzer is retired. Its gas plant and its pipeline don't come over. [Replacing Fuzer](fuzer.md) has every capability,
where it goes, what is left behind and the order.
