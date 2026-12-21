# The field stack: a gas lift compressor cascade drill

The work-site twin of the home stack (`stack/`): Ops OS at a gas lift field, and the drill that runs a compressor
trip through every piece. It is the home loop with a field's assets, a field's alarms, a second person to approve
commands, Helm and Seer in the loop, and a fault that cascades.

```
asset register ─▶ Lattice ── assets, lift_gas_from ──▶ Sigint ─▶ Relay ─▶ Dispatch ─▶ pager ─▶ operator's phone
                                                         ▲          │         │                     │
                                      labels (true, consequential)  │         └─ brief ◀── Seer     Conn
                                                                     └──── Helm ◀── restart, approved by the control room
```

The scenario is Sigint's `gas_lift_field` demo (`sigint.scenarios.gas_lift_field`): 24 wells polled every ~15
minutes and a three-unit compression station. Unit B trips for four hours; the injection header falls about 80 psi
and every well on it loses casing pressure. Well GL-07 already has a fault of its own (an unloading valve stuck
open), so one well alarm is real and must stay its own case.

| File | What it is |
|---|---|
| `lattice/field.yaml` | The `field` namespace's ontology: the field, compression station, compressor units, wells, historian tags, and `lift_gas_from` |
| `af_register.py` | Loads a field's asset register (a PI AF-shaped export: `elements.csv`, `attributes.csv`) into Lattice |
| `sample/af-northfield/` | The register for Sigint's demo field: GLC, its units A to C, GL-01 to GL-24 and their 126 tags |
| `sigint/assets.yaml` | Which Lattice elements Sigint watches, and their limits |
| `sigint/alarms.yaml` | The field's alarm records: compressor trip (urgent), header low (high), well casing low (normal) |
| `local/` | Relay, Dispatch, Helm, Seer and Conn for one machine: site `northfield`, the home ports + 100 |
| `run-local.sh` | Starts them, beside the home stack if it is running |
| `drill.py` | The drill |

## Run the drill on one machine

With the seven repos cloned side by side, `make install` run in each, and relay installed in Sigint's venv
(`uv pip install -p sigint/.venv/bin/python -e relay`):

```bash
relay/stack/field/run-local.sh                          # NATS :4223, Lattice, Relay, Dispatch, Helm, Seer, Conn
sigint/.venv/bin/python relay/stack/field/drill.py      # Sigint runs inside the drill, replaying the demo
relay/stack/field/run-local.sh stop
```

Start from an empty `$STACK_DIR` (`rm -rf /tmp/ops-os-field`): the drill isn't idempotent. It replays the demo
shifted to end now, and checks every hop: the alerts on Relay, a case and a page for each, the
operator accepting the trip and merging the rest into it in Conn, Sigint's labels, Seer's brief from the field's
lessons, a restart of unit B requested in Helm and approved by someone else in Conn, one chain on Conn's case page,
and the cases closing as the header recovers. Lines marked `!` are findings, not failures. `--report out.json`
writes the numbers.

## What it found

The drill passes, but a cascade shows where Ops OS still assumes a house: 25 alarms become 25 cases and 25 pages,
someone merges 24 of them by hand, and the trip's case closes while 23 of the alerts merged into it are still open.
The findings, and the issues filed to fix them, are in
[#106](https://github.com/areed145/relay/issues/106).
