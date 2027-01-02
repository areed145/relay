# Changelog

All notable changes to Relay. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and
versions follow [Semantic Versioning](https://semver.org/).

## Unreleased

### Security

- A copy of a site's key can no longer listen to that site, send it a command, or delete what it stores (#717). The limits are in `deploy/nats/hub.sitekeys.conf` and `hub.twolinks.conf`, so only the hub changes:
  with `HUB_CONF` set, make NATS there again. *Security* says what a copied key can still do.

### Added

- Switch between the terminal console and the web page both ways (#895): **Web page** at the top right of the console, or `B`, and **Terminal** in the web page's header. The console's side is in the shared
  `switcher.py`, so every piece gets it.
- Messages per second of each source over the last hour (#897), as a stacked graph on Home in the terminal console and under the cards on the web page, and at `GET /api/traffic/history`. Home now has
  the node at a glance above the sites and sources it hears. The counts are in memory only, so the graph starts again with Relay.
- Sigint, Dispatch, Helm and Badge are behind the one sign-in at the gateway too (#892), and Badge has a name there. Give each a `sign_in` before `DOOR_AT` is set. Programs go on with their own tokens, at the paths outside
  `/api/` too, which a piece's line in the Caddyfile now names.
- A new site joins with one line on its machine and a person's yes at the hub (#874): `ops_os.py new-site` there gives the line, waits, and takes the yes. The line has a code that works once, and lets nobody in by itself: both screens show the same check first. The wizard asks a hub
  how new sites reach it, over the network that is there or over Tailscale, which the line then offers to a machine that can't reach the hub. In `bundle.yaml` it is `joins`. It opens port 8097 there, for asking and nothing
  else, and runs `ops_os.py let-in` on the hub's machine. [How](docs/how-to/add-a-site.md). A hub without `joins` runs as before.
- A hub that runs from a checkout of Relay, such as the lake, can let sites in with a code too (#887). Its sites are listed in a folder beside the checkout, and `ops_os.py up` with that folder has NATS and Relay run on the checkout's files
  with the sites added. The folder's `compose` makes them again at each update. Without a site and `joins` they are the checkout's own, to the letter, and a hub without such a folder isn't touched. [How](docs/how-to/add-a-site.md#at-a-hub-that-was-set-up-by-hand).
- A site that joins over Tailscale can be a site there, and not a machine of whoever signs it in (#889): `tag` in `joins` names one of the tailnet's tags, and [the guide](docs/how-to/add-a-site.md#with-tailscale) has the rules that hold it to three
  ports at the hub. A hub that the tailnet reaches through a router is found too.
- One sign-in for the pieces' pages (#884, decision 42), Relay's first: with `DOOR_AT`, people sign in at the gateway with Badge's door, and Relay gets their own token. It can check it: with `sign_in`, its HTTP API takes a
  person's token beside `RELAY_TOKEN`, and their groups say what they may change. Without these settings nothing changes. *One sign-in for every name* in *A name for each piece*.
- Each line of the synthetic gas field says what it carries (`service`), and both fields' ontologies color gas, water, lift gas and oil apart on a map (#878). They need a
  Lattice that knows `sorts` (areed145/lattice#176) and reads a detail with its unit (areed145/lattice#178). A test checks that each line fits a sort (#882).
- At the lake, Dispatch goes by Badge for the homes too (#752): somebody switched off in Pocket ID gets no more work or pages, and a step can't go to a name that Badge doesn't have. Who is on call doesn't change.
- A release has Badge too, now that its repository is public (#783), and the synthetic sites' months on GitHub run with it.
- At a hub, the wizard asks how people sign in to Conn (#871): with a word each as before, with a passkey from the Pocket ID that now comes with Badge, or with a sign-in that the site has already, which stays as it is.
  In `bundle.yaml` it is `sign_in`. `ops_os.py invite` gives somebody the link for their first passkey. Pages go out with Badge and Pocket ID stopped. `deploy/site/trial_passkeys.py` tries all of it. A hub that has no
  `sign_in` runs as before. It needs a release with Badge and Pocket ID in it.
- At the made-up sites and in the gas lift drill, a start after a trip or a power cut takes a second person, and both say that everybody is clear of it and that the cause is known (#866). Nothing starts while somebody
  works on it or on what it feeds. Taking off somebody else's hold takes two people, and its owner is paged. The made-up crews hold what they work on, and say why it stopped, and Conn shows a
  start button at those sites, since the made-up control system says what each thing can be told. Nothing changes at a site whose
  policies have no `restart`. Take the new Helm, Conn and Dispatch first, and load the kinds again: onboarding a site does that.
- A site can list what takes two people to turn off or loosen (#748): alarms in Sigint and Dispatch, rules and processes in Dispatch, policies in Helm. Nothing is listed unless a
  site says so. `tools/onboard.py` sends an alarms file's `second_person`, says what waits for a second person and goes on with the rest, and takes `--why`. The gas lift drill's field
  lists its header alarm. *What takes two people* in *Onboard a site*, and decision 40. Load the kinds again before a site lists anything: onboarding it does that.
- A site that works alone can have neighbors (#88): when none of its own ways took a page, it asks them to send it, with no hub in between. In the wizard it is `neighbors` and
  `add-neighbor`, and in the notify bridge `neighbors` and `stand_in`. `deploy/site/trial_neighbor.py` tries it. Both sites need this release.
- `ops_os.py upgrade` takes a site to a new release, and `rollback` undoes it (#824). It copies the stores first, starts the pieces one after the other, and stops at the first that isn't ready.
  `deploy/site/trial_upgrade.py` tries both, with an upgrade that fails.
- One shape for what any piece can show about one thing (#32): *Cards about a thing* in the reference, and decision 39.
- The wizard installs a hub (#735): every piece with its own config and tokens, a word for each person to open Conn with, and Dossier and a model for Seer if they are wanted.
  `add-site` finds such a hub by itself, and lets a site in with one command. `deploy/site/trial_hub.py` tries it.
- Ocant's drawings and scanned datasheets come with their text behind the picture (#860), so a Dossier without the extra `scan` reads them.
- A hierarchy of flow at the oilfield and the offshore field (#838): where the oil and gas end at the top, and what feeds each thing under it. Conn's Places has it beside the equipment.
  Lattice has to have areed145/lattice#160 before it takes the ontology, and Sigint areed145/sigint#216, or a well counts as a part of the sales meter.
- The gas-lift drill no longer fails by chance when Teams has a page before the phone (#865).
- The offshore site's maintenance plans, spare parts and permits read as words on a thing's page, such as *every 30 days* and *20 days to get* (#856). It takes a
  Dossier with areed145/dossier#24.
- A thing's page shows its open work orders, permits, spare parts, downtime and more at the three synthetic sites (#845): their `documents.yaml` says under `cards` which
  rows make which card. Onshore has made-up spare parts and downtime now. *Cards about a thing* says what Sigint, Helm, Seer and Dossier have, and that a piece can be told
  the `namespace`. Dossier has to have areed145/dossier#21 before it takes the sites' setups.
- Ocant and Onshore break down in levels (#828), where most of what they have was straight under the field. Ocant has areas, systems on its large platforms, and each line and
  camera where it belongs. Onshore has areas of five pads, and leases, which are things with an outline now. Everything keeps its id and is still part of all that it was. At a hub that
  runs one, send its folder to Lattice again. Sigint has to have areed145/sigint#215 first, or a platform shows no readings.
- Onshore's lift gas and water lines and the airport's taxiways are things in Lattice (#831), and their map files name them, so that Dossier matches each shape. The airport's taxiways,
  navaids and lights are under their runway, and each camera under its bag line. *Architecture* says that everything a person can tap in Conn is a thing in Lattice. At a hub that runs
  one, send its folder to Lattice and to Dossier again.
- One command backs up every piece of Ops OS on a machine, encrypted, and one puts them all back on an empty machine (#744): `deploy/site/backup.py`, with *Rebuild from a backup*
  and decision 38. A rebuilt hub runs no command until a person lifts the hold, and pages nobody about what they have answered. Needs a Helm with `hold-all` and a Dispatch with `rebuilt`.
- A site's register can say what people call each reading, in `labels.csv` (#835): *water in the gas* for `wet`. The oilfield, the offshore field and the airport do. It is the tag's
  `label` in Lattice, which names its chart. Load the registers into Lattice again.
- `deploy/site/trial.py` without `--relay` installs the newest release (#733), and CI does that every Monday, signed in nowhere.
- The page of a made-up camera shows its picture too (#814), without a case. Conn has to know `page` first. The hub lists all 45 cameras
  of the gas field at the 200 wells it is drawn with there, and not only the nine of the first 40 wells. Run `add.py` again at a hub that has the sites.
- Ocant has made-up cameras (#810): over the compression deck and its flare, on the gas wells' lines, and at the landings of Satellite 2 and four jackets. They show which trains run, how
  much is flared, ice on a line, a shut valve, and who is still out there. At a hub that runs it, send its folder to Lattice again, run `add.py` again, and start the simulator and Conn again.
- The synthetic gas field has made-up cameras (#809): over each pad, at its two lease gates, and on each station's flare. A gate's shows who of the crew came and left. The gates are
  new things in its register, and Lattice's new relation `behind` says what is reached through which. At a hub that runs it, send its folder to Lattice again, run `add.py` again,
  and start the simulator and Conn again.
- The synthetic airport has a made-up camera over each bag line (#746), so a case about a jam there shows one, from when the alarm went off and from now. `cameras: true` in
  a site's `simulator.yaml` serves them, and a new Lattice relation, `sees`, says what each has in its picture. The homes' namespace has that relation too. `deploy/sims` lists
  the two at the hub's Conn, which has to know `cameras` first. No camera of a home is listed.
- The wizard installs a site that works alone (#797): Sigint, Dispatch and a place for readings beside Relay, with its own pager. A feeder can become one, and keeps its keys and messages.
  `onboard.py --only` sends just the parts that are named, and a release names an InfluxDB.
- A practice says by when it starts and by when the first page comes, and how long that can take for each upset (#825). A surprise is one that is found within the hour,
  where the seat has at least two of those. **Start the simulators again** to have it.
- A person can practice at a synthetic site (#745): Conn asks its simulator for an upset, one they pick or a surprise, and the simulator scores what they do beside the answer key
  once it is over. `practice` in `simulator.yaml` is the key Conn asks with, and without one nobody can. `deploy/sims` has it for the three sites, `keys.py --more` makes it, and
  *Run the simulators beside the homes* has the steps. **Update Conn and Dispatch first.**
- In a synthetic crew, a team that is paged for its own step does it also when a real person has the case (#745). It waited for good before.
- The synthetic gas field and airport have a daily round (#791): the crew walks it, and now and then reads something bad, which opens a case of its own. The score of an upset
  leaves those out. Needs a Dispatch with `routines` and `findings`.
- The synthetic oilfield goes by the name Onshore, and the terminal consoles' project picker shows a project's label where its piece gives one (#798). Its namespace is still `field`.
- Ocant goes by its name in Conn, and its map has OpenStreetMap under it at a hub that runs the made-up sites (#794): the USGS has photos of the United States only.
- `deploy/sims` runs Ocant beside the oilfield and the airport (#695), and *Run the simulators beside the homes* has the steps for a hub that runs those two. `keys.py --more`
  also makes a new crew's keys, and `sim/kit/lean.py` copies any site's folder without Seer's part.
- Ocant's crew comes from Badge on the test stand too, and the steps for a running hub send Badge the crew before Dispatch asks for it (#695).
- Conn's web version opens on the map, laid out as Fuzer's Tower (#731): the roadmap, *Replacing Fuzer* and the conventions say so. The panels are at `/panels`.
- Ocant, the offshore field that Fuzer was tried on, is the synthetic offshore site, `sim/ocant` (#743): 177 wells, 1,145 readings, its own drawings, procedures, work orders and
  logs, and a world that answers, with a crew of eight and seven upsets. It takes the place of the field in Matagorda Bay, which was never released.
- `sim/kit/records.py` makes the database of a synthetic site's records, with every date moved to the day the exercise begins (#743).
- A register can say what other systems call a thing or a reading: a column `id:<scheme>` in `elements.csv` or `attributes.csv` is one more identifier in Lattice (#743).
- `sim/documents.py` reads Ocant's documents too, and can be given one site. It scores which things are recognized on a drawing that is a picture (#696).
- Only Ocant comes over from Fuzer (#507): the plan covers its 50 kinds of work, and says where each of Fuzer's workflow features and scheduled jobs goes. Decisions 34 and 35:
  Dispatch holds the plan of the work ahead, and Seer the skills. *Plan*, *booking*, *work window*, *resource* and *skill* are in the glossary.
- Decision 33: Conn has a Grafana of its own for charts, at `/charts/` of Conn's address (#729). *View* is in the glossary.
- *Widget* in the glossary (#757): a page of another service that Conn shows in a frame, apart from a panel, which asks a piece of Ops OS.
- What Relay is, in its own pages (#677): how the pieces connect, with events on NATS and requests over HTTP. Decision 27 is accepted.
- A gateway for a site (#737): `deploy/gateway` runs Caddy with a name for each piece, such as `dispatch.<address>`, for calls between machines. A site that has a Caddy
  imports `pieces.caddy` there. It passes on the caller's own token and decides nothing. *A name for each piece* has the steps.
- Agents on other machines reach Dispatch's, Helm's and Sigint's MCP servers through the gateway (#738), at `https://dispatch.<address>/mcp`. Each is off until
  `gateway.env` names it.
- Decision 32 (#723): Badge, a ninth piece for who is acting: people, agents and services, with Pocket ID inside it for passkeys. It starts with the airport's made-up crew.
- `tools/onboard.py` sends a made-up site's people to Badge (#751), as `badge` in `site.yaml`, before Dispatch's part. The airport's crew of eight is the first. Relay has the
  `identity` kinds; to take them, add `identity` to `topology.domains`. `sim/kit/stand.py` starts Badge where it is installed.
- Badge for the simulators at a hub (#767): `deploy/sims` has Dispatch go by Badge's list for the two made-up sites and no home, `keys.py --more` adds the keys that a hub
  doesn't have yet, and the field's crew of ten is on the list. *Run the simulators* has the order to do it in. A hub whose `deploy/sims` is pulled needs Badge, or `badge`
  taken out of `lake/dispatch.yaml`.
- Releases of all eight pieces together (#733): the **Release** workflow and `tools/release.py` take each piece at one commit, with Relay's client at the release's own,
  run every drill on them, and build, try and publish an image of each. *Make a release* has the steps. The conventions no longer ask each repo for a `release.yml`.
- A site is one install, the site bundle, in one of three sizes, which a wizard picks (#683, decision 28).
- A wizard that installs a site that sends its data to a hub (#734): `deploy/site/ops_os.py setup`. `add-site` is the hub's part, in one command that puts everything back if the
  hub doesn't take it. *Install a site* has the steps. Relay's image now has the message kinds of its bridges, and `z2m.device.reported` is one of them.
- After an outage, what happens now reaches the hub ahead of the readings that catch up (#689). A site can have a second link that carries only those, with a key of
  its own: `deploy/nats/hub.twolinks.conf` and `leaf.twolinks.conf`, `link_key.py --readings`, and `topology.readings`, which says which domains they are.
  *Security* has the steps. A house that doesn't change its env file runs as before. New set-ups get both links.
- Weather warnings for the houses (#704): `LAKE_WEATHER` and `LAKE_WEATHER_COUNTY` in `hub.env`, `HEWIE_WEATHER` and `HEWIE_WEATHER_COUNTY` in `leaf.env`. Off by
  default. Both houses' settings have the domain `outlook`, so the hub makes one more stream (10 MB) when it is updated.
- Three teams work a thunderstorm at the synthetic airport at the same time (#579): operations tell the airlines, the tow crew count everyone in, and tech ops try
  the standby power. In `crew.yaml`, `together` is what several teams do at once, and in `upsets.yaml` a key can have `together`, which the score checks. The glossary
  has *branch*. It needs a Dispatch whose steps can have one.
- What is expected from outside (#581): the bridge `nws` reads the US National Weather Service's warnings and publishes `outlook.report.issued`, and `GET /api/state`
  has the last report of each source. It is off by default. [Bridges](docs/explanation/bridges.md#weather-warnings) has the settings.
- At the synthetic sites a storm, a freeze and freezing rain are forecast hours before they come, and the score checks that Conn showed it (#581). Their hub needs
  `outlook` in `topology.domains`, its route in `state.routes`, and the new kind: run `deploy/sims/add.py` again.
- Each site's link to the hub can have a key of its own (#690), good for that site alone: it can't publish as another, or delete what the hub stores.
  `deploy/nats/hub.sitekeys.conf` and `leaf.sitekeys.conf` are the settings, with a NATS account for each site's link, `deploy/nats/link_key.py` makes a key without showing it, and *Security* has the steps and the way
  back. It needs NATS 2.14.10 or later. A house that doesn't change its env file runs as before. `relay check` at the hub says when NATS is too old.
- What isn't safe now has no price (#671): the words, the decision record, and what gas and lightning rule out at the synthetic sites. In a new upset at the
  oilfield, `trips-into-gas`, a unit trips and gas leaks in its building minutes later, and the score checks that nobody chose to start it. In `upsets.yaml` a key
  can have `cases` and `then`, and in `crew.yaml` a step can have `instead`.
- The kind `records.document.back`, for a document that a source has again (#665).
- The synthetic airport's register has each gate's timetable and turn, what a runway takes, and the deicing tank's size and deliveries (#638), so whoever asks Seer
  when flights recover, or whether the fluid lasts, can look them up.
- The synthetic shale gas field offers Seer's gas methods, which read their tags from Sigint (#512). Each is checked against what the simulator then does. A well's
  choke is now as far open as its own curve needs for its gas, where it was a fixed figure; no rate or pressure changed, and nothing is new in what a simulator keeps.
- The roadmap says what runs at the lake on December 29 (#708): Dossier, notes and Seer's methods are in, and what is built and still waits is listed.
- *The smallest step*, a rule for every screen (#580): every alarm and every thing offers "I know, later", and what stops or silences things says how much before
  the tap.
- Words, kinds (`work.note.*`) and links for notes and reminders, for an alarm that is put off, and for a case that waits until everything is back (#578, #580).
  The synthetic oilfield and airport wait (`back_for`), and the oilfield's alarm is on the pad's power again. A gate at the airport says how long it is behind.
  Load Dispatch's kinds at the hub before its new release, and give the notify bridge a link for `note`.
- The options of a decision can be compared by what each costs (#635): the words, the links between Dispatch, Seer and Conn, and a decision record. The synthetic
  airport's stuck aircraft and the synthetic oilfield's tripped compressor have estimates, and the airport has a Seer, with no model, that compares them.
- The architecture page says how Conn runs one of Seer's methods (areed145/seer#78): it reads the readings as the person and hands them to Seer.
- The synthetic oilfield and airport keep who is out at a place (#577). Somebody is in the building when the gas comes, or on the ramp in the storm, and the case has to
  name them, which the score checks. In a new upset, `goes-quiet`, something happens to whoever is out, and the check-in they miss has to page somebody else.
  A site gives it with `out` in `upsets.yaml`, and `clear` and `heard` in `crew.yaml`. The hub's Relay needs `links.visit`, so that a reminder opens Conn's page.
- The words visit and check in, and the kinds `work.visit.started`, `.checked_in`, `.missed` and `.ended` (#577).
- The synthetic airport has a Seer with the airport pack (#638), and two more readings: how many flights an hour the open runways take (`FEED.rate`), and
  when the truck with deicing fluid comes (`DEICE.truck`). Send its register again with `tools/onboard.py`.
- An airport pack, `packs/airport` (#638): after a storm or a closed runway, when flights are back on time and how many are canceled; and whether the deicing
  fluid lasts, and when to order more.
- A homes pack, `packs/homes` (#637): with the heat off, how long until pipes are at risk; whether heating or cooling runs longer than it used to in the same
  weather; and whether a garden zone needs water or the rain did it. They count an hour or a day without a reading as unchanged, since Home Assistant sends only changes.
- An oil and gas pack, `packs/oil-and-gas` (#512, #514): seven calculations for Seer, those a shale gas field needs first. They are a gas well's decline, whether it lifts its
  water, choke wear, a compressor stage's efficiency, vibration, a pipe's wall and CO2 corrosion. The synthetic oilfield has it through `packs` in its
  `scenario.yaml`, and `.github/workflows/packs.yml` checks it beside Seer.
- A house has a place on the map: the load from Home Assistant gives its record in Lattice the latitude and longitude that Home Assistant has, and a folder written with
  `--save` leaves them out (#617). `deploy/sims/add.py` adds the made-up sites to a map background that the hub already has for its homes.
- Seer's ten methods are on the Fuzer page, and a lesson draft can be an agent's own (#514).
- The roadmap says what runs at the lake as of December 28, 2026, and the gaps, projects and oilfield pages leave out what is fixed (#653, #441).
- The conventions list only the differences between pieces that are left (#338).
- What is known about a thing: its words, and the kinds `agents.knowledge.drafted`, `.changed`, `.doubted` and `.declined` (#599).
- A lesson draft: its words, and the kinds `agents.lesson.drafted` and `agents.lesson.declined` (#28).
- Bridges for ADS-B receivers (`adsb`, the `aircraft.json` of readsb and dump1090) and radars (`asterix`, categories 048 and 034 over UDP). Both publish `tracks.scan.taken`, with everything the sensor sees as GeoJSON (#597).
- The synthetic airport has aircraft, and a made-up ADS-B receiver and approach radar that see them (#597). Its hub needs `tracks` in `topology.domains`, a route for it in `state.routes`, and the new kind: run `deploy/sims/add.py` again.
- Seer holds the calculation methods, and no model does the math: a decision record, the words, and the plan for replacing Fuzer (#507, #514).
- The synthetic oilfield and airport have a map (#583, #585): `register/places.geojson` gives each thing a made-up place in longitude and latitude, at any size of the field, and `tools/register.py` reads such a file for any site. `sim/northfield/gis` and `sim/airport/gis` have example GeoJSON and shapefiles.
- The synthetic sites have a scanned datasheet and a scanned drawing, made by `sim/kit/scan.py`, and `sim/documents.py` scores how Dossier reads them (#621).
- The synthetic sites have limits in their documents, a trip table on the oilfield's drawing and a list of settings at the airport. `sim/documents.py` runs
  Sigint too, and checks that each is beside Sigint's own and that a person's answer is kept (#591).
- The synthetic sites have an equipment list in their maintenance systems, and their things have a maker, a model, a serial number and a rating in Lattice from it. A
  datasheet and a walk past the nameplates disagree with it on purpose. `sim/documents.py` checks all of it (#596).
- The synthetic sites have a list as Excel or CSV and an instruction in Word, and `sim/documents.py` scores how Dossier reads them (#608, #609).
- The synthetic sites have Dossier read their map files too, and `sim/documents.py` checks that the lines land where the things they join are (#586).
- The eighth piece, Dossier, has a decision record, its words in the glossary and its kinds (`records.*`) in `examples/kinds`. The synthetic sites have a drawing,
  a procedure and a database table each, and `sim/documents.py` scores how a real Dossier and Lattice read them against a key. `tools/onboard.py` sends a site's
  `dossier` part, and leaves it out where Dossier doesn't run (#587).
- The synthetic sites' maps in Conn have a satellite photo under them, from the USGS (#595), when they run beside the homes. A test stand still asks nobody outside. `add.py` adds it for the
  made-up projects only. Conn has to be updated first, since an older one refuses a config with `map`.
- The glossary, the alarm philosophy and the architecture say that an alarm still on when its case is closed opens a case again (#564), and `examples/kinds` has what Dispatch says about it.
- `examples/kinds` has the other pieces' kinds as they are now: a case's `site`, an answer's `namespace` and a command's `call` (#559).
- The side-by-side drill checks that every piece names the same three projects, and that each alert, case, command and answer is in exactly one (#458).
- One project at a time in Relay too (#554). A site's config says its `namespace` and whether it is an `exercise`, its heartbeat tells the hub, and `N` in the
  console picks one. `GET /api/projects`, `project=` on messages, the tail, values, sources and sites, and the MCP tool `list_projects`.
- One picker for projects in every console (#550): `src/relay/projects.py`, copied to the other pieces by `tools/sync_devkit.py`. `N` shows one project at a
  time or all of them, a console opens on the node's own, and what is open in another real one still shows. Onboarding tells Sigint that a site is
  an exercise, as it tells Dispatch and Helm, so Sigint has to be updated first.
- [Replacing Fuzer](docs/ops-os/fuzer.md): where each of Fuzer's capabilities goes in Ops OS, what is left behind and the order, with a phase and
  backlog for it (#506).
- The simulators' added Compose file is two, `compose.relay.yaml` and `compose.pieces.yaml` (#504), since a hub may run NATS and Relay apart from the other pieces, as the
  lake does. Helm and Dispatch get the name they reach Lattice by. `grow.py --without-seer` writes the field without
  its made-up lessons and Seer's step, for a node whose Seer keeps the homes' lessons or doesn't work Dispatch's tasks.
- The simulators can run for good beside the homes (#464): `deploy/sims` has their machine, the script that makes their keys and the one that adds both sites
  to the hub's own files, and [Run the simulators beside the homes](docs/how-to/run-the-simulators.md) has the steps, rehearsed in containers with a real InfluxDB.
  In `simulator.yaml` and in a site's Relay, addresses come from the environment, `${NAME:-default}`. An approval page links to its command.
- The homes can be loaded into Lattice every 10 minutes (#557): `entity-service-sync` and `ha-registry-sync` in the hub's compose file and `ha-registry-sync` in
  the leaf's, off until `COMPOSE_PROFILES` has `loaders`. A read that fails changes nothing. By hand too, a load is now refused when Home Assistant is
  still starting, the entity service has stopped refreshing, a kind of thing Lattice has is gone from it, or it has less than 80% of a source's records;
  `--force` loads what is really gone. The other house writes with a token of its own, which needs Lattice's main.
- A synthetic site's score leaves out what other projects on its node do meanwhile (#498): a house's case or command counts only when
  the site's crew had a hand in it.
- Made-up people work where real ones sign in (#492), and do nothing to what is real (#493). Each of a synthetic site's crew has a token of their own at Conn and Helm
  (`people` in `simulator.yaml`), and the side-by-side drill has one try the house's case, its light and somebody else's name. It has a stand-in for the provider
  that real people sign in with. The airport's night manager is mia now, since the oilfield has a nia.
- A limit on what one site may keep in a domain at the hub (#459): `max_msgs_per_subject` in `topology.domains`. A site that floods it pushes out its own
  oldest messages and nobody else's.
- A site can say which historian its readings are in (#471): `historian` under `sigint` in `site.yaml`, a name from Sigint's own file. The synthetic
  oilfield and airport each have one of their own, written by their own Relay, and a test run fails if a reading of theirs is written to the node's.
- A synthetic oilfield on the simulation kit, `sim/northfield` (#461): gas lift wells on pads, compressor stations, water disposal, power, radio and weather,
  with seven upsets and their answer keys. `grow.py` writes it at any size from 40 wells up.
  One well a week is worked on as planned, and raises no alarm. Its simulator also starts in an empty folder (#494).
- The outage drill switches its pump by what it can do, `switchable.turn_on` from Helm's action catalog, and checks that an action no
  pump has is refused by name (#81).
- The side-by-side drill (#458): a house, an oilfield and an airport on one set of pieces, with an alarm in each. It checks that every alarm opens one
  case and pages only its own project, that an exercise rings nobody who isn't taking part, and that one project can be taken away. Conn's list says
  which cases are an exercise's (#455).
- A site can say it isn't real (#455): `exercise: true` and `taking_part` in `site.yaml`, which `tools/onboard.py` passes on to Dispatch and Helm.
  The notify bridge sends a page marked `exercise` only to the people it names, never to `everyone`.
- A synthetic site's crew can share a case (#472): a step waits for the role it is for, and whoever is paged about a late step looks at the case
  again, so one person's mistake no longer lasts until the end.
- A synthetic site can have readings that are words, such as a well's mode, and planned work that raises no alarm, also while its simulator was off (#467).
  The toy field has a well worked on each week. In a site's `attributes.csv`, `own` makes a tag another name of its element.
- A kit for synthetic sites, `sim/kit` (#460): a world that is stepped a minute at a time, its control system, something that goes wrong about once
  a week, a crew of made-up people who respond through Conn, and a score against an answer key that no piece sees. `sim/toy`, with two
  wells, lives through a month of it on a fast clock, each Monday, and any week of it can be run again from its seed.
- The plan for a synthetic oilfield and airport beside the homes on the same pieces (#450): [Three projects, one Ops OS](docs/ops-os/projects.md), with its
  phase in the backlog tool, the gaps it found (29 to 33), and *project*, *exercise* and *upset* in the glossary.
- A synthetic airport on that kit, `sim/airport` (#462): two runways, two concourses, what a flight needs before it can leave, and a day's
  schedule to be late against. Eight things go wrong there, from a thunderstorm to a flight feed that freezes, and two teams answer.
- Three teams work one case at the synthetic airport (#462): operations decide about an aircraft stuck on a runway, a tow crew gets it off, and
  tech ops inspect the runway before it opens.
- The synthetic airport says that it is an exercise (#462), so its pages begin with "Exercise:" and its commands reach only an adapter for exercises.
- The words for Helm's action catalog, in the glossary (#81).
- The words for a position in the process and for an installation of equipment at it, in the glossary, and how a swap keeps both
  histories on the architecture page (#77). Lattice does it.
- A copy of a shared file that differs from its source turns Relay's *Dev kit* workflow red (#439), each night and when a source changes: the
  sign-in check, the terminal's files and the rest of what `tools/sync_devkit.py` writes. Before, only a check by hand noticed.
- The home ontology says what is `lockable` and `switchable`, and the gas lift field's which wells are `gas_lifted` and which units
  `startable` (#76). Both drills check it, and the words are in the glossary. They need Lattice's main: update Lattice before loading
  `drill/freezer/lattice/home.yaml` again.
- The freezer drill sells the fridge while its alarm is on (#381): retired in Lattice, Sigint stops watching it within seconds and closes the
  alert as `retired`, and the case stays open for a person and says who did it and why. In every drill Lattice publishes on Relay now.
- What a case costs orders cases of one priority (#350), in decision 21: an alarm record says what is lost while its alarm stands, the alert carries it as
  `loss`, Dispatch adds it up and Conn lists the largest first. `loss` is in `examples/kinds/sigint.yaml` and in the glossary. In the gas lift
  drill the trip loses what its 23 wells make, and Conn lists the well that makes the most first.
- How Ops OS takes in the alarms that a field's control system raises (#347), in decision 20: each is a tag that is true while it stands, Sigint
  makes the alert and marks its knock-ons, and accepting a case acknowledges nothing at the source. The InfluxDB bridge writes true and
  false as 1 and 0; it skipped them. `same_as` is in `examples/kinds/sigint.yaml` and in the glossary. In the gas lift drill the trip comes from the
  control system, and three alarms that both systems raise ring once each.
- An [alarm philosophy](docs/ops-os/alarm-philosophy.md) (#64): what an alarm is, how it gets its priority, who decides, and what is good
  enough, with a target for each number that Conn shows under *How alarms are handled*. Every drill checks those numbers against what it did.
- Shelving an alarm and deferring a repair (#54, #68): Dispatch's kinds `work.alarm.shelved`, `work.alarm.returned`, `work.case.deferred`
  and `work.case.resumed` in `examples/kinds/work.yaml`, the words in the glossary, and who owns it on the architecture page. The lake
  house drill puts a dead sensor's repair off and shelves the UPS's alarm. Register that file at the hub again before updating Dispatch.
- The outage drill has a case that brings its own fix (#225): its step asks Helm to shut the water off, and waits. Dispatch crashes before the
  answer, and finds the one command again; a no sends someone out instead; a case that ends first takes its command back. The kit can stop
  a piece as a crash would and start it again. How a step asks Helm is on the architecture page.
- Version 3 of `sigint.alert.*`, whose classes are `alarm`, `notice` and `log`, and version 2 of `agents.lesson.added`, whose lesson has an
  `origin` (#402). Versions 1 and 2 stay. Register `examples/kinds/sigint.yaml` and `agents.yaml` at every Relay, the sites' too, before
  updating Sigint or Seer: until then the guard puts a copy of each alert in the dead letters. The glossary has the words as they are now.
- The home ontology says that a device's Home Assistant entities are parts of it (#382), so retiring the device in Lattice retires them too.
  An older Lattice refuses `part: [entity]` or ignores it: update Lattice (areed145/lattice#113) before you load this ontology.
- An OPC UA bridge (#346): Relay reads the tags of a field's control system as `scada.tag.changed`, with quality, unit and the device's own
  time, and never writes to one. After a dropped link or a restart it catches up from the server's history, and it picks up what a radio
  stored and sent late. It needs the `opcua` extra. Decision 19 says why OPC UA comes first. The gas lift drill reads a simulated control
  system of 126 tags through it, with a dead radio, late values and a dropped link. Register the kind in `examples/kinds/scada.yaml` first.
- How Conn reads a thing's readings from Sigint, and what watches each, on the architecture page (#387).
- The glossary has Lattice's words for edits by hand: edit, correction, set aside and part (#380).
- Helm's hold for work on equipment, and its kind `control.hold.overridden`, in the glossary and in `examples/kinds/control.yaml` (#373).
  Register that file at the hub again.
- *Story* in the glossary, and how Conn explains an alert with one on the architecture page (#370).
- One thing can have an operating mode of its own, such as a well in workover (#344): `modes.<site>.things` names the readings, by one line
  for every well if they are alike. The hub says `relay.<hub>.entity_mode.changed`, `GET /api/modes/things` lists them, and `relay modes`
  and the MCP tool `modes` show them with the sites'. The gas lift drill checks that a workover holds back that well's alarm and no other.
- The pad drill (#352): a well pad with its own Relay, Sigint and Dispatch loses its link in the middle of a fault, goes on alone, and
  the hub has every case once when the link is back. The Drills workflow runs every drill in `drill/`, so a new one needs no change there.
- How people chose to be reached follows them to a site that delivers its own pages (#354). `from_hub` on the site's notify bridge names
  the channels whose addresses mean the same at both. The site asks the hub, keeps the answer for when the link is down, and
  tries its own ways when what someone chose takes no page. The pad drill has someone choose a new phone just before the link drops.
- How a site works alone (#89): decision record 17, a how-to, *copy* in the glossary, and the kinds `work.copy.read` and
  `work.answer.pass`, which are asked over request and reply and never stored.
- The gas lift drill has two pumpers' routes (#343): each well's alarm rings whoever has its route in Lattice, a well added to a route is
  covered with no change in Dispatch, and with Lattice stopped the alarm still rings someone. *Area* is in the glossary, and
  decision 18 says why the place comes from Lattice and the role from Dispatch.
- The kinds `work.retrospective.asked`, `.written`, `.skipped` and `.rule_changed`, *retrospective*, *big case*, *retrospective rule* and
  *follow-up* in the glossary, and looking back on the architecture page (#59). Register the kinds at the hub before Dispatch sends them.
  The outage drill checks that the outage asks Adam what he learned, and that his lesson shows on the next case about the panel; the
  freezer drill, that a short cold spell asks for nothing.
- A terminal console in the browser can open with a person's own sign-in, and run as them until it runs out (#363). A piece passes
  `people` to `mount`; without it nothing changes.
- A terminal console in the browser can keep a line of text there, such as a screen's layout, and start with it the next time (#339).
- [At an oilfield](docs/ops-os/oilfield.md): which concepts hold at a field, which still assume a house, and what to build next (#357).
  The gaps page has the new ones as 23 to 28, and gap 11, Helm's safety line, is closed. Decision 2 says that a knock-on more
  urgent than its case rings, and how to keep an alarm apart (#340).
- The kind `work.decision.made`, *decision* and *undecided* in the glossary, and decisions on the architecture page (#52). Register the
  kind at the hub before Dispatch sends it. The freezer drill checks that a cold kitchen's case can't be closed without one, and the
  outage drill that Seer finds what was decided last time.
- The gaps pages, Relay's own roadmap and the Ops OS roadmap say what is closed and what is on at the houses after the lake's update of
  December 26 (#290).
- The Ops OS roadmap says that Seer runs at the lake house, without a model or its look into each case (#336, #31).
- The Ops OS roadmap says, for each piece, what is built, what is installed at the lake house and what is on (#324).
- The kind `agents.hypothesis.posted`, *investigation*, *evidence* and *hypothesis* in the glossary, and Seer's look into each case on the
  architecture page (#67). Register the kind at the hub before Seer sends it. The outage drill checks that Seer looks into both of its
  cases by itself, and that Conn shows it.
- Last values say when a value last `changed`, if its source says so (#320), so a reader can tell a lock that has just locked from one
  that was read again. State routes have a `changed` path, by default Home Assistant's `last_changed`.
- Asking for a command from Conn, on the architecture page (#33), and a person's own approval on the devices a Helm policy lists, in
  the glossary and the plan (areed145/helm#37).
- Helm's *confirmation* in the glossary and on the architecture page, and the kinds `control.command.confirmed` and
  `control.command.unconfirmed` (#56). Register them at the hub before Helm sends them.
- A person is told when a piece of Ops OS stops (#37). `pieces.watch` names what the hub's Relay looks at. For most it publishes
  `relay.<hub>.piece.stopped` and `.back`, which Dispatch's new trigger turns into a case. When Dispatch or NATS stops, Relay pages by
  itself, and a leaf can page when it no longer hears the hub (off until `leaf.env` sets `HEWIE_WATCHES_LAKE`). `GET /api/pieces`,
  `relay pieces` and the MCP tool `pieces` list the watches, and `PUT` and `DELETE` let a person change one, as Conn does.
  **Dispatch needs a build with this Relay client**: an older one refuses the new kinds. Decision record 15.
  The hub asks each piece at its port on the same host, or where `LAKE_SIGINT_URL` and the like in `hub.env` say (#308).
- Helm's *hold* in the glossary, on the architecture page and as the kinds `control.hold.placed` and `control.hold.lifted` (#69).
  Register them at the hub before Helm sends them.
- The path to running the home on the roadmap has Seer's investigations after control from Conn, with playbooks alongside control (#291).
- How a person finds and changes what a site came with that pages them (#288): the terms *site alarm*, *alarm change*, *standing
  rule* and *rule change* in the glossary, the link on the architecture page, and the kinds `work.rule.changed` and
  `work.rule.restored`. Register them at the hub before Dispatch sends them. The freezer drill turns a note and an alarm off
  in Conn and back.
- Pages can go straight to a browser, or to Conn on a phone's Home Screen: a `webpush` channel (#262). Each page is encrypted for
  one browser (RFC 8291). `GET /api/reach/<person>` gives each way a `name`, and that channel's `key` to subscribe with. The lake's config
  offers it once `WEBPUSH_KEY` is set. New extra `webpush`.
- The lake's files have an alarm for a power cut that the UPS can't see, because it is plugged into a battery power station: a speaker
  and a thermostat on wall power stop answering for 5 minutes while the router on the rack's batteries still does. It says "probably".
  Relay reads the three pings again each hour. The UPS's own alarm stays (#300). It first watched the Office router, which turned
  out to be on the batteries too (#328).
- `sim/lake` runs the lake's own files off the lake, with a stand-in Home Assistant and a clock that runs about 20 times faster, and
  takes one alarm through them: the front door left open, paged, accepted in Conn and shut (#63).
- `sim/lake/sim.py --day` lives through a day of faults, overlapping, repeating and ignored ones among them, and fails if an alarm
  didn't page and close, or if anything paged that shouldn't have (#63).
- `sim/lake/sim.py --day outages` takes Home Assistant, each piece, NATS, the historian and the whole server down while alarms go on (#63).
- A workflow runs both simulated days each Monday against every piece's `main` (#63).
- `sim/lake` works with Docker Compose before v5, which GitHub's runners have. There, Sigint and Dispatch couldn't reach NATS (#63).
- The home ontology has a second hierarchy, `network`: from the internet down to each device, VM and container, by cable, radio or host.
  Backups, the tailnet and cloud services are left out. Lattice's console draws it as a map (#259).
- The lake's deploy files can run an ntfy server beside Relay and offer it as a channel, so pages no longer need Home Assistant
  (#258). It is off, and not offered in Conn, until `hub.env` turns it on (#282). Nobody's pages move until they add it in Conn. The how-to has the lake's steps and what an iPhone needs: it must be able to
  reach the server when a page comes, or it shows only *New message*, without a sound.
- How Conn shows where things are with their last values, from Lattice and Relay, on the architecture page (areed145/conn#54).
- How a sentence becomes a draft change to a process, from Conn through Seer to Dispatch, on the architecture page
  (areed145/dispatch#66).
- How a sentence becomes a draft alarm, from Conn through Seer to Sigint, on the architecture page (#226).
- Operating modes (#48). `modes` in the hub's config names the reading that is each site's mode, such as a Home Assistant
  `input_select`. The hub publishes `relay.<hub>.mode.changed` when it changes, and `GET /api/modes`, `relay modes` and the MCP tool
  `modes` give it. *Operating mode* in the glossary, and why it is a reading in decision record 13.
- In the lake house drill the house goes from home to away: only the alarm for the mode it is in pages, one that still goes on when
  everyone leaves pages then, and one that went on while they were away is told though somebody is home before Sigint looks (#48).
- In the lake house drill a person makes an alarm on two things unless a third: each has its own hold time, it opens and closes one
  alert, and a silent thermometer opens nothing. *Condition* in the glossary, `conditions` in the kinds `sigint.alert.opened` and
  `.updated`, and what an alarm says when an input is silent in decision record 11 (#197).
- In the lake house drill a person adds a step to how alarms are worked: as a draft in Conn, then on. The case that was open keeps
  its steps and the next one follows the new ones. *Process change* in the glossary, the kinds `work.process.changed` and
  `work.process.restored`, and why Dispatch keeps it in decision record 11 (#224).
- In the lake house drill a person changes which phone rings in Conn, confirms a test page, and the next alarm rings only that phone (#223).
- People can say how they are reached themselves (#223). `PUT /api/reach/<person>` keeps their own ways beside the site's config,
  `POST /api/reach/<person>/test` sends them a test page one way, and `/arrived` is them saying it came. `GET /api/reach`, `relay reach`
  and the MCP tool `reachable` say who has no working way. Nobody can change another person's, and no agent can change any.
  `choose` on a channel says whether people may put themselves on it: yes, unless it is a `webhook`. Link `reach` in the
  `notify` bridge's `links` opens the test page in Conn.
- The conventions say how Sigint knows who is calling, and decision record 11 why an agent may only draft an alarm (#222).
- The drills run Sigint with an API key, as the lake does. Conn at the lake had none, which no drill noticed (#200).
- The lake house drill runs a new alarm on trial, where it goes off and nobody is told, before turning it on. *Draft* and *trial*
  in the glossary, and why Sigint keeps both in decision record 11 (#221).
- The lake house drill makes an alarm in Conn for the chest freezer, chooses who hears about it, sees it page them, and takes it
  away, with no file edited. The architecture page says which pieces Conn's alarm form asks (#200).
- Decision record 11: an alarm made on a screen is kept by Sigint and Dispatch beside the site's folder, and a change names
  the version it changes. The kinds `work.recipient.changed` and `work.recipient.removed`, and *single alarm* and *recipient
  rule* in the glossary (#199).
- `Relay.consume(apart=...)` handles messages with different names side by side, and tells the broker while one is still being worked on. The pager uses it, so a channel that hangs delays only its own pages (#36).
- Pages reach people without Home Assistant (#36). The `notify` bridge has `channels`: ntfy, Teams (an Adaptive Card through a
  Workflows webhook), email (with an Adaptive Card in Outlook for a registered sender), Home Assistant and a webhook.
  `people` gives each person one or more, and a way can be kept for when the others failed or nobody answered. `target`
  and `phones` work as before, except that a webhook `body` without `{tag}` no longer gets updates it would show as new pages. `GET /api/info` says what each channel can do and how it last went. The field drill
  pages by email while ntfy is down; the tower is on ntfy. How-to, decision record 10, and channel in the glossary.
- `0` in the terminal console goes to another piece's, in the same browser tab, and a phone's key bar has a button for it.
  `OPS_OS_LINKS` says where the pieces are, with one value for all of them. `switcher.py` and `links.py` are shared: `tools/sync_devkit.py`
  copies them to every piece with a served console (#193).

- Relay says a site is running out of room while it still has some: `/healthz` answers `"ok": false` with why, the console and
  `GET /api/sites` show it, and the hub stores `relay.<hub>.space.low`, then `.ok`, for itself and each leaf. `space` in the config says how much
  is too little. A consumer needs this version of `relay-bus` to read the two kinds (#235).
- `max_bytes` takes a size such as `3GB`, `topology.dead_letters` limits the dead-letter streams, and `GET /api/streams` has each stream's `max_bytes` (#235).

- `reread_every` on the `homeassistant` bridge publishes the `reread` states again at that pace, so a door that nobody uses can be told from one whose sensor has died. At the lake it is 1 hour, and a door or the UPS that has been unavailable for a day is a quiet page (`silent_after: 1d`). Install this before that limit. The lake house drill checks it (#216).
- An alarm can start steps of its own (#53, areed145/dispatch#72): the freezer drill's cold kitchen does, and the drill checks that Conn
  shows them all on its case and says which alarm starts them.
- `tools/onboard.py` tells Dispatch and Helm the site's namespace, which is its project (#452), so its rules hear only alarms and commands about
  sites in the same one: [decision 22](docs/explanation/decisions/0022-a-project-is-a-namespace.md). Update Dispatch and Helm first: older ones refuse it.
- The Ops OS architecture page and the docs menu link to the [product page](https://areed145.github.io/ops-os/) (#603).
- The synthetic oilfield is a shale gas field (#626): wells that flow by themselves or on plunger or gas lift, with a decline, gathering and trunk lines, separators, dehydrators, flares and a sales
  meter. A well says its `gas` and `water` in place of `flow`, the production `OIL` is `GAS`, and a trip holds back every well behind its station. One new upset: a dehydrator's burner goes out.
  Its simulator has to begin anew: [Bring in a newer version](docs/how-to/run-the-simulators.md#bring-in-a-newer-version).
- `register/details.csv`: what is known of a thing and doesn't change by the minute, such as a pipe's wall, as attributes in Lattice (#626).
- An offshore field is on the roadmap (#632), with three new gaps: what a failure reaches depends on what is open (#629), starting a facility again as one
  approved sequence (#630), and places on several levels (#631).
- `sim/kit/anew.py` begins a synthetic site anew and keeps what it was, its readings and its simulator's state, under a name that brings it back (#675).
- Both synthetic fields draw their register with `sim/kit/plot.py` (#680).
- The synthetic offshore field has alarms, processes, a made-up crew of eight and seven upsets, each with its answer key, and `sim.yml` lives through all of them each
  week (#681). The score also knows who took over a late step and did it at once.

### Changed

- The dev container, the drills and the tests that start NATS run 2.14.11, as a site does (#697). `NATS` in `tools/release.py` names it, and `sync_devkit.py` writes it to the other places.
- The made-up sites bring no map backgrounds to the hub's Conn any more (#832). The hub's own list says what lies under the map, for every project at once with
  `projects: ["*"]`, so the map has the same ones after a switch.
- `GET /api/state` at a busy hub takes a fifth of the time (#782): Relay asks NATS for 64 values together, and with `project=` only for those at that
  project's sites.
- A message is taken only from the site it names (#690): one whose envelope names another site than its subject, or that was copied from another site's stream, is set aside with
  the dead letters. It was only logged before. An answer to a request goes only to an inbox.
  The hub copies each site on subjects of its own, `$JS.S.<site>`. Nothing is copied again. A hub updates Relay before it runs `deploy/sims/add.py` again, since the simulators' link
  now has only those. The tests run on NATS 2.14.11.
- The simulators' keys: each of the hub's pieces gets a file with the ones that its own settings name (`deploy/sims/lake/<piece>.env`), and the callers there say
  which sites they are for. Sigint takes a key of its own for a site's setup, and `lake/lattice.yaml` has clients for Lattice. An existing hub runs
  `keys.py --split` once Helm, Dispatch, Conn and Sigint are up to date: see *Run the simulators beside the homes* (#679).
- The architecture page links Dossier's docs, now that its repository is public (#588).
- The synthetic airport is on farmland near Oyster Lake Park, across the bay from Palacios, Texas, and the oilfield on ranch land west of Port O'Connor (#627). Send both sites' folders
  again, and start the airport's Relay and simulator again together: the radar's place is in both. The shapefiles are now in EPSG 2278, and a larger field grows around Powderhorn Lake.
- What checks a person's sign-in is one file, `tools/devkit/shared/id_token.py`, that `tools/sync_devkit.py` copies into each piece people sign
  in to (#416). It had been written four times. The conventions page and decision 6 say so.
- In the gas lift, tower and shift change drills the page to whoever approves a command names the equipment (areed145/dispatch#120), "well.shut_in
  on mesa/MW-04", where it had a Lattice id. Dispatch asks Lattice in all three now.
- A webhook takes ready-made envelopes only of the kinds its config names in `cloudevents` (#413). Before, whoever had its token could publish
  any kind as any service. If a system sends you Relay CloudEvents through a webhook, name their kinds before you update.
- Relay doesn't start when a webhook's token variable isn't set (#413). Such a webhook was open to anyone.
- The review check on a pull request repeats how the review ended, so that one which quits says why (#419).
- The review check on a pull request warns when the review only skimmed the change (#405).
- The glossary says what kinds of things there are at any site (#375): four entity classes (place, equipment, reading and group), what
  a relation means between them, the words people read where code has another, such as *notice* and *no news*, and the order of a place's
  status. *Reading* is now what is measured, and its *value* what it says. The home ontology's areas are labeled *Room*, and every
  drill's readings *Reading*; no kind is renamed.
- The conventions say that a variable is the whole value of a secret in a config file, and that `nats.password` and `nats.token` follow
  the same rule as `http.token` (#231).
- `subscribe` on `>`, and so `GET /api/tail` and `relay tail`, no longer show requests and their answers, which are between two services
  (#354). `rpc.>` still shows the requests.
- The terminal console's Home starts with what needs a look, without the banner, and a click or tap on a line opens its tab. The status
  line says how many there are, where it said "up to date" whatever was wrong. The footer leaves out the tabs' numbers, `[` and `]` go to the
  tab before and after, and a column with nothing in it isn't shown. The conventions ask this of every console (#315).
- The terminal console has 5 tabs instead of 9: Home, Messages, Last values, Delivery and Kinds (#310). Delivery has the streams,
  consumers and dead letters in one list, what fails first. Kinds says how many messages of each came, from whom, and how many were
  rejected. Home lists the sites and sources. `--tab` and addresses with the old names open the tab that has their rows now.
- At the lake, a page's links open Conn at `https://conn.kk6gpv.net`, which works away from home (#263), and `OPS_OS_LINKS` has full
  addresses in place of bare ports, which lead nowhere from there. Change it in `hub.env` to match, and in Conn's `lake.env`.
- The houses' bridges read lights, switches and outlets again on each connection and every hour, as they do doors, so one that nobody has
  used yet has a value: Conn's alarm form knows it is on or off, and an alarm on a lamp that was already on works (#274).
- The home milestone's test is a simulated day and then three real days at the lake, in place of 30 days at both houses (#66).
- After a page, its "cleared" note and withdrawal follow it to every phone it rang, even when its person has changed how they
  are reached since (#223).
- Relay connects to Postgres again after it restarts, where every read and write failed until Relay did (#223).
- At the lake, readings, the site buffer and dead letters have a size limit and drop their oldest messages at it, so a full store no longer refuses alerts. NATS's `max_file_store` there is 10 GB, down from 20 GB (#235).
- The houses' deploy files keep `sigint`, `work`, `control` and `agents` messages for five years, up from 90 days (365 for `control`), so an alert, its case and its commands can be compared across seasons. The topology page says how long everything is kept, and decision record 12 why (#212).
- The plan, the components page and the roadmap's path to running the home include alarm rules over several things, trying an alarm on past data, changing one alarm at a time, and an alarm designer in Conn (#200).
- The consoles page says that all seven pieces ship a terminal console, and that Helm's only shows things (#194).
- The glossary, the architecture page and the copy of Sigint's kinds have a limit alert's *reading*, and the lake house drill checks that the kitchen's page says its temperature (#208).
- The architecture page, the glossary and the onboarding how-to say that Helm reads a target's Home Assistant entity from Lattice, and what a command *acts on* (areed145/helm#23).
- The drills start Dispatch, Helm and Sigint with no site in their config and onboard it with `tools/onboard.py`, twice, and the second run must change nothing. Sigint now runs as a service there. What a site adds is in `site.yaml` and `setup/`; the generic register loader moved to `tools/register.py` (#115).
- The shift-change drill hands kim's case, step and waiting shut-in to lee in Conn as one offer with a note, and checks that it stays kim's until lee accepts and that neither can approve the command; the tower drill relieves ana the same way. Decision record 7, and handover, offer and owner in the glossary (#50, #51).
- Relay's copies of Dispatch's and Helm's kinds have `work.handover.*` and `control.command.reassigned` (#50).
- How a piece knows who is asking: the Security conventions and decision record 6 (#35).
- The tower drill checks that Helm refuses an agent's approval where any second person may approve, instead of noting that it went through (#111).
- The lake house's first alarm is the kitchen below 60 °F for 15 minutes, in place of a warm freezer, which the house has no sensor for: `drill/freezer`'s assets, alarm record, sample registry and drill, and Release 1's done-when (#145).
- The lake house drill finds the kitchen's sensor by its area in Lattice, and swaps it; the Home Assistant loader says which sensor `measures` an area when Home Assistant names one (#101).
- `/` is now the terminal console; the web page moved to `/web` (#158).
- The conventions and decision record 5: a terminal console opened without a sign-in only shows things unless told to act. Dispatch and Conn have consoles now, and Lattice and Sigint serve theirs (#174).

### Fixed

- The terminal console ends quietly when it is closed while it reads (#732, #790). It could end with an error.
- The trial of signing in with passkeys takes no port 443 of the machine, which something else may have (#881).
- A backup of a project whose Compose file takes a path from the shell that starts it was refused without saying why (#879). It now names the variable, and that it goes in
  front of the command.
- A backup saved every old version of an image that a Compose file names without a tag (#885). It saves the one that ran.
- A backup made with `--all-images` can be put back without internet (#876): an image that a registry has gets a name of its own beside the backup. Before, the rebuild asked the
  registry for it and stopped halfway. A backup that was made before has to be made again for that.
- A made-up site no longer offers to start what is already running: it says so (#869).
- The homes' `network` in Lattice says `contains: false` (#854), so what is connected to a switch no longer counts as a part of it. The scheduled loads don't send
  the ontology: run `entity-service` once by hand.
- A made-up camera still has its pictures of the last two days after its simulator restarts (#847), and has those of the minutes that it was off for. An open case said that it had
  no picture from then.
- A piece that starts while a new hub's Relay is making its streams hears every site (#815). It could find only the hub's own stream, and never open a case for another site.
- A card can say that its piece is still reading (#852): `again` is the seconds after which to ask once more, in the reference for cards about a thing.
- The synthetic sites say which kind is a reading (#850), so a thing's page lists its readings by name at its foot and not twice near the top.
- A made-up camera has a picture as soon as its simulator is up (#819). After a start it had none until the next minute.
- A site's own Dispatch can answer the hub over a link with a key of its own (#797). NATS at the site refused the answers, so the hub showed none of its cases. Only the site's NATS file
  changes, such as `leaf.twolinks.conf`.
- A release can be published (#792, #803). GitHub makes the package on the first push of a new image and refuses that push, so each is tried once more. The images are named
  `ops-os-<piece>`, and *Make a release* now says that GitHub makes them public for good.
- A site whose machine was replaced is heard by the hub from its first message (#765). Its stream started again at message 1, and the hub skipped what it said until it passed the
  number the old machine had got to, without a word. New site streams now start at the time in milliseconds. Streams that exist stay as they are.
- `sim/kit/anew.py --back` over a month that was only half written brings back the readings at midnight too (#711). It lost them and said that all were back. It
  now compares every day again once all are in.
- A synthetic site's first month, and `sim/kit/anew.py`, no longer run a small historian out of memory (#699). InfluxDB keeps what is written to each day in memory
  for ten minutes, so a month at once was all in memory at once. The month now goes in newest day first, no faster than there is room for, and a site is
  kept, taken away and brought back in small pieces that can be run again. `--back` also clears what a half-written month left. The simulators' historian writes
  to its disk after a minute, and may take 1.5 GB.
- The synthetic airport's Relay starts on the simulators' machine again (#622): its streams set aside more than `deploy/sims/nats-leaf.conf` allowed, which is now 10 GB. Its dead letters have a limit
  of their own, and both sites' Relays know what NATS has. Put the new `nats-leaf.conf` in place and restart the site's NATS before its Relay.
- At the synthetic sites, a step that stays late rings the last person in line again, twice, an hour apart (#576). They were rung once, so when the oilfield's
  foreman misjudged a gas leak, the compressors stayed down and nobody heard.
- "Who publishes most" on Home lists only the chosen project's sources (#573). `GET /api/traffic` takes `project=`.
- At the synthetic sites, the page to approve a command no longer rings whoever asked for it (#561). Their approval rules leave that person out
  (`not_to`), and somebody who has the role is asked, on shift or off. A power dip at the toy site had left its pumps off for good. The sites
  need Dispatch with its #146 and Helm with its #99.
- The weekly exercise no longer raises an alarm about planned work that ended days ago (#548). The test setup's historian shows the days
  between two upsets all at once, when the last of them is in, so Sigint can't read them half written.
- The weekly exercise no longer fails because a made-up person got a case wrong on purpose (#545). The first step and the commands that
  follow from such a slip are marked `!` in the score. What the slip doesn't explain still fails it.
- The home's alarm texts no longer write out a limit that is set elsewhere (#569): "The kitchen is too cold", not "below 60 °F". The page gives the reading
  and the limit as it is set.
- The simulators no longer stop when a made-up person takes a case for something it can't be (#544), such as a tank for a jammed belt. A
  simulator that runs for good stopped again after every restart, until it was updated.
- A late knock-on in the synthetic oilfield no longer opens a second case for a failure that is over (#542): its trigger has Dispatch's
  `settle: 30m`, so a well that goes low after its unit runs again gets a case only if it stays low. Update Dispatch before you send it
  the field's setup, since an older one refuses the setting.
- A synthetic site's score no longer calls it the wrong person when whoever had the role was paged first, was late, and the one Dispatch paged next
  answered (#540). A case that goes to the wrong person first still fails.
- The lake's simulated day no longer stops when Dispatch takes a page off the phone (#539), and fails when that happens to a page nobody answered.
- The hub hears a site whose link may speak only for itself (#500). It asks for each site's heartbeats by name, so a site that links in as a
  NATS user of its own is online or quiet like any other, where before it stayed unknown.
- The simulator no longer stops when someone takes over a case whose next step is due at that moment (#483).
- One week of a synthetic site, run again alone, has the crew's delays and slips from its whole month (#473). They came from a count that began at
  the month's start, and come from the upset's own seed now.
- The automatic review of a pull request waits for the agents it starts (#427). It could start them in the background, end before they
  answered, and leave a red check with nothing reviewed. Run `tools/sync_devkit.py` in each repo.
- The outage drill finds the case for a house gone quiet by Relay's own word, not by any open case that names the house (#453): once
  Sigint says which site an alert is about, the power's case names it too.
- The shift-change drill lets the night shift's old page be taken off their phones (#445). It took that for a page.
- The glossary's *priority* says whose it is: an alarm record's for its alarm, Dispatch's for a case and its steps (areed145/sigint#151).
- The gas lift drill's step to respond is due when its alarm says, 15 minutes for the trip, and not after a fixed hour (#417).
- `work.case.opened` in `examples/kinds/work.yaml` has `impact_truncated`: whether a case affects more things than the 500 that Lattice lists (#349).
  The hub takes the event without it too, so register the file whenever it suits.
- The way to make a hub's passwords gives ones that NATS always takes (#251). A bare `openssl rand -hex 24` could start with a digit,
  which NATS can take for a number, and then it didn't start.
- A case's chain is given whole or not at all (#400). `GET /api/messages?correlation=` could leave out the newest steps just after NATS
  started, or give what it had when NATS was slow, and say nothing. It now waits for them as a plain read does, or answers `503`. So does any
  read of messages when NATS answers with an error, where it was a `500`.
- The newest messages of a rare subject are found however many others came after them (#401). `replay(last=True)`, `GET /api/messages` and
  the console looked a fixed way back from the end of the stream, and answered with nothing when they were older than that.
- The glossary says that anybody's decision takes a case off the undecided ones, not only that of the person it names (#404).
- Relay doesn't start when the variable of `nats.password` or `nats.token` isn't set, as the conventions say (#418). It tried to sign in to
  the broker with the text `${NAME}`.
- Relay doesn't start when the config file it was given isn't there (areed145/relay#422). It ran on its defaults, without the token the
  file asks for. The image names `/etc/relay/relay.yaml`: to run it without a file, set `RELAY_CONFIG` to nothing.
- What someone chose at a site before its `from_hub` was turned on counts until the hub says otherwise, also on a channel that `from_hub`
  doesn't name (#410). They were paged the way the site's config says instead.
- The Claude review check no longer passes when nothing was reviewed (#371). It fails then, and warns when what was pushed after the last
  review wasn't. It is in the kit, for the other pieces to take over.
- `Relay.replay` and `GET /api/messages` no longer leave out this site's newest messages just after a stream or its server has started
  (#295). They wait for the domain's stream to have what the site's own stream has, and say so (a 503) when that, or the reading,
  takes over 5 seconds, where a slow server gave a part of it before.
- A read of the last values (`Relay.state`, `GET /api/state`, modes and liveness) no longer misses a value that is being replaced at that
  moment (#384), and one that is given up leaves no subscription behind (#305).
- Relay no longer loses a question to Lattice, or to a piece it watches, now and then (#389). It lets an idle connection go before the
  other piece does, so a request can't go out just as that one hangs up. The conventions say so for every piece.
- Closing the terminal console just as it draws or reads a tab again no longer ends with an error (#326).
- A request from another site no longer logs a warning that its envelope claims the wrong site (#352).
- The simulated day no longer fails a right overdue page when the first page came a moment late: it times it from when the case opened, as
  Dispatch does (#334).
- The simulated days have a person who does an alarm's steps in time, since the lake's alarms now have steps with a time limit. Once,
  they accept and do nothing more, and the phone must ring once that the step is overdue (#331).
- The outage drill waits for Adam's page about his next step before it cuts the link. That page can be some seconds late when the alarm was
  slow to cross the link, and the drill took it for news from the silent house (#317).
- The console shows whole names in its lists. Streams and Publishers could be cut to the width of their headings (#296).
- The gas-lift drill counts only the trip's pages as the trip's. Dispatch is about to page jo when jo's own step on GL-07 opens, and
  that page can arrive during the trip (areed145/dispatch#76).
- The simulated day looks in Dispatch when Conn gave up waiting for an answer, and tries again if it wasn't taken. At 40 times speed Conn
  waits 75 ms, so a slow moment failed the run (#303).
- The simulated day of outages stops NATS for 20 minutes and expects Relay's page about it. At 10 minutes the page came only sometimes,
  and failed the run (#312).
- A door that opens just as a house's NATS goes down is known once NATS is back, not up to an hour later: the Home Assistant bridge
  reads the states again after a message it couldn't publish (#277).
- A temperature that changed while Relay or Home Assistant was down is known as soon as they connect again: `reread_connect` on the
  Home Assistant bridge, on in the lake's and the other house's files (#276).
- At the lake, a thermometer that settles past its limit alarms after its delay. It waited for the next reading, and Home Assistant
  sends none while the value repeats: a fridge in the simulated day rang 41 minutes after it warmed (#272). A fridge or outside sensor
  that stops reporting for 6 hours is now a quiet page, as the kitchen's and bedroom's are.
- `examples/kinds/work.yaml` has Dispatch's `work.process.changed` and `work.process.restored`, so a hub that loads its kinds from the
  repo takes them. The conventions check now says when a copy of another piece's kinds falls behind (#256).
- The other house's leaf puts Lattice ids on its messages and reads its doors, locks and leak sensors again, as the lake does, and
  `docker-compose.leaf.yml` can load its Home Assistant registry into Lattice. When Lattice doesn't answer, a bridge waits for it once
  every 30 seconds (`entities.retry`) and not for every message, so a lost link no longer holds up the house's messages (#250).
- A dry run of the Home Assistant and entity service loaders no longer replaces the ontology of a namespace that is there (#250).
- `GET /api/messages?correlation=` finds a chain however old it is ([within limits](https://areed145.github.io/relay/explanation/topology/#retention)), and so do Conn's case page and `c` in the console. It searched only each domain's newest 1000 messages, so an older case showed no alert, command or answer (#212).
- Every drill checks that each task that has ended has one event saying so, and Relay's copy of Dispatch's kinds and the
  glossary have `work.task.cancelled`, for a step whose case ended first (#211).
- An empty `RELAY_TOKEN`, such as a blank line in an env file, no longer turns off the `http.token` in the config file and leaves the API open (areed145/relay#220). With no token in the file, Relay runs open as before. Relay won't start when `http.token` is a `${VAR}` that is unset or empty, where the text itself was the token or there was none.
- With the homelab entity service's export loaded, Home Assistant's own names, makers, models and house are no longer
  listed as conflicts with it in Lattice's `home` namespace (#214).
- The pager sent Home Assistant's token (`HA_TOKEN`) to a `webhook` target that named no `token_env`. It goes to Home
  Assistant only now (#36).

- A NATS credentials file (`nats.creds`, `RELAY_NATS_CREDS`) works on a stock install. Every command that connects
  stopped with `No module named 'nkeys'`, which nats-py needs to read one and Relay didn't ask for (#184).
- A config that doesn't load says which setting is wrong, or which line isn't valid YAML, in one line. It printed a
  traceback with the value that was there, which may be a password. A NATS address that can't be used,
  as with a bare `/` or `#` in its password, says how to write it, and no longer shows part of it. An empty section,
  such as `nats:`, still takes its settings from the environment (#188).
- A user, password or token that is part of a NATS address (`nats://relay:secret@hub:4222`) is no longer shown: not in
  "cannot reach NATS", not by `relay check`, and not in `GET /api/info`, where anyone who may read could see it (#185).
- `Relay.subscribe` on `>`, and so `GET /api/tail`, `relay sub` and the Live tab, no longer repeats messages. It also heard the broker's own deliveries to every durable consumer and to whoever was replaying, so a message showed several times and a replay's old ones showed as live (#162).
- `relay replay`, `pub`, `sub`, `state`, `sources`, `sites` and `demo` sign in to NATS with the config's credentials, as `check` and `streams` do. They left them out, so a broker that asks for a sign-in, as both houses' do, refused them with `Authorization Violation` (#147).
- A route whose `match` changes is read after a restart: the pager's, the historian's and `state.routes`. Their durable consumers kept the old pattern, so a changed page route paged nobody. A page missed during the restart still arrives if a route still wants it, and old ones on newly covered subjects don't, whether routes are changed, split, merged or put in another order. The first start with this version takes over the consumers the routes have now, so upgrade first and change routes after. `Relay.consume` does this for every piece, so Dispatch's triggers get it too (#178, areed145/dispatch#22).
- The outage drill reads Conn's whole overview, and checks that every panel draws and every piece is well; the drills read single panels before, so none noticed when the overview was a 500 (areed145/conn#13).
- The terminal console: two quick keys on its help no longer close it, a tap on a tab moves the keys to that tab's table, its footer shows those keys in a browser from the start, and control characters in a message no longer reach the terminal (#171).
- The outage drill asserts what a cut-off house now sets off: a case and a page within one missed heartbeat, `no news since` on its open cases in Conn, a command refused by Helm's `site_reachable`, and all of it cleared when the link returns (#110, #102).
- The tower and shift-change drills take each case's respond step time limit from its alarm's time to respond (Dispatch's `sla_from`, #112), and assert it: 2 min for the glide slope, 15 min for the edge lights, and MW-04's 4 h scaled to 90 s.
- The multi-repo workspace: VS Code reported an invalid Python interpreter because the kit's `python.defaultInterpreterPath` used `${workspaceFolder}`, which the Python extension doesn't resolve in a multi-root workspace; the kit sets none now, so each folder uses its own `.venv`. And Dev Containers offered to reopen the workspace in a container that couldn't hold the other six; `ops-os.code-workspace` is now written beside the seven (`tools/ops-os.sh workspace`, `sync_devkit.py --workspace`) instead of kept in Relay's repo (#133).
- The outage and gas lift drills assert what Dispatch now does (#120): every case closes on its own after hewie's link returns (#108), and the trip's case stays open until the last of its merged alerts clears (#99). Relay's copy of Dispatch's kinds has `alerts` on `work.case.closed` and `case.message`.
- The shift-change drill failed when run in the afternoon: it named plant times by the clock of the history shifted to end now, so after about 12:00 its 03:00 to 04:30 window missed MW-04's alarm. It now names them by the recorded clock (#117). A drill takes `--clock HH:MM` to run as if at that time of day.
- The test stand's clock runs slower on a slow machine, and starts an hour earlier before each upset, so that the pieces have read the days between two upsets before the second (#692). `--rate` fixes it.

### Added

- The lake house alarms on a door left open for 10 minutes, and on the UPS running on battery, and sends a quiet page when a door opens or closes, on a night below 40 °F and when a room sensor that no alarm reads goes silent. The lake drill checks them. Needs Sigint's `holds` (areed145/sigint#65) and Dispatch's `quiet` (areed145/dispatch#47) (#202).
- `values` on an `influxdb` route writes words as numbers, such as `"on": 1`, so on/off states reach the historian, and `words` does it for one word among others, such as a UPS's `OB` (#202).
- `reread` on the `homeassistant` bridge: the components or entities to read again on each connection, so a door that closed while the connection was down doesn't look open (#202).
- `tools/onboard.py` onboards a site from one folder: kinds, entities, processes, policies, assets, alarm records and lessons, each to the piece that owns it over its own API. It checks with every piece first, and can be run again. A how-to, decision record 8, *setup* in the glossary, and `ops-os.sh onboard` (#115).
- Relay's copies of Dispatch's and Helm's kinds have `work.setup.*` and `control.setup.*` (#115).
- The shift-change drill's wells have a `forecast` as well as a limit: the drill asserts that MW-04's alarm opens within an hour of a plain decline and before midnight, and that the limit crossed hours later joins its case and pages nobody (#114).
- The gas lift drill reads its 28 assets from Lattice as three `select`s, one for the wells and one each for the compressors and the header, with each tag's role from its Lattice attribute (#101).
- The lake drill cools the kitchen again within an hour of it warming up, and checks that a second case opens and pages (#159).
- The lake house's kitchen alarm pages when its sensor has sent nothing for six hours (`silent_after`, and a `sensor-silent` alarm record), and the lake drill checks it (#154).
- `entity-service` in the hub's compose file loads the homelab entity service's export into Lattice: both houses' things, matched across Home Assistant and Proxmox, and what each connects to. It joins what `ha-registry` loads, in either order. In the `home` ontology, `mac` and `zigbee` are no longer `unique`, since one thing can have several (#155).
- Pages go to people, not phones (#121, #100). A `page: true` route on the `notify` bridge delivers Dispatch's
  `work.<site>.page.*`: to each person's own phones (`target.phones`), quietly for an update or a "cleared" note, with a link by
  what the page is about. One delivered late is dropped when a later one replaced it. The new `webhook` target pages
  through any HTTP API, for a site without Home Assistant. The hub config uses it, so Dispatch needs its `paging`
  section first. Decision 4 says why Dispatch decides.
- The drills assert it: the outage's quiet-house page becomes a note, the field's trip rings once and then counts its
  knock-ons, the tower's expired command and overdue lights reach whoever can act (#113), and the shift change pages
  only who is on shift (#49).
- `ha-registry` in the hub's compose file loads the lake's Home Assistant registry into Lattice, at the address in `hub.env`, so the
  Lattice lookup can be switched on. The home deployment page has the steps (#151).
- A bridge's `entities` lookup takes `enabled`, and the hub config switches the InfluxDB historian and the Lattice lookup with `LAKE_HISTORIAN` and `LAKE_LATTICE`, so a house without those services can turn them off in `hub.env` instead of filling the log with retries. `LAKE_HA_RETENTION` and `LAKE_SITE_BUFFER` set how long the hub keeps Home Assistant events and its site buffer (default 30d and 14d); `relay streams --apply` puts a change into effect.
- Config strings can read the environment as `${VAR}` or `${VAR:-default}`. The hub and leaf configs take each house's Home Assistant address from `LAKE_HA_HOST` and `HEWIE_HA_HOST` (in `hub.env`, `leaf.env`), falling back to `homeassistant.local`, which the lake's Relay container can't resolve. The port is `LAKE_HA_PORT` / `HEWIE_HA_PORT`, default 8123, for a Home Assistant that answers on another port (the lake's is on 80).
- Site liveness (#110): every node publishes `relay.<site>.site.heartbeat`, and the hub publishes `relay.<hub>.site.quiet`
  when a site misses its heartbeats and `relay.<hub>.site.back` when it returns, both stored in the new `RELAY_RELAY`
  stream. `liveness` sets the interval and grace, per site too. Read with `relay sites`, `GET /api/sites`,
  `Relay.sites()` and the `sites` MCP tool. Values from a quiet site turn `uncertain`.
- `topology.from_hub`: a leaf keeps chosen messages from the hub, so a Sigint at a house hears how its alarms were
  triaged, also after a dead link (#109).
- A Liveness tab in the console: sites and sources (#44).
- The gas lift and outage drills assert that one failure is one case (#119): the ontologies mark which way a failure
  travels, the trip's 24 knock-on alarms and the outage's three name their root, join its case and page nobody, GL-07's
  own fault stays its own, and Seer cites the lesson about trips only for the trip. Relay's copies of Sigint's and
  Dispatch's kinds have the new fields, and *One failure is one case* is a decision record.
- `tools/ops-os.sh` and more tasks in `ops-os.code-workspace`, for working on the seven repos side by side: clone and pull them, create each venv (on its own when the workspace opens), run lint, types, tests, docs or any Make target in all seven, run one drill or all five, and sync the dev kit. The workspace's tasks no longer call `python`, which macOS lacks. See [Work on all seven repos](docs/how-to/workspace.md) (#130).
- The shared developer kit's work tracking: bug and gap issue forms, a pull request template that links its issue, a Triage workflow that keeps the `needs triage` label honest, a Drills workflow that runs the five drills in `relay/drill/` against each change, and a shorter "Working here" section in `CLAUDE.md`.
- `tools/backlog.py`: the Ops OS label set and phases, the generated part of the roadmap, and lists of untriaged issues and pull requests waiting for review. The docs build regenerates the roadmap from the issues.
- *Work tracking* in the conventions: issues as the only record, labels, triage, epics, one issue per pull request, failing checks first for bugs, and the drills as regression tests.
- Three more drills, each testing something a house and a field didn't, in `drill/`: an airport tower (positions, a
  relief mid-fault, one-minute time limits, approvals only), a power outage at the other house (several faults from
  one cause, and the house's leaf link cut while it happens), and an operations center's shift change (a well loading
  up for hours, a case across the handover). `drill/README.md` compares their findings with the gas lift drill's and
  says which fixes generalize; the new findings are #108 to #115.
- The drill kit (`drill/kit/`): each drill starts its own stack from an empty state on its own ports, onboards it
  (every piece's kinds to Relay, the ontology and register to Lattice, lessons to Seer, assets and alarm records to
  Sigint), replays its recorded history and stops; a generic register loader for sites without their own (#105).
- Copies of Helm's `control.*` and Seer's `agents.*` kinds in `examples/kinds`, so Relay carries every piece's kinds.
- The gas lift drill (`drill/gas-lift/`): a gas lift field's asset register loaded into Lattice, its alarms and
  limits, all seven pieces on the home ports + 100, and a drill that replays a recorded day at the field, a compressor trip that
  cascades to 24 wells, through Sigint, Dispatch, the pager, Conn, Seer and Helm.
- Console mockups: Textual mock consoles for all seven pieces, telling one gas lift compressor starvation story, in
  `tools/console_mockups/`, with screenshots on the new [Consoles](docs/ops-os/consoles.md) page. Reference only.
- Last values: `RELAY_STATE` (NATS KV) keeps each entity's live state as components, each with its source, the
  source's time, a quality and an expiry, fed from `state.routes`. Read with `relay state`, `GET /api/state`,
  `Relay.state()` and the `get_state` MCP tool (#45, #87).
- Liveness: bridges report their source online and offline, with a heartbeat, in `RELAY_SOURCES`, and say so live on
  `relay.<site>.source.online` and `.offline`. Read with `relay sources`, `GET /api/sources` and the `sources` MCP
  tool (#44).
- Quality: Home Assistant states carry `component` and `quality`; values turn `uncertain` when older than their
  expected interval or when their source is offline (#44).
- Kind schemas: `GET /api/kinds/<kind>/schema` and the `get_schema` MCP tool serve a plain JSON Schema with `$id`;
  `relay kinds --load PATH --push URL` and `relay.registry.push_kinds()` let each producer register its own kinds (#11).
- The `influxdb` bridge writes readings to the home historian (#38).
- The `notify` bridge pages phones through Home Assistant's phone app, with a link into Conn (#62).
- The Lattice resolver takes `ref: "lake/{ref}"` for namespaces that qualify names by house.
- Causation: the envelope's `causation` names the message that directly caused this one (`Relay-Causation` header,
  `relaycausation` in CloudEvents), set by `reply()` and accepted by the client, `POST /api/publish`, MCP and
  `relay pub`. The envelope page states the rule and what each piece sets.
- `GET /api/messages?correlation=` returns one chain: an alert, its case, its page and its commands (#12).
- The home stack, now the freezer drill in `drill/freezer/`: Lattice's home ontology, the Home Assistant registry loader (#46), Sigint's alarm
  records and assets, a compose file for the NUC, and `drill.py`, the end-to-end warm-freezer test (#13, #15).
- Copies of Sigint's v2 alert kinds, Lattice's kinds and `work.case.triaged` in `examples/kinds`, for the hub's strict
  registry.
- A terminal console: `relay` with no command, and in the browser at `/` with textual-serve, on a computer or a phone. Home says what needs a look; Messages follow live traffic; Last values are new. `http.console`, `http.console_sign_in` (`RELAY_CONSOLE_SIGN_IN`) and `http.consoles` set how it is served. The lake hub asks for no sign-in (#158).

### Changed

- Shared sign-in names Pocket ID (OpenID Connect, passkeys) as the home identity provider in place of Authentik or Keycloak, in the conventions, the Ops OS page and the security how-to (#35). People sign in on the web and through the device flow in terminal consoles; services keep their own tokens.

- `stack/` is now `drill/`, one self-contained folder per scenario: `drill/freezer` (was `stack/`) and
  `drill/gas-lift` (was `stack/field/`, now with its own copy of the history it replays). The `run-local.sh`
  runners are gone: each drill starts and stops its own stack.
- The envelope page states the correlation rule, and which pieces follow it (#12).
- Conventions: a piece a person reaches from a phone may serve a phone page at `/m/`.
- The home deploy configs carry the `control` and `agents` domains, last values, the historian and the pager.

### Fixed

- The notify bridge's example route for Helm approvals matches `state: pending`, the field Helm sends.
