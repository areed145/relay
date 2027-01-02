# The gas lift drill: a compressor cascade at a field

The work-site twin of the freezer drill (`drill/freezer/`): Ops OS at a gas lift field, and the drill that runs a compressor
trip through every piece. It is the home loop with a field's assets, a field's alarms, a second person to approve
commands, Helm and Seer in the loop, and a fault that cascades.

```
asset register ─▶ Lattice ── assets, lift_gas_from ──▶ Sigint ─▶ Relay ─▶ Dispatch ─▶ pager ─▶ operator's phone
                                                         ▲          │         │                     │
                                      labels (true, consequential)  │         └─ brief ◀── Seer     Conn
                                                                     └──── Helm ◀── restart, approved by the control room
```

The scenario is a recorded day at a gas lift field (`data/historian.csv.gz`, taken from Sigint's `gas_lift_field`
demo and kept here so the drill needs nothing from Sigint's repo but Sigint itself): 24 wells polled every ~15
minutes and a three-unit compression station. Unit B trips for four hours; the injection header falls about 80 psi
and every well on it loses casing pressure. Well GL-07 already has a fault of its own (an unloading valve stuck
open), so one well alarm is real and must stay its own case.

The field's control system raises alarms of its own, and the trip is one of them. Relay reads them over OPC UA, and the drill
gives them to Sigint as the historian would. Sigint sees unit B stop too, and the control system also has low casing at GL-07 and
GL-08, so three alarms are raised by both ([decision 20](../../docs/explanation/decisions/0020-a-control-systems-alarm-is-a-reading.md)).

| File | What it is |
|---|---|
| `lattice/field.yaml` | The `field` namespace's ontology: the field, compression station, compressor units, wells, pumpers' routes, historian tags, `lift_gas_from` and `on_route` |
| `af_register.py` | Loads a field's asset register (a PI AF-shaped export: `elements.csv`, `attributes.csv`) into Lattice |
| `register/` | The register for Sigint's demo field: GLC, its units A to C, GL-01 to GL-24, their 153 tags, 27 of them alarms of the control system, and the two pumpers' routes |
| `sigint/assets.yaml` | Which Lattice elements Sigint watches, and their limits |
| `sigint/alarms.yaml` | The alarm that takes two people to turn off (`second_person`; `setup/dispatch.yaml` has it too), and the field's alarm records: compressor trip (urgent), header low (high), well casing low (normal), and what each well makes, which is what its alarm loses |
| `seer/lessons.yaml` | The lesson about GLC trips Seer starts with |
| `data/historian.csv.gz` | 04:00 to 14:30 on the day of the trip: every tag as the historian polled it |
| `scenario.yaml` | The site and ports the drill kit starts (the freezer drill's + 100) |
| `site.yaml`, `setup/` | What `tools/onboard.py` sends to each piece: Dispatch's processes, people and rotas, Helm's policies, and where the rest is |
| `config/` | Relay (the operator and the two pumpers on ntfy, with email for kim when it is down; the control room on ntfy and Teams), Dispatch, Helm, Seer and Conn for the drill on one machine |
| `../kit/scada_sim.py` | The field's control system, simulated: an OPC UA server with the register's tags, their quality and their history |
| `drill.py` | The drill |

## Run the drill on one machine

With the seven repos cloned side by side, `make install` run in each, and relay installed in Sigint's venv
(`uv pip install -p sigint/.venv/bin/python -e relay`):

```bash
sigint/.venv/bin/python relay/drill/gas-lift/drill.py   # starts NATS :4223 and the six services, onboards, runs, stops
```

Each run starts from a fresh state folder and onboards the field first: every piece's kinds to Relay, the field's
ontology and register to Lattice, the GLC lesson to Seer, the assets and alarm records to Sigint. It replays the day
shifted to end now, and checks every hop: the alerts on Relay, the 24 that name the trip as
their cause, one case and one page for all 25, the three alarms that the control system and Sigint both raise joining the case
that has them already, the operator accepting it in Conn, Sigint's labels, Seer's brief from
the field's lessons, a restart of unit B requested in Helm and approved by someone else in Conn, who both say what they checked, never while somebody works on it, one chain on Conn's case page,
the cases closing as the header recovers, an alarm held back by its own well's workover while two others ring, and an alarm on a well added to a route and one with Lattice stopped each ringing
someone, and the header's alarm, which the field lists, staying on until a second person agrees to turn it off, and coming back by itself. At the end the control room is paged when it waits, and jo when sam ends it. Lines marked `!` are findings, not failures. `--report out.json`
writes the numbers, and `--keep` leaves the stack running to look at in Conn.

## What it found

The first runs showed where Ops OS still assumed a house: 25 alarms were 25 cases and 25 pages, someone merged 24 of
them by hand, the trip's case closed while 23 of the alerts merged into it were still open, and Seer cited the lesson
about trips for GL-07's stuck valve. The findings, and the issues filed to fix them, are in
[#106](https://github.com/areed145/relay/issues/106).

The drill now asserts the fixes. Sigint names the trip in the other 24 alarms, from the relations Lattice's ontology
marks with `impact` ([#98](https://github.com/areed145/relay/issues/98)); Dispatch keeps them in one case with one page
([#72](https://github.com/areed145/relay/issues/72)) that closes with the last of them
([#99](https://github.com/areed145/relay/issues/99)); GL-07's own fault, older than the trip, stays out of it;
the page counts the 24 without ringing again, through a webhook, since a field has no Home Assistant
([#100](https://github.com/areed145/relay/issues/100)); and
Seer recalls the lesson for the trip and not for GL-07 ([#104](https://github.com/areed145/relay/issues/104)).
