# Glossary

Ops OS has one word for each idea, and each word has one meaning in all seven pieces. This page is that language:
what each word means, which piece owns it, the class or schema that carries it, the subjects it travels on, and the
words we don't use for it. Domain-driven design calls this a *ubiquitous language*; here it is what keeps an alert
from becoming an alarm in one repo and an incident in the next.

**Using it.** Before you name a class, a field, an API route, a subject or a screen, find the word here. If the idea
is here, use its word and its class name. If it isn't, add a row in the same pull request, owned by the piece whose
question it answers (see [the architecture](../ops-os.md)). A word under **Don't say** is never a class name, a
subject token or a heading; the checker enforces the ones in bold.

**The check.** `tools/check_conventions.py` reads this page. It reports a kind a piece publishes that isn't in
[Kinds on Relay](#kinds-on-relay), a class in a piece's `models.py` that isn't listed for that piece, a class named
after another piece's term, a class name built from a bold word under **Don't say**, and a CLAUDE.md that doesn't point
here. Keep the tables' columns as they are: the checker reads them.

## How subjects spell it

A subject is `<domain>.<site>.<kind>.<event>` ([Subjects](../explanation/subjects.md)). Each piece publishes under
one domain, named for what it publishes rather than for the piece, so a replacement piece can publish the same
kinds:

| Piece | Domain | Example |
|---|---|---|
| Lattice | `lattice` | `lattice.lake.entity.merged` |
| Relay | `relay` (reserved: only Relay's own kinds) | `relay.lake.source.offline` |
| Sigint | `sigint` | `sigint.lake.alert.opened` |
| Dispatch | `work` | `work.lake.case.opened` |
| Helm | `control` | `control.lake.command.approved` |
| Seer | `agents` | `agents.lake.answer.given` |
| Dossier | `records` | `records.northfield.document.read` |
| Badge | `identity` | `identity.harbor.actor.switched_off` |
| Conn | none: Conn publishes nothing | |
| Bridges | the source system's, such as `ha` or `z2m` | `ha.lake.state.changed` |

The second token is always a Relay **site**, never a Lattice namespace. The third is a noun from this page, singular.
The fourth is a past-tense verb: `opened`, `closed`, `requested`, `approved`, `given`.

## Terms used by every piece

| Term | Meaning | Owner | Class or schema | Subjects | Don't say |
|---|---|---|---|---|---|
| piece | One of the seven parts of Ops OS. | All | | | component, module, service (for a piece), app |
| neighbor | Another piece this piece calls over HTTP or MCP. | Seer, Conn | `Neighbor`, `Neighbors` | | peer, upstream |
| entity | A thing that exists, with one Lattice id: a furnace, a room, a person, a well. The only key the pieces share. | Lattice | | `entities` in every envelope | **thing**, object, item; asset or device in anything shared between pieces |
| Lattice id | An entity's id. Every message, alert, case, command and lesson names entities by it, never by a tag, a device id or a row number. | Lattice | | | uid, guid, asset id |
| site | One deployment place with its own Relay node: a house, a field, a platform. The second token of every subject. | Relay | `Source.site` | | location, plant (in subjects), namespace (in subjects) |
| person | A human who works in Ops OS, by their sign-in id. | Sign-in | | | user, operator (as a role name), human |
| qualification | Planned: something a person is allowed to do because they were trained or certified for it, until a date. | Badge | | | skill (that is Seer's), certificate, role |
| agent | Software that works tasks or asks questions as itself, never as a person: Seer, or a Dispatch step's `agent:`. Agents may request but never approve. | Sign-in | | | **bot**, AI, assistant |
| actor | Whoever did something, a person, an agent or a service, as recorded on an event. Fields name it by what they did: `by`, `requested_by`, `asked_by`, `assignee`. An agent is named `agent:<name>` and a service `service:<name>`; any other name is a person's. | Badge | `Actor`, `ActorKind` | | user, principal (in payloads) |
| correlation | The value that ties a chain of messages together: an alert, its case, the case's tasks, the page, Helm's command and Seer's answer. A message caused by another copies the cause's `correlation`, or the cause's `id` if it had none. | Relay | `Envelope.correlation` | every envelope | causation id, trace id, chain id; correlation (for a statistical correlation, say *co-movement* or name the statistic) |
| cause | The message that caused another. Its `id` starts the correlation when it had none; `Envelope.reply()` follows the rule. | Relay | `Envelope.reply()` | | parent, trigger (for a message) |
| outbox | The table a piece writes its events to in the same transaction as the change; a background task publishes it to Relay. | All | `Outbox` | | event queue, publish queue |
| event | A past-tense fact one piece published about something it owns. The fourth token of a subject. | All | | | notification, signal |
| severity | How bad a behavior is, from how far past normal it went. | Sigint | `Alert.severity` | `sigint.<site>.alert.*` | level, criticality |
| priority | How soon someone must act. An alarm record says it for its alarm, from how bad the consequence is and how long there is to respond; Dispatch keeps it for each case and step, and works by it. | Sigint for an alarm, Dispatch for work | `AlarmRecord.priority`, `Priority` | `data.priority` on `sigint.<site>.alert.opened` and `.updated`, `work.<site>.case.*` | urgency, importance |

## What there is, at any site

A namespace names its own entity kinds, such as `well` or `room`. Each one belongs to one of four classes, which are the same at a
house and at an oilfield, so nothing outside a namespace has to know its kinds.

| Term | Meaning | Owner | Class or schema | Subjects | Don't say |
|---|---|---|---|---|---|
| entity class | Which of the four an entity kind is: place, equipment, reading or group. Always *entity class*, because an alert has a class too. An entity kind's `class` in the ontology. | Lattice | | | category, base type, supertype |
| place | Where things are: a house, a floor, a room, a field, a pad. Places sit inside places, to any depth. The top one is a site. | Lattice | | | location (for the entity), zone; area (that is one with a role) |
| equipment | Something that does a job and can fail, hardware or software: a freezer, a server, a well, a compressor. | Lattice | | | machine, unit (as a class); asset or device in anything shared between pieces |
| reading | One thing measured or set, about a place or equipment: the kitchen's temperature, whether a door is open, a well's casing pressure. What it says at one time is its *value*. Sigint calls one it reads a *tag*, and Relay calls the newest value of one a *component*; people read *reading* for both. On a limit's alert, `data.reading` has the newest value past the limit, with its unit, the limit and since when, so a page can say "57 °F, below 60". | Lattice, Sigint | | `data.reading` on `sigint.<site>.alert.*` | measurement, sample, sensor (for what it measures), point, signal, score |
| group | Things that belong together for a reason other than where they are: a pumper's route. | Lattice | | | collection, set, system |

What a relation means follows from the class at each end, whatever a namespace calls it:

| From | To | Means | At a house | At a field |
|---|---|---|---|---|
| reading | equipment, or a place it `measures` | reading of | a freezer's temperature | a well's casing pressure |
| place, equipment or reading | place | is in | the freezer in the garage | a well in the field |
| equipment | equipment | part of | a fridge's compressor | a unit of the compression station |
| anything | group | in the group | | a well on a route |

A relation can also say something of its own: `installed_at` joins equipment to a position, which is equipment too, and means *fills*, not *part of*.

Lattice's *part* is wider than *part of* here: it is whatever is retired along with a thing, and at the houses that is the readings of a device.

A relation with `impact` says besides which one's failure reaches the other: `powered_by`, `lift_gas_from`. In a new ontology give each
meaning a relation of its own, so that `impact` on *part of* doesn't also say that one failed well takes down its field.

## Words for people

Screens, pages and docs use the glossary's words, and these where code and messages have another:

| People read | Code and messages say | Notes |
|---|---|---|
| thing | `entity` | Say what it is when you know: a well, a room. Never in a class name, a field or a subject. |
| reading, value | `tag`, `component` | "The kitchen's temperature is 57 °F." |
| room | the kind `area`, from Home Assistant | *Area* is a place or group whose alarms go to a role. |
| alarm | alert class `alarm` | Someone must respond, so it opens a case or joins one. |
| notice | alert class `alert` | Worth knowing, with nothing to do. It may send a quiet page, and never opens a case. |
| log entry | alert class `event` | Kept, and nobody is told. |
| no news | *quiet* site, *offline* source, *stale* value, `silent:` monitor | Never "fine". |
| steps | `process` | "How cases are worked." |

A house and a field show the same things: cases at both, with one alarm in each or hundreds.

## Lattice: identity

| Term | Meaning | Owner | Class or schema | Subjects | Don't say |
|---|---|---|---|---|---|
| namespace | One independent set of entities with its own ontology: `home`, `plant`, `crm`. | Lattice | | `data.namespace` on Lattice's kinds | **tenant**, site (for a namespace) |
| project | A namespace in Lattice and the sites whose things are in it: the homes, an oilfield. Nothing in one opens a case, pages a person or runs a command in another. | Lattice | | | **tenant**, workspace, deployment (for a project) |
| exercise | A project that isn't real. Its pages and cases say so, and its commands reach only adapters meant for one. | Relay, Dispatch, Helm | | | test, demo, simulation (for the project) |
| upset | Something that goes wrong at a synthetic site, on purpose, with an answer key no piece can read. At an airport, *irregular operations*. | | | | scenario, inject, incident |
| practice | An upset that a real person asks for in Conn and answers themselves. At the end they see it beside the answer key. The site's simulator keeps it, and its *seed* has the same one again. | | | | drill (that is a scripted check of the pieces), training, game |
| seat | A role in an exercise's crew that a real person holds for one practice, by putting themselves on call for it. They *take* it and *leave* it. | Dispatch | `Override` | `work.<site>.rota.*` | slot, player |
| ontology | A namespace's words: the entity kinds, relations, identifier schemes and source priorities its clients declare. | Lattice | `Ontology` | | schema (for an ontology) |
| entity kind | What an entity is in its namespace's ontology: `equipment`, `room`, `person`. Always say *entity kind* outside Lattice, because *kind* alone is a message kind. | Lattice | | | type, class, category |
| interface | What an entity reports and can be told to do, whatever its kind: `lockable`, `switchable`, `gas_lifted`. An ontology declares it, and entity kinds implement it, for all their entities or for those whose attributes fit. | Lattice | | | capability, trait, feature |
| interface signal | One thing an interface says an entity reports, such as `locked` or `casing_pressure`. The entity gives it itself, or a reading related to it does. | Lattice | | | property, tag (that is the series itself) |
| interface verb | One thing an interface says an entity can be told to do, such as `lock` or `turn_on`. Lattice only names it; Helm's *action catalog* says what it takes, and carrying it out is a Helm command. | Lattice | | | capability, command (that is Helm's) |
| record | One source system's description of an entity. Records are matched into entities. | Lattice | `Record` | | row, document |
| record source | The system a record came from: `sap`, `maximo`, `homeassistant`. Outside Lattice say *record source*, because *source* alone is a message's publisher. | Lattice | | | origin, feed |
| identifier | A value in a scheme that names what a record describes: a serial number, a tag key. | Lattice | | | key, code |
| relation | A typed, directed link between two entities, optionally dated: `installed_at`, `part_of`. | Lattice | | | edge, link, association |
| impact | Which way a failure travels along a relation: `upstream` (what it points at can bring this down) or `downstream` (it points at what this can bring down). Also what a case affects, as Lattice answers it. | Lattice | | `impact` on `work.<site>.case.opened` | dependency, blast radius, severity (for impact) |
| position | A place in the process that equipment fills, such as P-101 on the drawing. Alarms, readings and commands are about it, and it stays when the equipment is swapped. Its entity class is `equipment`, because it does a job and can fail. Standards call it a functional location. | Lattice | | | functional location, tag (that is a series), slot |
| installation | One period in which a piece of equipment is at a position: `installed_at`, with a start and an end when they are known. The position's and the equipment's histories are read from it. | Lattice | | | assignment, placement |
| sort | What the things of one kind are told apart by where they are drawn, such as a gas line and a water line: a label and a color, by what their attributes say. Rules go by the kind. | Lattice | `sorts` of a kind in an ontology | | subtype, variant, category |
| hierarchy | A tree made of relation types, such as `physical` (part of, located in). | Lattice | | | tree, taxonomy |
| map | Everything at a site that has a place, on the Earth, with what is wrong and what is being done about it. | Lattice (places), Conn (the screen) | | | floor plan, layout (in Conn that is how panels are arranged) |
| place | Where a thing is: a GeoJSON point, line or area in longitude and latitude (WGS 84), in its attribute `geometry`. A thing without one is where the nearest thing above it is. | Lattice | | | position (that is a place in the process), location, coordinates |
| layer | Something drawn on the map together, that can be hidden: the things of a kind, or what a file such as a shapefile holds that isn't a thing, such as roads and lease lines. | Dossier (files), Conn (the screen) | | | overlay |
| suggestion | A possible match between records that the scoring proposed and a person hasn't decided yet. | Lattice | | `lattice.<site>.review.added` | candidate, proposal (taken by Seer) |
| review | A suggestion, issue or conflict waiting for a person in Lattice. | Lattice | | `lattice.<site>.review.*` | triage (taken by Dispatch), approval (taken by Helm) |
| match decision | A person's ruling on a suggestion: join, keep apart. Survives every sync. | Lattice | | | approval, **verdict** |
| mint, merge, split, retire | What can happen to an entity's id: created, joined with another, separated, ended. | Lattice | | `lattice.<site>.entity.*` | create, dedupe, delete |
| edit | One or more changes a person made by hand in Lattice, with who and why: a value, a relation, a new entity, a retirement. It holds over every source through every load, and is taken back whole. | Lattice | `Edits` | | patch, override (that is one value set by hand; Dispatch has its own, on a rota), correction (that is about a relation) |
| correction | An edit to a relation that a source sends: its dates or details changed, or the relation taken away. | Lattice | | | fix, amendment |
| set aside | What happens to the records of an entity a person retires: kept, and held back from every load, so that none brings it back. An undo returns them. | Lattice | | | ignored, blocked, deleted |
| part | An entity that is retired with the one it belongs to when a person retires that, such as the status light of a network device. The ontology says which relations mean it, with `part`. One that also belongs to something that stays is left alone. | Lattice | | | child, component |

## Relay: messages

| Term | Meaning | Owner | Class or schema | Subjects | Don't say |
|---|---|---|---|---|---|
| message | One envelope on Relay. | Relay | `Envelope` | | event (for the envelope), packet, record |
| envelope | The fields every message has: `id`, `source`, `kind`, `schema`, `time`, `sent`, `entities`, `correlation`, `data`. | Relay | `Envelope` | | header, wrapper |
| source | Who published a message: a service at a site. | Relay | `Source` | | sender, origin, producer (as a field) |
| kind | A registered message type, `<domain>.<noun>.<event>`, such as `sigint.alert.opened`. A subject without its site. | Relay | `Kind`, `KindDef` | | type, message type, **topic**, schema (for the kind) |
| subject | The name a message is published on: `<domain>.<site>.<kind>.<event>`. | Relay | `Subject` | | **topic**, channel, routing key |
| domain | The first token of a subject: who publishes the kind. | Relay | | | namespace, prefix |
| schema | One version of a kind's JSON Schema. A version never changes once something consumes it. | Relay | | | contract, format |
| registry | Where kinds and their schema versions are kept and checked. | Relay | `Registry` | | catalog (that is Helm's: *action catalog*) |
| bridge | A plug-in that translates another protocol (Home Assistant, MQTT, a webhook, a pager) to and from Relay. It never writes to equipment. | Relay | `Bridge` | the source's own domain | connector (that is Sigint's word), adapter (that is Helm's word), integration |
| control system | What runs a site's equipment and has its own screens and tags: SCADA at a field, Home Assistant at a house. Relay reads it, and only Helm asks it for a change. | Relay | `OpcUaBridge`, `HomeAssistantBridge` | `scada.<site>.tag.changed`, `ha.<site>.>` | SCADA (for any of them), PLC, DCS |
| traffic sensor | Something that follows what moves around a site: an ADS-B receiver, a radar. It is a thing in Lattice; what it sees isn't. | Relay | `AdsbBridge`, `AsterixBridge` | `tracks.<site>.scan.taken` | tracker, surveillance source, feed |
| scan | One look of a traffic sensor at everything it sees, such as one turn of a radar. | Relay | | `tracks.<site>.scan.taken` | sweep, snapshot, frame |
| outlook | What a source outside expects in the time ahead, such as a weather office: everything it says now, sent whole, so one it leaves out is called off. | Relay | `NwsBridge` | `outlook.<site>.report.issued` | forecast (Sigint's, of a tag), prediction, alert |
| period | One thing in an outlook, such as a freeze warning, with when it begins and ends. On a screen, by its own name. | Relay | `outlook.periods` | | event, window |
| track | One moving thing as one traffic sensor sees it, under the sensor's own name for it. Two sensors that see one aircraft have a track each. | Relay | `Track` | `data.picture` on a scan | target, plot, contact |
| control system's alarm | An alarm that a site's own control system raises. It comes in as a tag that is true while it stands, and Sigint makes the alert. Accepting the case doesn't acknowledge it there. | Relay, Sigint | | `scada.<site>.tag.changed` | SCADA alarm, external alarm, native alarm |
| hub, leaf | The central Relay node, and a site's node that buffers through a link drop and syncs to the hub. | Relay | | | server, edge, satellite |
| neighboring site | Another site that works alone and sends a page for a site that can't, over a link of their own. `neighbors` in the site bundle and in the notify bridge names them. Say *neighbor* only where no piece is meant. | Relay | `Neighbor` in `relay.bridges.channels` | `relay.page.send` | peer, mesh node, failover |
| site bundle | Everything a site runs, as one install at one release, in one of three sizes: `relay` (a *feeder*), `alone` or `hub`. [Installed](../how-to/install-a-site.md) by a wizard, so far for the first two. | | | | stack (for a site), distribution, pack (that is one trade's calculations and templates) |
| release (of Ops OS) | All nine pieces, each at one commit, that passed the drills together, with an image of each. Named by its day: `2027.01.05`. The plan's six releases are stages of the buildout, and *releasing* a task gives it back. | | | | version (that is one piece's) |
| join | How a new site gets its link to the hub: its machine asks with a code that works once, and a person lets it in. *Add a site* on a screen. | Relay | `Joins` | | register, enroll, pair, onboard (that is sending a site's setup) |
| gateway | A site's standard reverse proxy, which gives each piece [a name](../how-to/a-name-for-each-piece.md) and passes each call to the piece it names. It decides nothing about who is asking. | Relay | | | broker, API manager, bridge |
| dead letter | A message a consumer couldn't handle, copied to `relay.dlq.<site>.<subject>` with the reason. | Relay | | `relay.dlq.>` | poison message, error queue |
| last value | The newest value of one component of one entity, kept by Relay. | Relay | `StateView` | | current value, snapshot, tag value |
| component | One fact about one entity in the last values: `temperature`, `door`, `power`. | Relay | `Component` | | attribute, point, tag; component (for a piece) |
| liveness | Whether a source is online or offline, or a site online or quiet, from its heartbeats. | Relay | `SourceStatus`, `SiteStatus` | `relay.<site>.source.*`, `relay.<site>.site.*` | health (that is Sigint's), presence, uptime |
| quiet | Said of a site whose heartbeats the hub has stopped hearing: no news, which is not good news. | Relay | `SiteStatus.status` | `relay.<hub>.site.quiet` | offline (that is a source's), down, dark, dead |
| piece watch | Relay's look at whether one piece of Ops OS still works, and whom to tell when it has *stopped*: given no good answer for a while. A person can turn one off. | Relay | `PieceWatch`, `Watched` | `relay.<hub>.piece.*` | heartbeat (that is a site's), monitor (that is Sigint's), uptime check |
| operating mode | What a site is doing now, in its own words: home, away or asleep; normal or shutdown. One thing can have its own, such as a well in workover. The control layer owns it, and Relay's hub says when it changes. | Relay | `SiteMode` | `relay.<hub>.mode.*`, `relay.<hub>.entity_mode.*` | state (that is a last value), status, scene, profile |
| low space | Said of a site whose disk or message store is nearly full, while it still stores messages. | Relay | `Room` | `relay.<hub>.space.*` | disk alarm, out of space (it isn't yet), quota |
| stale | Said of something that may no longer hold because nothing newer has arrived: an expired last value (Relay), an open alert at a quiet site (Sigint). | Relay, Sigint | `EventRecord.stale_since` | | old, outdated |
| page | A notification to a person, on their phone or another channel, with a link into Conn. Dispatch decides who gets it and what it says; Relay's notify bridge delivers it. | Dispatch, Relay | `Paging`, `Page` | `work.<site>.page.*` | alert (for the notification), push, ping |
| channel | A service pages go through: Conn (web push), ntfy, Teams, email, Home Assistant or a webhook. Relay's config says which there are. | Relay | `Channel` | | target, medium, transport |
| way | How one person is reached: an address on a channel, and when it is used. The site's config gives it, or the person in Conn. It works once a test page through it arrived. | Relay | `Way`, `Reach` | | contact, subscription, notification setting |

## Sigint: behavior

| Term | Meaning | Owner | Class or schema | Subjects | Don't say |
|---|---|---|---|---|---|
| tag | One measured series in the historian: a PI point, an InfluxDB field. | Sigint | | | point, signal, sensor (for the series), channel |
| monitor | A configured watch on one entity or tag set: its detectors, thresholds and schedule. | Sigint | `Monitor`, `MonitorService`, `AssetMonitor` | `monitor` in alert payloads | rule (for a monitor), check, watcher |
| detector | An algorithm that scores how unusual each sample is. | Sigint | `BaseDetector`, `StreamingDetector`, `DetectionResult` | | model (for a detector), algorithm |
| score, threshold | A detector's number for one sample, and the number past which it flags. | Sigint | | | value, limit (a limit is Helm's or the control layer's) |
| alert | Sigint's record that behavior left normal: opened, updated when severity rises, closed when it clears. The one message Sigint publishes. | Sigint | `Alert`, `AlertManager` | `sigint.<site>.alert.*` | **incident**, alarm (for the message), finding, notification, event (for an alert) |
| alert class | What an alert asks of people (ISA-18.2): `alarm` (someone must respond, so Dispatch opens a case), `notice` (worth seeing), `log` (kept, no record). People read *alarm*, *notice* and *log entry*. | Sigint | `AlarmRecord.class` | `data.class` | type, kind (for the class) |
| alarm | An alert of class `alarm`, and the ISA-18.2 alarm logic and KPIs Sigint computes. Never a separate message. | Sigint | `AlarmRecord`, `AlarmBook`, `AlarmStateMachine` | | alert (when you mean an alarm-class alert) |
| condition | One limit on one reading that an alarm needs, joined with others by `all`, `any` and `not`. True once the reading has been past it for its own `on_delay`; *unknown* when the reading is silent. It is *met* when it is as the alarm needs it, which under `not` is false. | Sigint | `conditions` | `conditions` in alert payloads | rule (alone), clause, trigger, criterion |
| alarm record | The rationalized definition of one alarm: its class, priority, cause, consequence, response and time to respond. | Sigint | `AlarmRecord` | | alarm definition, alarm config |
| loss | What is lost for as long as an alarm stands, as its record says for the asset: a number and the site's own unit, such as 90 bbl/d. A case's is the sum over the things its open alerts are about; people read *losing*. It orders cases of one priority and never changes one. | Sigint, Dispatch | `AlarmRecord.loss`, `Loss` | `data.loss` on `sigint.<site>.alert.opened` | cost, deferment, impact (that is what a case affects), severity |
| flood | More than 10 alarms in 10 minutes (ISA-18.2): more than a person can read, let alone act on. | Sigint | | | storm, burst, avalanche |
| standing alarm | One that has been on for more than a day. | Sigint | | | stale alarm (stale is a reading's), permanent alarm |
| repeating alarm | One that goes off 3 times or more within a day. On a screen, *coming and going*. | Sigint | | | nuisance alarm; chattering (that is within a minute, and Sigint joins it into one alarm) |
| asset | Sigint's view of an entity it monitors, read from PI AF, a CSV or Lattice. Inside Sigint only; anything Sigint sends says entity. | Sigint | `Asset`, `AssetRegistry`, `LatticeAssets` | | equipment, device |
| data source | Where Sigint reads tags from: PI, Kusto, InfluxDB, a file. | Sigint | `FrameSource`, `FileSource`, `PISource`, `KustoSource` | | source (alone: that is a message's publisher), feed |
| forecast | A monitor that alerts when a tag's trend will cross a threshold within its horizon, and the alert it opens, which says how long is left. | Sigint | `TrendForecaster` | `data.time_to_threshold_s` | prediction, projection, early warning |
| knock-on | An alert that opened while something upstream of it, or its own forecast, was alerting. Sigint marks it `consequence_of` its root; a person's label can still say otherwise. | Sigint | | `data.consequence_of` | child alert, duplicate |
| same alarm | Two alerts that are one alarm, seen two ways, such as by a limit of Sigint's and by the control system's own alarm. The alarm record lists the ways, and the second alert is `same_as` the first. | Sigint | `same_as` | `data.same_as` | duplicate, correlated alarm |
| root | The first alert in a chain of knock-ons, and the entity it is about. What the marks point at, not a diagnosis. | Sigint | | `data.root_entity`, `data.root_correlation` | root cause (that is a conclusion), parent |
| label | What triage learned about an alert: `true`, `false` or `consequential`. Comes back from Dispatch and tunes thresholds. | Sigint | | `work.<site>.case.triaged` | tag, **verdict**, feedback, ground truth |
| sink | Where Sigint sends alerts: a log, a webhook, PI, Relay. | Sigint | `RelaySink` | | output, destination, exporter |
| explanation | Why an alert fired: the top contributing tags, the matched signature, the time to a limit. | Sigint | `Explanation` | `data.details` | root cause (that is a person's or Seer's conclusion), diagnosis |
| story | The readings that belong beside an alert, on one time axis: why each is there, when it moved, and which moved first. An order in time, not a cause. | Sigint | `story` | | timeline, context, root cause |
| health | A score for how an asset is doing, from its monitors. | Sigint | `HealthScore`, `HealthFactor` | | condition, status (for health) |
| coverage | What would raise an alarm about a thing: its *value*, only its *silence*, *nothing*, or *can't tell* when Sigint doesn't answer. One that nothing watches never looks fine. Planned: Sigint knows it, and nothing serves it yet. | Sigint | | | watched (alone: say by what), monitored |

## Dispatch: work

| Term | Meaning | Owner | Class or schema | Subjects | Don't say |
|---|---|---|---|---|---|
| case | One piece of work about one or more entities, from opened to closed, started by an alert, a person or a schedule. | Dispatch | `Case`, `CaseState` | `work.<site>.case.*` | **incident**, **ticket**, issue, work order, **job** |
| task | One step of a case given to a queue, a person or an agent. Claimed, completed, released or handed off, or cancelled when its case ends first or the command it asked for isn't done. | Dispatch | `Task`, `TaskState` | `work.<site>.task.*` | **job**, assignment, action item, to-do |
| process | A case's definition: its steps in order, and what they are for. A trigger starts one, and can start another for an alarm that has steps of its own. Configuration, never code. | Dispatch | `Process`, `StepsProcess`, `ProcessConfig` | `data.process` | **workflow**, **playbook**, **runbook**, procedure (for the definition) |
| process change | The steps a person gave a process on a screen, kept in Dispatch beside the site's setup. As a *draft* it does nothing; turned *on*, the next case follows it. Every case keeps the steps it opened with. | Dispatch | `ProcessChange` | `work.<site>.process.*` | workflow edit, process version, override (that is a rota's) |
| step | One entry in a process; it becomes a task when the case reaches it. It can ask Helm for a *command* and wait for it, and names the step to go to when that isn't done (`otherwise`). | Dispatch | `Step`, `StepCommand` | `data.step` | stage, phase, activity |
| branch | One of several parts of a process that are worked at the same time, each by a team in its own order. The next step without one waits for all of them. | Dispatch | `Step.branch` | | lane, track, fork, parallel gateway |
| queue | Where tasks wait for whoever holds a role. | Dispatch | | | inbox, pool, bucket |
| trigger | A plug-in that starts or updates cases from events on Relay. | Dispatch | `Trigger`, `RuleTrigger` | | rule (alone), listener, subscription, hook |
| routine | What opens a case at a set time instead of from an event: a time of day, and which days or how far apart, by the site's own clock. In a site's setup, and nothing starts by the clock without one. A *round* is a routine whose case is walked and read. | Dispatch | `Routine`, `Routines`, `SeenRoutine` | | schedule, **job**, cron, timer, recurring task |
| finding | What a step's form says is a bad reading: below `low`, above `high` or one of `bad`. It opens a case of its own, and the same one again counts on the case that is still open. | Dispatch | `Finding`, `findings` on a step | | defect, exception, deviation |
| grouping | Putting a knock-on in its root's open case (`group_by`) instead of opening another. Undone when the root is declined. One that comes just after that case closed can wait first, to see whether it lasts (`settle`). | Dispatch | | `joined: grouped` on `work.<site>.case.repeated` | merge (that is a person's), correlation, deduplication |
| triage | The first look at a case an alert opened: accept, decline or merge it. Its label goes back to Sigint. | Dispatch | `Triage` | `work.<site>.case.triaged` | review (that is Lattice's), acknowledge |
| claim, release, hand off, complete | What a person or agent does with a task. Handing one to a queue or an agent moves it at once; handing it to a person offers it. | Dispatch | | `work.<site>.task.*` | take, assign (for a claim), finish, close (for a task) |
| handover | Offering your work to the next person: a whole shift's cases, tasks and waiting commands, or one task, with a note. The next person *accepts* or *declines* it, and until then it is still yours. | Dispatch | `Handover`, `Handovers`, `HandoverState`, `HandoverConfig`, `HandedCase`, `HandedTask`, `HandedCommand`, `HandedAside`, `Note`, `Scope` | `work.<site>.handover.*` | transfer, shift report, turnover |
| note, reminder | What a person noticed and wants kept: on a case, on a thing that has no case, or on their shift. Its *holder* is reminded once if they said when, and whoever accepts the shift has it next. It holds nothing and silences nothing. The note written at a handover is that handover's own. | Dispatch | `ShiftNote`, `Notes`, `HandedNote` | `work.<site>.note.*` | comment, memo, task (somebody has to do that), log entry, snooze |
| offer | What a task shows while a handover of it waits for an answer: who offered it, and to whom. | Dispatch | `Offer`, `Task.offer` | `work.<site>.handover.offered` | pending assignment, invitation |
| SLA, escalation | How long a step may take, and what happens when it runs past. *Escalated* in Dispatch means late. | Dispatch | | `work.<site>.task.escalated` | escalate (for a rising severity: that is `alert.updated`) |
| setup | What one site adds to a node: its processes and people in Dispatch, its policies in Helm, its assets and alarm records in Sigint. Sent whole over the piece's API, and replaced whole. *Onboarding* a site sends every piece its part. | Dispatch, Helm, Sigint | `Setup` | `work.<site>.setup.*`, `control.<site>.setup.*` | configuration (that is the node's file), tenant, profile |
| single alarm | An alarm that a person adds or changes on its own, kept in Sigint beside each site's setup: one reading, one thing wrong with it, and its alarm record. | Sigint | `single_alarms` | | custom alarm, user alarm, one-off alarm |
| site alarm | An alarm that a site came with: a limit, a silence, a forecast or a set of conditions in Sigint's assets file or a site's setup. A *single alarm* is one a person made on its own. | Sigint | `site_alarms` | | built-in alarm, default alarm, system alarm |
| alarm change | What a person changed about a site alarm: off, or other limits, times or words. Kept in Sigint beside the site's setup, which says the rest and is never written over. *Restoring* the alarm takes the change away. | Sigint | `Kept`, `SiteAlarmBody` | | override (that is a rota's), snooze, tuning |
| second person | Somebody else who has to agree before one person can weaken what a site lists: an alarm in Sigint, shelving, a rule or a process in Dispatch, a policy in Helm. Nothing is listed unless a site says so ([decision 40](../explanation/decisions/0040-two-people-to-weaken-a-protection.md)). | Sigint, Dispatch, Helm | `SecondPerson`, `SecondPersonConfig`, `second_person` | | four eyes, dual control, co-signer |
| waiting change | A change that would weaken something listed, from when it is asked for until it is made or not: *agreed* to, *turned down*, *withdrawn* by who asked, or *lapsed* after a day. The old setting holds meanwhile. Agreeing is not an *approval*, which is for a command. | Sigint, Dispatch, Helm | `WaitingChange` | `sigint.<site>.alarm_change.*`, `work.<site>.change.*`, `control.<site>.setup_change.*` | pending change, change request |
| weakened | What a listed alarm or rule is while it is off or looser than its site has it. It says who, why and until when, and then comes back by itself. Somebody else than who asked ends it sooner only by *overriding*. | Sigint, Dispatch | `weakened`, `Weakened` | `sigint.<site>.alarm.weakened`, `.restored` | tag (that is a historian's), bypassed, defeated |
| draft | A single alarm, or a change to a process, that is kept and does nothing, so it may be unfinished. | Sigint, Dispatch | `stage: draft` | | pending alarm, template |
| trial | A single alarm that runs on live readings while nobody is told: Sigint lists when it would have gone off, until a person turns it on. *Trying* an alarm is different: that is on past readings, and saves nothing. | Sigint | `stage: trial`, `trial_until` | | test mode, silent mode, shadow (that is a monitor's) |
| recipient rule | Who hears about one alarm: another role's queue than its trigger's process names, or a quiet page. | Dispatch | `RecipientRule` | `work.<site>.recipient.*` | subscription, route, notification rule |
| area | A place or group in Lattice whose alarms go to a role of its own, such as a pumper's route. A thing's own area has it, or else the nearest above it. | Dispatch | `AreaRule` | | room (that is what Home Assistant calls an area), route (that is one kind of group), zone, territory, region |
| standing rule | A page rule or a trigger that Dispatch's config file or a site's setup brings, as a person sees it on a screen: what it hears, and whom it tells or which case it opens. | Dispatch | `StandingRule` | | automation, notification setting, system rule |
| rule change | What a person changed about a standing rule: off, or for a page rule another role, no sound or other words. Kept in Dispatch beside the site's setup, which says the rest. *Restoring* the rule takes the change away. | Dispatch | `RuleChange` | `work.<site>.rule.*` | override (that is a rota's), mute, preference |
| rota | Who holds a role when: shifts by the clock, a rotation, or both. An *override* puts someone else on for a while. | Dispatch | `OnCallConfig`, `Shift`, `Override` | `work.<site>.rota.*` | schedule (for people), roster |
| on call | Holding a role right now, by its rota, an override or, without either, the role itself. | Dispatch | `OnCall` | | on watch, on duty, on shift (for a role) |
| quiet page | A page for something to know and not to answer, such as a door that opened: once, without a sound, to the first level, and with no case of its own. | Dispatch | `PageRule.quiet` | `data.quiet` on `work.<site>.page.*` | note, info alert; notice (that is an alert, which may send one) |
| level | One rung of a queue's escalation: the role paged next when nobody has answered. | Dispatch | `Level` | `data.level` on `work.<site>.page.*` | tier, stage |
| answered | Said of a page once someone claims, completes or triages what it is about. | Dispatch | | | acknowledged (of a page), seen |
| mark | A line Dispatch puts on an open task for whoever holds it, such as a command that wasn't approved in time. | Dispatch | `Task.mark` | `work.<site>.task.marked` | note (that is a person's), flag |
| copy | A site's case as the hub shows it. The site works the case; the hub asks for what changed, and passes on what people answer there. | Dispatch | `Copied`, `Sites`, `Hub` | `work.<site>.copy.read`, `work.<site>.answer.pass` | replica, mirror, sync, shadow case |
| outcome | How a case ended: a word a person or a process step gave it. | Dispatch | `Case.outcome` | `work.<site>.case.closed` | resolution, result (a result is a task's) |
| decision | What a person chose to do on a case, why, what else there was, the evidence, and whether it followed the process's own options. Never changed; a change of mind is another. | Dispatch | `Decision`, `DecisionMade`, `StepDecision` | `work.<site>.decision.made` | resolution, **verdict**, ruling; approval (that is Helm's), match decision (that is Lattice's) |
| estimate | What the site expects of one option of a decision: how long it takes, what it costs, how often it works, and which option it falls back on. Someone at the site writes it down. | Dispatch | `Estimate`, `StepDecision.estimates` | | cost (only one part of it), forecast (worked out from readings) |
| worth | What one unit of a loss is worth in money over a time, such as $60 a barrel each day. It says how to turn a case's loss into money, and nothing else uses it. | Dispatch | `Worth`, `StepDecision.worth` | | price, value |
| usual loss | What a case like this one usually loses, as the site wrote it down, for a decision that comes before the case's own alarms say. The larger of the two counts. | Dispatch | `StepDecision.loses` | | default loss, estimate (of an option) |
| unsafe | Said of an option of a decision while an alarm is on that the step says it doesn't go with, such as a restart while there is gas. It has no price then, and is only taken with a reason. | Dispatch | `Unsafe`, `Task.unsafe`, `StepDecision.unsafe_while` | | blocked (Helm's, of a command), held, risky |
| undecided | Said of a case that closed by itself before the person who had it said what they decided. It names them until somebody says what was decided: they, or another person who knows. | Dispatch | `Case.decision_owed_by` | | unresolved, pending |
| retrospective | What a person learned from a case once it was over: the lesson, why it happened and what is left to do, beside the facts Dispatch wrote down. Written again, the newest counts. On a screen, *looking back*. | Dispatch | `Retrospective`, `RetrospectiveWritten`, `Case.retrospective_owed_by` | `work.<site>.retrospective.*` | review (that is Lattice's), after-action review, post-mortem |
| shelve | To take one alarm out of service for a while, with a reason: it opens no case and pages nobody, and comes back by itself when the time is up. The alarm still runs in Sigint. *Returning* it is doing that sooner. | Dispatch | `Shelved`, `ShelvingConfig` | `work.<site>.alarm.*` | silence, snooze, mute, suppress (that is Sigint's, by mode), hold (that is Helm's), acknowledge |
| put off (an alarm) | To shelve one alarm of one thing that has no case until a day, past the hours that a shelved one may have. Why is a note on the thing, which reminds whoever put it off. With a case, its repair is put off instead. | Dispatch | `Shelved` | `work.<site>.alarm.*` | snooze, ignore, remind later |
| still on | Said of an alarm whose alert is open when a person closes its case. Dispatch says so before the case closes, and keeps the event to hear it again. | Dispatch | `StillOn`, `StillOnAlarm`, `Task.still_on` | | active, standing, unresolved, uncleared |
| again | A case that opens because its alarm was still on some time after the last case was closed (`again` on the trigger, an hour unless the site says otherwise). Each case names the other. | Dispatch | | | reopen (the closed case stays closed), repeat (that is an *occurrence*), re-alarm |
| stay closed | What a person says, with a reason, when a case closes with its alarm on and nobody should hear of it until it goes off again. An alarm the site never shelves can't. | Dispatch | | | ignore, dismiss, acknowledge, force close |
| defer, deferral | To put a case's repair off until a date, with a reason and its *limits*. The case's alarms are shelved until then, and on the day its steps are late. *Resuming* is taking it up sooner. On a screen, *put the repair off*. | Dispatch | `Deferral`, `DeferralConfig` | `work.<site>.case.deferred`, `work.<site>.case.resumed` | postpone, waive, exception, known issue |
| back | A thing that a trouble took down is well again: nothing that watches it is past its limit or silent. A case *waits until everything is back* when its trigger says so (`back_for`), and closes by itself then. *Closing it anyway* is a person's, with a reason. | Dispatch, by what Sigint answers | `Recovery`, `Recoveries`, `NotBack`, `close_anyway` | `recovery` on a case | restored, recovered, resolved, green |
| limit (of a deferral) | What must or mustn't be done while a repair is put off, in a person's words. Nothing enforces it: a hold in Helm does. An alarm's *limit* is a number. | Dispatch | `Deferral.limits` | | condition, restriction, rule |
| aside | Why nobody is paged about a case now: its alarms are shelved or its repair is deferred, by whom and until when. A handover lists all of it, whoever did it. | Dispatch | `Aside`, `HandedAside`, `Case.aside` | | muted, on hold, paused |
| visit | A person's time at a place, as they or somebody who hears them said it: until when, and when they check in next. Only what people say, never where a phone or a badge is. A site keeps them only when its setup says so. On a screen, *who is out*. | Dispatch | `Visit`, `VisitsConfig`, `AtCase` | `work.<site>.visit.*` | presence, location, tracking, position, lone worker |
| check in | To say that somebody who is out is all right, or that they were heard from. One that isn't said in time is a *missed check-in*, and opens a case that pages somebody other than them. | Dispatch | `Visit.due`, `Visit.missed` | `work.<site>.visit.checked_in`, `work.<site>.visit.missed` | sign in (that is to an account), ping, heartbeat (that is Relay's), acknowledge |
| big case | A case that asks for a retrospective once it is over, by the retrospective rule. Every other case asks for nothing. | Dispatch | `Case.retrospective_because` | `work.<site>.retrospective.asked` | major incident, serious case |
| retrospective rule | Which cases are big: by priority and how long they lasted, by how many alerts they held, or by a command that was never confirmed. The config file has one, and a person can change it on a screen. | Dispatch | `RetrospectiveRule` | `work.<site>.retrospective.rule_changed` | threshold, severity rule |
| follow-up | One thing a retrospective says is left to do. It is a case of its own. | Dispatch | `FollowUp` | | action item, corrective action |
| plan | The work ahead, by day: every booking there is, on the cases themselves. Planned ([decision 34](../explanation/decisions/0034-dispatch-holds-the-plan.md)). | Dispatch | | | schedule (for work), calendar, second list |
| booking | A task of a case put on a day, with how long it takes and who does it. Planned. | Dispatch | | | **job**, appointment, slot, reservation |
| work window | A stretch of time that holds the bookings of several cases and moves them together, such as a shutdown or a runway closure. Planned. | Dispatch | | | container, campaign, maintenance window (that is Sigint's) |
| resource | Anything the plan can run out of, such as a crew, beds, boats or a gate. Its kinds are configuration. Planned. | Dispatch | | | capacity (only how much there is), asset |
| result | What a completed task produced: its filled-in form. | Dispatch | `Task.result` | `work.<site>.task.completed` | output, answer (taken by Seer) |
| occurrence | One more alert that matched an open case and was counted against it instead of opening another. | Dispatch | `Case.occurrences` | `work.<site>.case.repeated` | duplicate, repeat |

## Helm: control

| Term | Meaning | Owner | Class or schema | Subjects | Don't say |
|---|---|---|---|---|---|
| command | A request to change equipment, aimed at one entity, from requested to succeeded, failed or refused. | Helm | `Command`, `CommandState` | `control.<site>.command.*` | action (for the whole command), operation, **job**, setpoint change |
| target | The Lattice id a command acts on. | Helm | `Command.target` | `entities` | device, asset |
| acts on | What a command's target was found to be in the adapter's own system when it was asked for, such as `lock.front_door`. | Helm | `Command.acts_on` | `data.acts_on` | resolved entity |
| command action | What a command does to its target, in the adapter's words: `light.turn_on`, `valve.set_position`. Outside Helm say *command action*. | Helm | `Command.action`, or `Command.call` when a catalog action was asked for | | verb (that is an interface's), service |
| action catalog | Configuration of the actions each interface has: what each takes, what must be so first, what shows that it worked, and the command action that carries it out, its *call*. | Helm | `Catalog`, `CatalogInterface` | | registry (that is Relay's), capability list |
| catalog action | One of them, named by its interface: `lockable.lock`. A command asked for by it keeps the command action that carries it out in `call`. | Helm | `CatalogAction`, `Command.call` | | verb (that is an interface's, and Lattice only names it) |
| policy | Configuration that says which commands may run, who approves them, and with what limits. A command with no policy is blocked. | Helm | `Policy`, `Match` | `data.policy` | rule (for a policy), permission |
| limit | A bound on a command's parameters or rate. | Helm | `Limit` | | threshold (that is Sigint's), constraint |
| interlock | A plug-in check that refuses a command when the world is in the wrong state. | Helm | `Interlock`, `Lockout`, `Window` | | guard, safety check, permissive |
| approval | A person's yes to a waiting command. Nobody it was reassigned to can approve it, nor who asked for it, except on a device the policy lists under `own_approval`. Agents never approve. | Helm | `Approval` | `control.<site>.command.approved` | sign-off, authorization, review |
| owner (of a command) | The person who follows a command and may cancel it: whoever asked for it, until it is *reassigned*, as a handover does. | Helm | `Owner`, `Command.owner` | `control.<site>.command.reassigned` | assignee, holder |
| hold | A person's stop on one waiting command, one entity or one site. Any person may *pause* things this way; only someone who may approve *lifts* it, with a reason. Nothing on hold runs. One *for work* is on the parts of the equipment too, and whoever placed it lifts it; anyone else *overrides* it. | Helm | `Hold`, `Hold.for_work` | `control.<site>.hold.*` | lockout (that is an interlock), suspend, freeze |
| restart | A start after anything but an ordinary stop, such as a trip or a power cut, where a policy has a `restart`. It takes a reason, a second person, and everyone saying what they *checked*. | Helm | `Restart` (the policy's), `Restarting` (the command's) | `data.restart`, `data.people` in `control.<site>.command.requested` | reset (that is by hand), re-energize, startup |
| check (of a restart) | One thing that everyone who asks for or approves a restart says they checked, such as that everybody is clear of it. Configuration of the policy. | Helm | `Check`, `Command.checked` | | confirmation (that is the command's effect), interlock |
| asked override | The first person's wish to lift somebody else's hold for work, where it takes two. The hold stays on until a second person agrees, and the wish lapses after a day. | Helm | `Asking`, `Hold.override_asked` | `control.<site>.hold.override_asked` | waiting change |
| confirmation | Whether a command that ran was seen to take effect, from its target's last value on Relay: *waiting*, *confirmed* or *unconfirmed*. What Helm looks for is the *expected* value. | Helm | `Confirmation`, `ConfirmState`, `Expected`, `Confirm` | `control.<site>.command.confirmed`, `.unconfirmed` | readback, verification, acknowledgment |
| preview | A dry run of a command: what would happen, with no side effects. | Helm | `Adapter.dry_run` | | simulation, test |
| adapter | A plug-in that talks to equipment; the only code that does. | Helm | `Adapter` | | driver, bridge (that is Relay's), connector |
| audit log | The insert-only, hash-chained record of every command event. | Helm | `AuditLog` | | history, journal |

## Seer: reasoning and lessons

| Term | Meaning | Owner | Class or schema | Subjects | Don't say |
|---|---|---|---|---|---|
| question | What a person or a task asks Seer. | Seer | | `data.question` | prompt, query |
| answer | Seer's reply to a question, with the lessons and tool calls it drew on. | Seer | `Answer` | `agents.<site>.answer.given` | response, completion, recommendation |
| lesson | Something learned, about named entities, that Seer remembers and cites. | Seer | `Lesson`, `Knowledge` | `agents.<site>.lesson.*` | note, memory, knowledge article, insight |
| lesson draft | What Seer thinks a closed case taught, each part with its evidence, or what an agent says it learned. No answer uses it. A person accepts it, and then it is a lesson, or declines it. | Seer | `LessonDraft` | `agents.<site>.lesson.drafted`, `.declined` | suggestion (that is Lattice's), proposal |
| method | A calculation that Seer can run, such as a decline or a remaining life: tested code with a standard, a range and a refusal. | Seer | `Method`, `Result` | | formula, model, algorithm, skill |
| skill | What to check for one kind of trouble, in what order, and how to weigh it, in words that a model follows. It calls a method for every sum. Each has versions and a score. Planned ([decision 35](../explanation/decisions/0035-seer-holds-the-skills.md)). | Seer | | | playbook, prompt, procedure, process (Dispatch's: who does what) |
| comparison | The options of a case's open decision with what each is expected to cost: the money spent, and what is lost while it is done. The method `compare_options` works it out from the site's estimates each time it is read, and no model takes part. It says which costs least, and a person decides. | Seer | `Comparison`, `ComparedOption`, `Choice` | | recommendation, ranking, scenario |
| pack | What only one trade needs from the pieces, such as oil and gas: its calculations, templates and processes, in `packs/`. Only the projects that name it are offered it. | Seer for methods | `Method.package`, `MethodsOf` | | domain package, bundle, module |
| knowledge | What is known about a thing as it stands now, on one page: statements drafted by Seer and accepted by a person. A page for a kind of thing is planned ([#599](https://github.com/areed145/relay/issues/599)). | Seer | `KnowledgePage` | `agents.<site>.knowledge.changed`, `.doubted` | wiki, notes, lesson (one event) |
| statement | One thing that is known about a thing, with the evidence it rests on. It is in doubt when some of that no longer holds, until a person says that it does or accepts a change. | Seer | `Statement` | | fact (what a document says, Dossier's), claim (taken by Dispatch) |
| knowledge draft | How Seer would change what is known about a thing: statements to add, change or remove. No answer uses it until a person accepts it. | Seer | `KnowledgeDraft`, `Change` | `agents.<site>.knowledge.drafted`, `.declined` | suggestion (that is Lattice's), proposal |
| recalled lesson | A lesson picked for an answer, with why it was picked and whether it applies here. | Seer | `RecalledLesson` | | match, hit |
| provider | A plug-in for one model vendor. | Seer | `Provider` | | backend, LLM, engine |
| tool call | One call Seer made on a neighbor's MCP tools while answering. | Seer | `ToolCall`, `Toolbox` | `data.steps` | action (taken by Helm and Conn), step (taken by Dispatch) |
| investigation | Seer's look into one case as it opens: the evidence it gathered, the hypotheses, and what it couldn't read. | Seer | `Investigation` | | diagnosis, analysis, root cause |
| evidence | One fact in an investigation, with the piece it was read from and the record's id there. | Seer | `Evidence` | `data.evidence` | finding, proof |
| hypothesis | A possible cause Seer posts on a case, with its evidence and a verdict: `validated`, `invalidated` or `inconclusive`. Advice; a person decides. | Seer | `Hypothesis` | `agents.<site>.hypothesis.posted` | theory, diagnosis, suggestion (that is Lattice's) |
| proposal | Planned: a suggested change waiting for a person (one for equipment becomes a Helm command request). | Seer | | `agents.<site>.proposal.*` (planned) | suggestion (that is Lattice's), recommendation |

## Dossier: what documents say

| Term | Meaning | Owner | Class or schema | Subjects | Don't say |
|---|---|---|---|---|---|
| record source | A folder or a database that a site's documents come from. Read, and never written. | Dossier | `RecordSource`, `SourceRule` | | connector, feed, integration |
| document | One file or one table of a record source. Its `type` is what people call it: drawing, procedure, work order. | Dossier | `Document` | `records.<site>.document.*` | file, asset, attachment |
| version | A document as it was at one time. One is *current*; one that says far less than the last is *held* until a person lets it through. | Dossier | `Version` | `data.number` | revision (that is what the title block says) |
| reader | A plug-in that turns a version into facts. It copies, and never guesses. | Dossier | `Reader` | | parser, extractor, OCR |
| fact | One thing a document says, with its spot. What it says may be wrong. | Dossier | `Fact` | | claim, chunk, extraction |
| spot | Where in a version a fact is: a page and a box, a line, a row, or a feature of a map. | Dossier | `Spot` | | anchor, region, provenance |
| read from a picture | Said of a fact whose text was recognized on a scanned page or a photo, so a letter can be wrong. | Dossier | `Spot.picture` | | scan (that is a radar's look), OCR |
| name | Words in a document that name a thing: *matched* by Lattice, *waiting* for a person, or *unknown*. | Dossier | `Name` | `records.<site>.name.*`, `records.<site>.names.*` | mention, tag (that is a control system's, or a name on a drawing) |
| layer | The features of one map file, as something to draw. A feature that is a thing gives Lattice its shape. | Dossier | `Layer` | | overlay, shapefile (that is a format) |
| copy | A value that a document says of a thing and that the site's setup has Lattice keep too, such as a serial number. Dated, and under its record source, such as `dossier.cmms`. | Dossier | `CopyRule`, `Fact.copies` | | golden value (that is what Lattice makes of all its sources), sync |
| document limit | A value that a document says a reading should stay above or below, such as a trip setting on a drawing. Sigint shows it beside its own limit, and a person takes it or turns it down. | Dossier (what is said), Sigint (the answer) | `LimitRule`, `Limit`; `Answer` in Sigint | | setpoint (that is what a control loop aims for), alarm |
| connection | Two things that a line on a drawing joins, compared with Lattice's relations. Accepted by a person, it becomes a relation there. | Dossier | `Connection` | `records.<site>.connection.*` | edge, link, relation (that is Lattice's) |

## Badge: who is acting

| Term | Meaning | Owner | Class or schema | Subjects | Don't say |
|---|---|---|---|---|---|
| made up | Said of a person, an agent or a service that exists only in an exercise. They can act only at its site, and nobody real has their name. | Badge | `Actor.made_up` | `data.made_up` | fake, dummy, test user |
| switched off | Said of somebody who gets no new work and no pages until a person switches them on again. Their open steps go back to a queue. | Badge | `Actor.off_at` | `identity.<site>.actor.switched_off` | disabled, suspended, deleted |
| answers for | Which person an agent or a service belongs to. Switched off with them. | Badge | `Helper.answered_by` | `data.answered_by` | owner (that is of an alarm), manager |
| door | Where people sign in for the pieces' pages: the gateway asks it about each request. It signs people in and decides nothing else. | Badge | `DoorConfig` | `DOOR_AT` | login page, portal, SSO |

## Conn: one screen

| Term | Meaning | Owner | Class or schema | Subjects | Don't say |
|---|---|---|---|---|---|
| panel | One box on a screen that answers one question from one owner. In Conn a panel type is a plug-in; Lattice's and Sigint's terminal consoles use the same word for theirs. | Conn, Lattice, Sigint | `Panel` | | tile, card |
| card | What one piece has to show about one thing, as plain rows in [one shape](../reference/cards.md) that any screen can draw. Its `rank` is how soon a person needs it: *act*, *know* or *reference*. | All | `Card` | | panel, widget, tile |
| widget | A page of another service, such as one chart of a Grafana, that Conn shows in a frame. Conn never reads it, and a panel's rows never come from one. | Conn | `Widget` | | panel, embed, tile |
| camera | Something that gives pictures of a place, and is a thing in Lattice. What is in its picture is the relation `sees`; without one it shows where it is. Conn shows it on a case only when its config lists it. | Lattice (the thing), Conn (the list) | `Camera` | | webcam, feed, video source |
| still | One picture from a camera, from *now* or from *then*, when the case's alarm went off. Whoever has the camera keeps it, and no piece does. | Whoever has the camera | | | snapshot, frame, image |
| view | A page of charts that a site made, as a file. Conn's own Grafana draws it at `/charts/`. | Conn (the screen), the site (the file) | | | dashboard |
| console | A piece's own screen: its web page and its terminal app. Conn is the console over all of them. | All | | | dashboard, UI, portal |
| switcher | The key in every console that lists the pieces and goes to one. Where they are is `OPS_OS_LINKS`. Conn's front door is the same links with each piece's health. | All | `Switcher`, `Switching` | | launcher, app menu, portal |
| project picker | The key (`N`) in every console that shows one project at a time, or all of them. Lattice's picks a namespace. | All | `ProjectList`, `Picking` | | tenant switch, workspace menu |
| Conn action | A person's click that Conn forwards, unchanged, to the owner's API: claim, complete, accept, decline, merge, shelve, defer, say who goes out, checks in or is out, hand off or hand over work and answer a handover, ask Helm for a command, approve, reject, cancel, hold or lift, ask Seer. An allowlist. | Conn | `ACTIONS` | | command (that is Helm's), operation |
| viewer | The person looking at Conn, whose identity Conn forwards with every action. | Conn | | | user, operator |
| status (of an entity) | One word for how a thing is, put together from what its owners answer. The worst first: *in alarm*, *knock-on*, *no news*, *can't tell* (an owner didn't answer), *notice*, *held back* (by its mode), *not watched*, *fine*. A place, a group or equipment with parts shows the worst of what is in it, and how many. Planned. | Conn | | | health (that is Sigint's score), state, condition, mark (that is Dispatch's) |
| needs you | What waits for the viewer's own answer: cases and tasks they have or could claim, approvals they may give, handovers offered to them, and decisions and retrospectives they owe. Never a notice, nor someone else's case. | Conn | | | inbox, to-do, action items |
| measure | One number about how well alarms are handled, such as the time to accept. Sigint, Dispatch and Helm each count their own, and Conn shows them. Not a reading, which Lattice says `measures` a place. | Sigint, Dispatch, Helm | `Measures`, `AlarmsHandled`, `PagesAnswered`, `HandoversMade`, `Rung`, `Took`, `Seen` | | KPI (on a screen), metric (that is Prometheus's), statistic |
| target (of a measure) | What is good enough at a site, from its [alarm philosophy](alarm-philosophy.md). Configuration of Conn. Alone, *target* is what a command acts on. | Conn | `MeasuresConfig` | | goal, SLA (that is a step's), threshold |

## Kinds on Relay

Every kind a piece publishes is listed here before it ships. Status is **Built** (on `main`), **Release 1** (in an
open pull request) or **Planned** (with its issue on the [architecture page](../ops-os.md)).

| Kind | Owner | Meaning | Status |
|---|---|---|---|
| `lattice.entity.minted` | Lattice | An entity got a new Lattice id | Release 1 |
| `lattice.entity.merged` | Lattice | Two entities became one | Release 1 |
| `lattice.entity.split` | Lattice | One entity became two | Release 1 |
| `lattice.entity.retired` | Lattice | An entity's id ended. Sigint stops watching it, and Dispatch says so on the cases about it | Release 1 |
| `lattice.review.added` | Lattice | A suggestion, issue or conflict is waiting for a person | Release 1 |
| `lattice.review.closed` | Lattice | A person decided it | Release 1 |
| `relay.source.online` | Relay | A source's heartbeats started | Release 1 |
| `relay.source.offline` | Relay | A source's heartbeats stopped | Release 1 |
| `relay.reach.read` | Relay | A request: how people chose to be reached at the hub, for a site that delivers its own pages | Built |
| `relay.page.send` | Relay | A request: a site that can't send a page asks a neighbor to send it | Built |
| `relay.site.heartbeat` | Relay | A site's Relay is there (live, not stored) | Built |
| `relay.site.quiet` | Relay | The hub stopped hearing a site | Built |
| `relay.site.back` | Relay | The hub hears a quiet site again | Built |
| `relay.mode.changed` | Relay | A site's operating mode changed | Built |
| `relay.entity_mode.changed` | Relay | The operating mode of one thing changed, such as a well | Built |
| `relay.piece.stopped` | Relay | A piece of Ops OS gave no good answer for a while | Built |
| `relay.piece.back` | Relay | It works again | Built |
| `relay.space.low` | Relay | A site is running out of room for messages | Built |
| `relay.space.ok` | Relay | It has room again | Built |
| `sigint.alert.opened` | Sigint | Behavior left normal | Built (Relay example), Release 1 (Sigint) |
| `sigint.alert.updated` | Sigint | An open alert's severity rose | Release 1 |
| `sigint.alert.closed` | Sigint | Behavior came back to normal | Built (Relay example), Release 1 (Sigint) |
| `sigint.alarm.weakened` | Sigint | An alarm that takes two people is off, or looser than its site has it | Built |
| `sigint.alarm.restored` | Sigint | It is as its site has it again: by whoever weakened it, by somebody else, or because its time was up | Built |
| `sigint.alarm_change.asked` | Sigint | Somebody asked to weaken such an alarm, and it waits | Built |
| `sigint.alarm_change.agreed` | Sigint | Somebody else agreed | Built |
| `sigint.alarm_change.turned_down` | Sigint | Somebody said no, and why | Built |
| `sigint.alarm_change.withdrawn` | Sigint | Whoever asked took it back | Built |
| `sigint.alarm_change.lapsed` | Sigint | Nobody agreed in time | Built |
| `work.case.opened` | Dispatch | A case started | Built |
| `work.case.repeated` | Dispatch | An event matched an open case and was counted against it | Built |
| `work.case.updated` | Dispatch | A case's priority changed, or a handover gave it to someone else | Built |
| `work.case.message` | Dispatch | A named message reached a running case | Built |
| `work.case.triaged` | Dispatch | A person accepted, declined or merged a case | Release 1 |
| `work.case.closed` | Dispatch | A case ended, with its outcome | Built |
| `work.case.cancelled` | Dispatch | A case was cancelled | Built |
| `work.task.created` | Dispatch | A step opened as a task | Built |
| `work.task.claimed` | Dispatch | Someone took a task | Built |
| `work.task.released` | Dispatch | A task went back to its queue | Built |
| `work.task.handed_off` | Dispatch | A task moved to another person, queue or agent | Built |
| `work.task.completed` | Dispatch | A task finished with a result | Built |
| `work.task.cancelled` | Dispatch | A task ended unfinished, because its case did or the command it asked for wasn't done, with who had it and why | Built |
| `work.task.escalated` | Dispatch | A task ran past its SLA | Built |
| `work.task.marked` | Dispatch | Something its holder should know was put on a task | Built |
| `work.page.requested` | Dispatch | Someone has to be told, by name and in these words | Built |
| `work.page.updated` | Dispatch | A page says something new or is taken away, without a sound | Built |
| `work.page.cleared` | Dispatch | The alarm cleared before anyone answered its page | Built |
| `work.page.unrouted` | Dispatch | Nobody holds any role a page could go to | Built |
| `work.rota.overridden` | Dispatch | Someone was put on call for a while in place of the rota | Built |
| `work.rota.restored` | Dispatch | An override was taken away | Built |
| `work.decision.made` | Dispatch | What was decided on a case, on what evidence, by whom | Built |
| `work.retrospective.asked` | Dispatch | A big case ended, and a person is asked to look back on it | Built |
| `work.retrospective.written` | Dispatch | What a person learned from a case, and what is left to do | Built |
| `work.retrospective.skipped` | Dispatch | A person said a big case has nothing to teach | Built |
| `work.retrospective.rule_changed` | Dispatch | A person said which cases are big | Built |
| `work.handover.offered` | Dispatch | Someone offered their work, or one task, to the next person | Built |
| `work.handover.accepted` | Dispatch | They accepted, and it is theirs | Built |
| `work.handover.declined` | Dispatch | They declined, and it stays with whoever offered it | Built |
| `work.handover.withdrawn` | Dispatch | Whoever offered it took it back | Built |
| `work.handover.lapsed` | Dispatch | The one task it offered ended or went elsewhere first | Built |
| `work.handover.escalated` | Dispatch | Nobody answered it in time | Built |
| `work.note.written` | Dispatch | Somebody noted something, or changed when to be reminded | Built |
| `work.note.reminded` | Dispatch | A note's holder was reminded | Built |
| `work.note.done` | Dispatch | Nobody needs a note any more | Built |
| `work.update.posted` | Dispatch | A status update was posted on a case | Planned |
| `work.copy.read` | Dispatch | A request: the cases at a site that changed since the hub last asked | Built |
| `work.answer.pass` | Dispatch | A request: what someone at the hub answered, for the site to do | Built |
| `work.alarm.shelved` | Dispatch | A person shelved an alarm until a time, or changed until when | Built |
| `work.alarm.returned` | Dispatch | A shelved alarm is back in service: its time was up, a person returned it, or its deferral ended | Built |
| `work.case.deferred` | Dispatch | A person put a case's repair off until a date, or changed that | Built |
| `work.case.resumed` | Dispatch | A deferral ended: it was due, a person took the case up again, or the case closed | Built |
| `work.visit.started` | Dispatch | Somebody said that a person is out at a place, and until when | Built |
| `work.visit.checked_in` | Dispatch | They were heard from | Built |
| `work.visit.missed` | Dispatch | Nobody heard from them when they were to check in, and a case opened about it | Built |
| `work.visit.ended` | Dispatch | They are out of there, or moved to another place | Built |
| `work.setup.changed` | Dispatch | What a site adds was sent or changed, by name | Built |
| `work.setup.removed` | Dispatch | What a site added was taken away | Built |
| `work.recipient.changed` | Dispatch | A person said who hears about one alarm | Built |
| `work.recipient.removed` | Dispatch | That was taken back, so the trigger and its process say again | Built |
| `work.rule.changed` | Dispatch | A person changed a page rule or trigger that a setup or the config file brings | Built |
| `work.rule.restored` | Dispatch | It is as its site has it again | Built |
| `work.process.changed` | Dispatch | A person changed a process's steps, for the next case | Built |
| `work.process.restored` | Dispatch | The site's own steps are back, for the next case | Built |
| `work.change.asked` | Dispatch | Somebody asked for a change that takes two people, such as shelving a listed alarm, and it waits | Built |
| `work.change.agreed` | Dispatch | Somebody else agreed | Built |
| `work.change.turned_down` | Dispatch | Somebody said no, and why | Built |
| `work.change.withdrawn` | Dispatch | Whoever asked took it back | Built |
| `work.change.lapsed` | Dispatch | Nobody agreed in time | Built |
| `control.command.requested` | Helm | A command was asked for | Built |
| `control.command.blocked` | Helm | Policy, a limit or an interlock refused it | Built |
| `control.command.approved` | Helm | A person approved it | Built |
| `control.command.rejected` | Helm | A person refused it | Built |
| `control.command.cancelled` | Helm | Its owner withdrew it | Built |
| `control.command.reassigned` | Helm | It is someone else's to follow | Built |
| `control.command.expired` | Helm | Nobody approved it in time | Built |
| `control.command.started` | Helm | Its adapter began | Built |
| `control.command.succeeded` | Helm | Its adapter finished | Built |
| `control.command.failed` | Helm | Its adapter failed | Built |
| `control.command.confirmed` | Helm | The world was seen to change as the command should have it | Built |
| `control.command.unconfirmed` | Helm | Its adapter finished, and nothing showed in time that it took effect | Built |
| `control.setup.changed` | Helm | What a site adds was sent or changed, by name | Built |
| `control.setup.removed` | Helm | What a site added was taken away | Built |
| `control.setup_change.asked` | Helm | Somebody asked to loosen a policy that takes two people, and it waits | Built |
| `control.setup_change.agreed` | Helm | Somebody else agreed | Built |
| `control.setup_change.turned_down` | Helm | Somebody said no, and why | Built |
| `control.setup_change.withdrawn` | Helm | Whoever asked took it back | Built |
| `control.setup_change.lapsed` | Helm | Nobody agreed in time | Built |
| `control.hold.placed` | Helm | A person stopped a waiting command, an entity or a site | Built |
| `control.hold.lifted` | Helm | An approver ended that, or whoever placed one for work, and why | Built |
| `control.hold.override_asked` | Helm | Someone wants to end such a hold, and it takes a second person. The hold is still on | Built |
| `control.hold.overridden` | Helm | Someone else ended a hold that a person placed for their work on equipment | Built |
| `agents.answer.given` | Seer | Seer answered a question | Built |
| `agents.lesson.added` | Seer | A lesson was added | Built |
| `agents.lesson.updated` | Seer | A lesson changed | Built |
| `agents.lesson.removed` | Seer | A lesson was removed | Built |
| `agents.lesson.drafted` | Seer | Seer drafted a lesson from a closed case, for a person to accept | Built |
| `agents.lesson.declined` | Seer | A person declined a drafted lesson | Built |
| `agents.knowledge.drafted` | Seer | Seer drafted what is known about a thing, or a change to it, for a person to accept | Built |
| `agents.knowledge.changed` | Seer | A person changed what is known about a thing | Built |
| `agents.knowledge.doubted` | Seer | Evidence for what is known about a thing no longer holds | Built |
| `agents.knowledge.declined` | Seer | A person declined a draft of what is known about a thing | Built |
| `agents.hypothesis.posted` | Seer | Seer posted a possible cause on a case | Built |
| `agents.proposal.*` | Seer | Seer proposed a change for a person to approve | Planned |
| `records.site.set_up` | Dossier | What a site has Dossier read was set or changed | Built |
| `records.site.taken_down` | Dossier | Dossier stopped reading for a site | Built |
| `records.document.read` | Dossier | A new version of a document was read, and is the current one | Built |
| `records.document.held` | Dossier | A new version says far less than the one before, and waits for a person | Built |
| `records.document.failed` | Dossier | A new version could not be read | Built |
| `records.document.let_through` | Dossier | A person let a held version through | Built |
| `records.document.refused` | Dossier | A person refused a held version | Built |
| `records.document.gone` | Dossier | A source no longer has a document | Built |
| `records.document.back` | Dossier | A source has a document again that was gone | Built |
| `records.names.waiting` | Dossier | Names in a document wait for a person to say which things they are | Built |
| `records.name.decided` | Dossier | A person said which thing a name is, or that it is none | Built |
| `records.connection.waiting` | Dossier | A drawing joins two things, and Lattice has nothing between them | Built |
| `records.connection.accepted` | Dossier | A person said that a connection is so, and Lattice has it now | Built |
| `records.connection.refused` | Dossier | A person left a connection out | Built |
| `identity.actor.added` | Badge | Somebody acts at a site who didn't before | Built |
| `identity.actor.changed` | Badge | What a site says of somebody changed | Built |
| `identity.actor.left` | Badge | A site's setup no longer has somebody | Built |
| `identity.actor.switched_off` | Badge | A person switched somebody off, so they get no new work | Built |
| `identity.actor.switched_on` | Badge | A person switched somebody on again | Built |
| `identity.site.set_up` | Badge | Who acts at a site was set or changed | Built |
| `identity.site.taken_down` | Badge | Nobody acts at a site any more | Built |
| `ha.state.changed` | Relay | A Home Assistant entity's state changed (bridge) | Built |
| `ha.event.fired` | Relay | A Home Assistant event fired (bridge) | Built |
| `scada.tag.changed` | Relay | A tag of a control system has another value or quality, or is said again (bridge) | Built |
| `tracks.scan.taken` | Relay | A traffic sensor looked at everything it sees (bridge) | Built |
| `z2m.device.reported` | Relay | A Zigbee device said something, as Zigbee2MQTT sent it (bridge) | Built |
| `outlook.report.issued` | Relay | A source outside, such as a weather office, said what it expects (bridge) | Built |
| `demo.reading.taken` | Relay | The demo's sample reading | Built |

## Names any piece may use

Each piece has its own plumbing with the same names, and that is fine: they mean the same thing everywhere and never
cross a piece boundary. `Model`, `Config`, `NodeConfig`, `HttpConfig`, `NatsConfig`, `RelayConfig`, `Bus`,
`MemoryBus`, `RelayBus`, `Outbox`, `Database`, `Store`, `MemoryStore`, `Who`, the `…Service` class of each piece,
and request bodies ending in `In`, `Body`, `Request`, `Patch` or `Update`.

## Where the words collide today

The audit of December 2026 found these. A row marked **Done** has been renamed; the rest are recommendations for
the owning piece, to do when it next touches the code. The checker reports the ones a script can see.

| Collision | Where | Recommendation |
|---|---|---|
| `Case` is also Sigint's benchmark case | `sigint/benchmarks/datasets.py` | **Done** ([sigint#32](https://github.com/areed145/sigint/pull/32)): `BenchmarkCase` |
| `Source` is also Sigint's data source protocol | `sigint/runner.py` | **Done** ([sigint#33](https://github.com/areed145/sigint/pull/33)): `DataSource`, with `Source` kept as an alias |
| *source* means four things: a message's publisher (Relay), a record's system (Lattice), an alert's series or asset id (Sigint's `Alert.source`), a lesson's origin (Seer's `Lesson.source`) | all four | Keep `source` for the publisher. **Done** for Sigint ([sigint#140](https://github.com/areed145/sigint/issues/140)), whose alert field is `asset`, and for Seer ([seer#43](https://github.com/areed145/seer/issues/43)), whose lesson has an `origin`. The old names are still read, and sent beside the new ones until [relay#403](https://github.com/areed145/relay/issues/403). Lattice says *record source* in prose |
| *kind* means a message kind (Relay), an entity kind (Lattice) and an alert's detector family (`anomaly`, `forecast`, `drift`) in Sigint's `Alert.kind` | Relay, Lattice, Sigint | Keep *kind* for messages; Lattice says *entity kind* outside its own code. **Done** for Sigint ([sigint#140](https://github.com/areed145/sigint/issues/140)): its field is `detection` |
| *severity* is `low`, `medium`, `high` on Sigint's Python `Alert` but `info`, `warning`, `critical` on the kind | `sigint/alerts.py`, `sigint.alert.*` | **Done** ([sigint#33](https://github.com/areed145/sigint/pull/33)): `info`, `warning`, `critical` everywhere; the old names still read |
| *priority* is `low`, `normal`, `high`, `urgent` in Dispatch but `low`, `medium`, `high`, `urgent` on Sigint's alarm record | `dispatch/models.py`, `sigint.alert.*` v2 | **Done** (Release 1): Sigint's alarm records use `normal` |
| *escalate* means a task ran late (Dispatch) and an alert got worse (Sigint's `transition: escalate`) | `dispatch`, `sigint/alerts.py` | Sigint's transition is published as `alert.updated`; rename the internal transition to `worsen` |
| *action* is a Helm command's verb (`light.turn_on`) and Conn's allowlisted click | `helm/models.py`, `conn/actions.py` | Keep both, qualified: *command action* and *Conn action* |
| *correlation* is the envelope's chain id and, in Sigint, a statistical correlation (`CorrelationBreak`) | Relay, Sigint | Keep both; in Sigint's prose about messages say *correlation id* |
| *incident* names Sigint's look-back module (`sigint/incidents.py`) and the post-incident flow in the architecture | Sigint, Relay docs | A case is the unit of work. Rename the module to `lookback.py` and say *post-case review* |
| `Outcome` in Dispatch's processes is what a process wants next, not how a case ended | `dispatch/processes.py` | **Done** ([dispatch#10](https://github.com/areed145/dispatch/pull/10)): `NextSteps`, with `Outcome` kept as an alias |
| *merge* is Lattice's entity merge and Dispatch's triage merge of two cases | Lattice, Dispatch | Keep both, always with the noun: *entity merge*, *case merge* |
| *review* is Lattice's queue and Dispatch's look back on a case | Lattice, Dispatch | Lattice keeps *review*; Dispatch says *retrospective* |
| *panel* is a plug-in in Conn and a widget in the Lattice and Sigint terminal consoles | three consoles | Same idea, one box on a screen; listed for all three |
| *component* is a Relay last value and the [Components](components.md) page about pieces | Relay | Rename the page's sense to *what each piece changes*; *component* means a last value |
| Who did something is `actor`, `person`, `assignee`, `by`, `requested_by`, `asked_by` and `viewer` | every piece | Keep the verb-specific fields; on events always `by` for whoever caused it |
| *alert* is everything Sigint raises and one of its three classes, and *event* is a published fact and another class | `sigint.alert.*` `data.class` | **Done** ([sigint#140](https://github.com/areed145/sigint/issues/140)): the classes are `alarm`, `notice` and `log`, from version 3 of `sigint.alert.*`. Alarm files with the old words still read |
| *severity* is how far past normal an alert is (`info`, `warning`, `critical`) and what an alarm record's consequence is (`minor`, `major`, `severe`) | Sigint's `AlarmRecord.severity`, sites' `alarms.yaml` | **Done** ([sigint#140](https://github.com/areed145/sigint/issues/140)): the record's is `consequence_level`, and the old name still reads |
| A reading's entity kind is `entity` at the houses and `tag` at the drills' other sites, and `tag` is a position in the process in Lattice's plant example | each namespace's ontology | Keep the kinds, since ids and selectors rest on them, and give each its entity class |
| *area* is Home Assistant's room and Dispatch's place with a role | the home ontology, Dispatch's `areas` | Keep both keys. The home kind's label becomes *Room* |
| Lattice's own published subjects were drafted as `lattice.<namespace>.…` | the architecture page | The second token is always a site; the namespace goes in `data` (Release 1 does this) |
