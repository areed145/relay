# Replacing Fuzer

Fuzer is a separate application for an oil and gas operations center: its own register, detectors, cases, plan, agents and screens.
This page is the plan for Ops OS to do all of it, so that Fuzer can be retired. The work is epic [#506](https://github.com/areed145/relay/issues/506) and the phase
[Ops OS replaces Fuzer](https://github.com/areed145/relay/milestone/4). It is a plan: what it calls **built** was built for
the homes and the synthetic sites.

**Only Ocant comes over,** Fuzer's made-up offshore field ([#743](https://github.com/areed145/relay/issues/743)). Adam decided on January 1, 2027 that its gas plant, Kestrel Ridge, and its crude pipeline,
Harrier, don't. What only those two have is [left behind](#what-isnt-carried-over).

It was checked against Fuzer's code and docs as of December 17, 2026, and for Ocant again on January 1, 2027. Fuzer has 51 kinds of work, 37 detectors, 69 calculation
methods, 46 measures, 34 skills and mappings for 73 kinds of record. Ocant raises 50 of the 51 kinds of work.

## In short

- **The middle is built.** Readings, alarms, cases, on call, handover, approvals and a register of things are in Ops OS already.
- **One new piece, Dossier,** has what other systems and documents say: work orders, stock, permits and production volumes, and also drawings, datasheets,
  manuals and photos ([decision 24](../explanation/decisions/0024-the-eighth-piece-dossier.md)). It reads drawings, procedures, maps and tables, from PDF, Word, Excel, CSV and databases ([#587](https://github.com/areed145/relay/issues/587), [#608](https://github.com/areed145/relay/issues/608), [#609](https://github.com/areed145/relay/issues/609)). Most of the rest waits for more of it.
- **Engineering calculations go in Seer,** as methods that a model may pick and never does itself ([decision 25](../explanation/decisions/0025-seer-holds-the-methods.md)). Ten are written, against 69 in Fuzer ([#514](https://github.com/areed145/relay/issues/514)).
- **Planning goes in Dispatch and skills in Seer.** Neither needs a new piece. Both are decided ([decision 34](../explanation/decisions/0034-dispatch-holds-the-plan.md),
  [decision 35](../explanation/decisions/0035-seer-holds-the-skills.md)), and neither is built.
- **What only an oilfield needs goes in a pack** ([#512](https://github.com/areed145/relay/issues/512)), outside the pieces' code. A piece gains something only when at least two projects need it.

```mermaid
flowchart LR
  EXT[SAP, Maximo, P6, permits,<br/>lab, production accounting] --> REC[Dossier<br/>what the sources say]
  DOC[Drawings, datasheets, maps,<br/>manuals, photos] --> REC
  REC -- tags, names, connections --> LAT[Lattice]
  HIST[(Historian)] --> SIG[Sigint<br/>detection, forecasts]
  REC --> SIG & DIS[Dispatch<br/>cases, plan, routines]
  SIG -- alerts --> DIS
  LAT -.- SIG & DIS
  REC -- text to cite, curves --> SEER[Seer<br/>methods, skills, advice]
  SIG -- readings --> SEER
  SEER -- proposes --> DIS
  DIS -- approved changes --> EXT
  DIS --> CONN[Conn<br/>office and field]
  PACK[Oil and gas pack] -. configures .-> LAT & SIG & DIS & SEER
```

## Dossier

**It owns what a source says, and nothing about whether that is right, which thing it is, or what to do about it.** Why it is a piece of its own is in
[decision 24](../explanation/decisions/0024-the-eighth-piece-dossier.md).

It takes tables from other systems and files such as drawings, and gives facts, each with where it came from and how sure the reading is. A row in SAP
and a tag on a drawing are the same kind of thing: a claim by a source that has to be matched and may be wrong. So one piece holds bad loads, keeps old versions
and sends corrections back, for both.

A P&ID shows where the lines are:

| Step | Piece |
|---|---|
| Keep the drawing and its versions. Read its tags, lines, trip table and notes, each with its place on the sheet | Dossier |
| Say which pump `P-101` is, and keep "feeds V-200" once a person confirms it | Lattice |
| Keep a copy of its maker, model, serial number and rating, from the documents and tables that the site's setup names | Lattice |
| Show the trip setting on the drawing beside the limit that is watched, for a person to take or turn down | Dossier gives it, Sigint compares |
| Give a disagreement to somebody | Dispatch |
| Use the drawing to work out why the pump tripped | Seer |
| Show the drawing, with each tag to tap | Conn |

**Reading isn't reasoning.** Dossier reads a drawing from a drawing program without a model, recognizes the text on scans on its own computer, and will need a model only for the lines on a scanned drawing. Reading happens once for each version of a file, is scored against an answer key, and is never told what it ought
to find. Seer works on a question, with everything known. Its scope also rules out keeping a file.

**Skills are Seer's** ([decision 35](../explanation/decisions/0035-seer-holds-the-skills.md)). A skill says what to check, in what order, and how to weigh it. Seer runs, versions and scores it. Each sum it calls for is a method, also
in Seer. An alarm on a method's result will be Sigint's, from the same number ([#600](https://github.com/areed145/relay/issues/600)). The oil and gas ones are in the pack, `packs/oil-and-gas` in
the relay repo, which only the projects that name it are offered. It has seven methods so far, and no skills yet.

## Every capability, and where it goes

**General** is needed by at least two of the three projects. **Pack** is oil and gas only.

### Data and the register

| In Fuzer | Goes to | Kind | Today in Ops OS | Work |
|---|---|---|---|---|
| Loading from other systems: connections, mappings, schedules, quality checks, held loads, source scores | Dossier | General | Databases, Excel, CSV, versions and held loads are built ([#587](https://github.com/areed145/relay/issues/587)) | [#508](https://github.com/areed145/relay/issues/508) |
| Records with a start and an end, such as work orders and permits | Relay, as a message | General | Agreed, not built | [#470](https://github.com/areed145/relay/issues/470) |
| PI Web API and ADX readings | Sigint | General | Built | |
| Matching records to one thing, golden values, review, history | Lattice | General | Built; how sure a match is isn't measured | [#509](https://github.com/areed145/relay/issues/509) |
| Ontology, hierarchy, positions and installed equipment | Lattice | General | Built | |
| Which reading plays which part on a thing | Lattice and Sigint | General | Built in part: interfaces and tag maps | [sigint#22](https://github.com/areed145/sigint/issues/22) |
| What is missing about a thing, and criticality | Lattice | General | Missing | [#509](https://github.com/areed145/relay/issues/509) |
| Data problems as work for a data steward | Dispatch | General | Missing | [#510](https://github.com/areed145/relay/issues/510) |
| Drawings, datasheets, curves and manuals | Dossier, confirmed in Lattice | General | Drawings and procedures, as PDF, Word or a scan, are built, without a language model ([#587](https://github.com/areed145/relay/issues/587)) | [#592](https://github.com/areed145/relay/issues/592), [#532](https://github.com/areed145/relay/issues/532), [#29](https://github.com/areed145/relay/issues/29), [#82](https://github.com/areed145/relay/issues/82) |
| Well trajectories, completions and logs | Dossier, and Lattice for the parts | Pack | Missing | [#508](https://github.com/areed145/relay/issues/508), [#512](https://github.com/areed145/relay/issues/512) |
| Export to a lakehouse model | Lattice's export | General | JSON and CSV; RDF is open | [lattice#30](https://github.com/areed145/lattice/issues/30) |

### Detection and engineering

| In Fuzer | Goes to | Kind | Today in Ops OS | Work |
|---|---|---|---|---|
| Limits, steps, drifts, frozen instruments, several readings together | Sigint | General | Built; not compared with Fuzer's | [#515](https://github.com/areed145/relay/issues/515) |
| Trips with a first cause, machine health, cycling loops, lab drift, flares | Sigint and the pack | Both | Built in part, as templates | [#515](https://github.com/areed145/relay/issues/515) |
| Upsets grouped into one case | Sigint and Dispatch | General | Built | |
| Alarm floods and bad actors | Sigint | General | Built | |
| Alerts from other vendors' tools | Relay's bridges | General | Built for webhooks and MQTT | |
| Work raised from a date or a record | Dispatch, and Sigint for a judgment | General | Missing | [#516](https://github.com/areed145/relay/issues/516) |
| Detectors scored on known upsets, tuned from false alarms | Sigint | General | Labels are built; proposals aren't | [#515](https://github.com/areed145/relay/issues/515) |
| An agent that watches for what rules miss | Sigint and Seer | General | Missing. Fuzer's got 1 of 3 right in its one test, so it stays off until it is measured | [#515](https://github.com/areed145/relay/issues/515) |
| Methods with a standard, limits and refusals | Seer, with the pack | Both | The register and ten methods: a decline, a machine against its curve, a remaining life, a failure history, a comparison with a clean baseline, with before a change, with others of its kind and with another instrument, when to replace, and spares | [#514](https://github.com/areed145/relay/issues/514), [#600](https://github.com/areed145/relay/issues/600), [#601](https://github.com/areed145/relay/issues/601) |
| Production, losses, allocation, wells, reservoir, treating, costs, opportunities | The pack, in Seer; Sigint for what it watches | Pack | A gas well's decline and whether it lifts its water, in the pack; lost production and virtual tests, in Sigint | [#517](https://github.com/areed145/relay/issues/517) |
| Reliability, repeat failures, spares | Seer | General | How often things fail, whether they wear out, when to replace them and how many spares to keep | [#518](https://github.com/areed145/relay/issues/518) |
| Wall loss, pipeline inspection, leaks, vibration, maker's curves | Seer, with the pack | Both | A machine against its curve and a remaining life; in the pack, wall loss, CO2 corrosion, vibration, compressor efficiency and choke wear; leak and emission estimates in Sigint | [#518](https://github.com/areed145/relay/issues/518) |

### Work

| In Fuzer | Goes to | Kind | Today in Ops OS | Work |
|---|---|---|---|---|
| Cases, queues, claims, time limits, escalation, routing | Dispatch | General | Built | |
| Processes drawn as BPMN, forms, drafts | Dispatch | General | Straight-line steps and forms are built | [#16](https://github.com/areed145/relay/issues/16) |
| Fuzer's own processes | The pack | Pack | Missing | [#18](https://github.com/areed145/relay/issues/18), [#53](https://github.com/areed145/relay/issues/53) |
| Shift handover, on call, away cover, notices | Dispatch and Relay | General | Built | |
| One plan: jobs, bookings, shutdowns, projects, business plan | Dispatch | General | Missing | [#519](https://github.com/areed145/relay/issues/519) |
| Crews, beds, seats, boats, critical path, clashes, outage windows | Dispatch | General | Missing | [#520](https://github.com/areed145/relay/issues/520) |
| Whether a job is ready to go | Dispatch | General | Missing | [#521](https://github.com/areed145/relay/issues/521) |
| Options side by side, and a changed plan after a breakdown | Seer and Dispatch | General | The options of a decision with what each costs; no plan to change yet | [#525](https://github.com/areed145/relay/issues/525), [#79](https://github.com/areed145/relay/issues/79) |
| Field jobs on a phone, offline, with photos and readings | Conn and Dispatch | General | Conn opens on a phone, with a signal | [#523](https://github.com/areed145/relay/issues/523) |
| Rounds, routines and maintenance plans | Dispatch | General | Built in part: a case opens at a set time, by the site's clock, and a bad reading on a round opens one of its own | [#524](https://github.com/areed145/relay/issues/524) |
| Messages and "report a problem" | Relay, Seer, Dispatch, Conn | General | Missing | [#526](https://github.com/areed145/relay/issues/526) |
| Close-out with a cause, and a check that the fix held | Dispatch | General | Reviews of big cases are built | [#527](https://github.com/areed145/relay/issues/527), [#85](https://github.com/areed145/relay/issues/85) |
| Customers, contracts, and what an outage costs them | The pack: Dossier for the contracts, Seer for the math | Pack | Missing. Ocant has no customers, so it waits for a site that has | [#770](https://github.com/areed145/relay/issues/770) |
| Changes to other systems, approved first | Dispatch | General | Missing | [#39](https://github.com/areed145/relay/issues/39), [#511](https://github.com/areed145/relay/issues/511) |
| Safeguards, bypasses, permits and management of change | Dossier, shown by Conn, checked by Helm | General | Holds are built | [#522](https://github.com/areed145/relay/issues/522), [#102](https://github.com/areed145/relay/issues/102) |

### Agents and learning

| In Fuzer | Goes to | Kind | Today in Ops OS | Work |
|---|---|---|---|---|
| A brief on each new case | Seer | General | Built, not tried with a real model | [#67](https://github.com/areed145/relay/issues/67), [#31](https://github.com/areed145/relay/issues/31) |
| Asking questions about a thing or a case | Seer and Conn | General | Built | [#27](https://github.com/areed145/relay/issues/27) |
| Eight disciplines of skills | Seer, with the pack | Both | Missing | [#533](https://github.com/areed145/relay/issues/533) |
| Lessons, and what is known about a thing | Seer | General | Built: written by people or drafted by Seer, for a person to accept. A page for a kind of thing is left | [#28](https://github.com/areed145/relay/issues/28), [#599](https://github.com/areed145/relay/issues/599) |
| Test questions, versions and a score to pass | Seer | General | Missing | [#30](https://github.com/areed145/relay/issues/30), [#533](https://github.com/areed145/relay/issues/533) |
| What an agent may do, its spending, what it couldn't tell | Seer, Helm and Dispatch | General | Scopes in part | [#80](https://github.com/areed145/relay/issues/80), [#74](https://github.com/areed145/relay/issues/74), [#533](https://github.com/areed145/relay/issues/533) |
| Tools for outside agents | Each piece's MCP server | General | Built but for Lattice's | [#26](https://github.com/areed145/relay/issues/26) |

### Screens, measures and reports

| In Fuzer | Goes to | Kind | Today in Ops OS | Work |
|---|---|---|---|---|
| Home, the list of work, my work | Conn | General | Built | [#60](https://github.com/areed145/relay/issues/60) |
| One page for a thing | Conn, with a card from each piece | General | Built: details with their sources, where it is, its connections, its cases, readings and alerts, commands, lessons, documents, work orders, spare parts and downtime. Its spot on the map is missing | [#32](https://github.com/areed145/relay/issues/32) |
| Trends by kind of equipment, event lanes, studies | Conn and Sigint | General | Trends are built | [#530](https://github.com/areed145/relay/issues/530) |
| Map, with open work and layers | Conn, with Lattice and Dossier | General | Built: the first page of Conn's web version, laid out as Tower, with the main figures, what needs you and who is out | [conn#251](https://github.com/areed145/conn/issues/251) |
| Map files: GeoJSON and shapefiles, in any coordinate system | Dossier reads them, Lattice keeps a thing's shape | General | Built | [#586](https://github.com/areed145/relay/issues/586) |
| Network and drawings with live work on them | Conn, with Lattice and Dossier | General | Lattice draws its network, and Dossier shows a drawing | [#531](https://github.com/areed145/relay/issues/531) |
| A facility in 3D | Conn, with Lattice | General | Missing, and comes later | [#771](https://github.com/areed145/relay/issues/771) |
| Measures and scorecards across sites | Each owner, shown by Conn | General | Measures of the loop | [#528](https://github.com/areed145/relay/issues/528), [#457](https://github.com/areed145/relay/issues/457) |
| Daily, regulatory and custom reports | Dispatch, Seer, Conn | General | Built in part: a case for each day, drafted by Seer and signed by a person | [#529](https://github.com/areed145/relay/issues/529), [#93](https://github.com/areed145/relay/issues/93) |
| One operating standard for several sites | The site setups | General | Missing | [#534](https://github.com/areed145/relay/issues/534) |
| Several facilities in one installation | Projects | General | Built in part | [#450](https://github.com/areed145/relay/issues/450) |
| Accounts, roles and access by area | Shared sign-in | General | Built in part | [#35](https://github.com/areed145/relay/issues/35) |

## Fuzer's workflows and jobs

Its workflow engine and its job scheduler aren't carried over. This is where each thing they do is done instead.

| In Fuzer | In Ops OS | Today |
|---|---|---|
| **Workflow engine** | | |
| Steps for people and agents, queues, time limits, escalation, several teams at once | Dispatch | Built |
| An agent's step that nobody runs goes to a person | Dispatch | Missing ([dispatch#152](https://github.com/areed145/dispatch/issues/152)) |
| Telling people about work that is theirs or late | Dispatch's pages, sent by Relay | Built |
| Sharing work out among those who hold a role | Dispatch's rota: whoever is on call | Built another way |
| Changing a workflow on a screen, with drafts | Dispatch and Conn, with drafts by Seer | Built, for steps in a line and branches |
| Choices by a rule, timers, messages and workflows inside workflows | Dispatch | Missing ([#16](https://github.com/areed145/relay/issues/16)) |
| How each workflow is doing, and where work piles up | Dispatch and Conn | Missing ([#772](https://github.com/areed145/relay/issues/772)) |
| **Job scheduler** | | |
| Running detectors every few minutes to once a day | Sigint, which judges readings as they come | Built. Those that read records are missing ([#516](https://github.com/areed145/relay/issues/516)) |
| Loading files and tables by the clock or when they change, and saying when a load fails | Dossier | Missing ([#508](https://github.com/areed145/relay/issues/508)). A held load as a case is [#510](https://github.com/areed145/relay/issues/510) |
| Reading new drawings and logs with a model overnight | Dossier | Missing ([#592](https://github.com/areed145/relay/issues/592)) |
| Alerts from a vendor's tool | Relay's bridges | Built, when the tool sends them. Ocant's does |
| Routines and dates that come due | Dispatch | Routines by the calendar are built ([#784](https://github.com/areed145/relay/issues/784)). By running hours ([#524](https://github.com/areed145/relay/issues/524)) and from a date in a record ([#516](https://github.com/areed145/relay/issues/516)) are missing |
| The daily report, and reports due by a date | Dispatch, drafted by Seer | A case for each day is built ([#789](https://github.com/areed145/relay/issues/789)). The report as a page, with its figures, is missing ([#93](https://github.com/areed145/relay/issues/93), [#529](https://github.com/areed145/relay/issues/529)) |
| Asking later whether a fix held | Dispatch | Missing ([#527](https://github.com/areed145/relay/issues/527)) |
| Proposing a quieter setting for a noisy detector | Sigint | Missing ([#515](https://github.com/areed145/relay/issues/515)) |
| Sending approved changes to other systems | Dispatch | Missing ([#511](https://github.com/areed145/relay/issues/511)) |
| Studies that run in the background | Conn and Sigint | Missing ([#530](https://github.com/areed145/relay/issues/530)) |
| Clearing out old rows | Each piece, for its own | Built in Relay and Sigint. Dispatch, Helm and Seer keep every event ([#773](https://github.com/areed145/relay/issues/773)) |
| Saying when a job itself stopped | Relay, which watches each piece | Built |

## The kinds of work that have to close

Ocant's 50 have to close on Ops OS before Fuzer is retired ([#535](https://github.com/areed145/relay/issues/535)). The names are Fuzer's. Its 51st, `ili_anomaly`, comes from a pig run through a pipeline, which Ocant
doesn't have.

| Raised by | Kinds of work |
|---|---|
| **Sigint, from readings** | `upset`, `iow_breach`, `machine_trip`, `machine_health`, `loop_candidate`, `alarm_bad_actor`, `alarm_flood`, `gas_lift_instability`, `quality_drift`, `flare_event`, `watch_finding` |
| **Sigint, from records** | `gas_balance_gap`, `inspection_due`, `repeat_leak`, `well_test_review`, `safeguard_demand`, `records_gap`, `unrecorded_change` |
| **Dispatch, from a date or a plan** | `proof_test_overdue`, `temporary_moc_overdue`, `bypass_overdue`, `permit_lapsed`, `parts_not_ready`, `plan_change`, `routine_due`, `round_finding`, `report_due`, `regulatory_report`, `deviation_review_due`, `follow_up` |
| **Another system or a person, through Relay** | `sap_notification`, `message_report` |
| **The owner of the data, for a steward** | `message_to_match`, `unmatched_record`, `unmatched_records`, `unresolved_links`, `conflicting_sources`, `context_gap`, `criticality_not_assessed`, `measurement_role_to_confirm`, `curve_to_confirm`, `drawing_disagreement`, `drawing_line_to_confirm`, `mapping_drift`, `mapping_to_approve`, `failed_quality_check`, `source_issue`, `source_quality_drop` |
| **Sigint and Seer, about themselves** | `detector_tuning`, `skill_change` |

## What isn't carried over

| Left behind | Why |
|---|---|
| Its workflow engine, sign-in, notices, job scheduler and settings pages | Dispatch, the shared sign-in, Relay and each piece's own runner do these |
| Exceptions, cards, opportunities and proposals as lists of their own | Fuzer's own review found one piece of work shown under about ten names. In Ops OS it is a case |
| Eight views of the same work, and separate pages for a case and its step | The same review |
| Kestrel Ridge and Harrier, its gas plant and its pipeline | Adam's decision of January 1, 2027: only Ocant comes over |
| What only a long pipeline needs: pig runs, line balance and line hydraulics, which are two skills, a method and the work `ili_anomaly` | Ocant has none of it. A site with such a line would bring it back |
| The guided demo, the walk-through and the onboarding pages | The synthetic sites show the real thing |
| Its code, as code | As with Dispatch: a reference for what is needed and how to test it. Methods, mappings and skills are content, and move into the pack |

## The order

Each step can be tried at Ocant, or at the onshore gas field where that is enough, and leaves Fuzer as it is.

1. **Decide the homes:** done ([#507](https://github.com/areed145/relay/issues/507)). Then **try the split** on one case that shows a thing's work orders and lost production ([#513](https://github.com/areed145/relay/issues/513)). If that doesn't work, the rest
   of this page changes.
2. **Records and the pack:** [#508](https://github.com/areed145/relay/issues/508), [#512](https://github.com/areed145/relay/issues/512), [#509](https://github.com/areed145/relay/issues/509) and [#510](https://github.com/areed145/relay/issues/510).
3. **The plan and the field:** [#519](https://github.com/areed145/relay/issues/519) and [#523](https://github.com/areed145/relay/issues/523) first, then [#524](https://github.com/areed145/relay/issues/524), [#516](https://github.com/areed145/relay/issues/516), [#521](https://github.com/areed145/relay/issues/521), [#520](https://github.com/areed145/relay/issues/520), [#527](https://github.com/areed145/relay/issues/527), [#526](https://github.com/areed145/relay/issues/526), [#511](https://github.com/areed145/relay/issues/511) and [#522](https://github.com/areed145/relay/issues/522).
4. **Engineering and advice:** [#514](https://github.com/areed145/relay/issues/514), [#515](https://github.com/areed145/relay/issues/515), [#517](https://github.com/areed145/relay/issues/517), [#518](https://github.com/areed145/relay/issues/518), [#533](https://github.com/areed145/relay/issues/533), [#532](https://github.com/areed145/relay/issues/532) and [#525](https://github.com/areed145/relay/issues/525).
5. **Screens and reports:** [#530](https://github.com/areed145/relay/issues/530), [#531](https://github.com/areed145/relay/issues/531), [#528](https://github.com/areed145/relay/issues/528), [#529](https://github.com/areed145/relay/issues/529) and [#534](https://github.com/areed145/relay/issues/534).
6. **Retire Fuzer** ([#535](https://github.com/areed145/relay/issues/535)).

Three things fit in where there is room: how each process is doing ([#772](https://github.com/areed145/relay/issues/772)), 3D once the network is drawn ([#771](https://github.com/areed145/relay/issues/771)), and contracts once a site has customers ([#770](https://github.com/areed145/relay/issues/770)). Neither of
the last two holds up retiring Fuzer.

It comes after [three projects on one Ops OS](projects.md), because it is tested there.

**Done when** Ocant's 50 kinds of work close on Ops OS at least as well as on Fuzer, every row above but 3D and contracts is done or dropped by a decision, and Adam says yes to
archiving Fuzer's repository.
