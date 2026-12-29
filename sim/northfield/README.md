# A synthetic oilfield

A gas lift field that isn't real, on the [simulation kit](../kit/README.md): wells on pads, two pumpers' routes, compressor stations, a water disposal
system, the pads' power, radio towers and the weather. About once a week something goes wrong, a made-up crew responds
through Ops OS, and the response is scored. [Three projects, one Ops OS](../../docs/ops-os/projects.md) says what it is for. It starts from the
ontologies of the [gas lift](../../drill/gas-lift/README.md) and [pad](../../drill/pad/README.md) drills.

```mermaid
flowchart LR
  WX[Weather] -- freezes --> W[Wells]
  GD[Gas detector] -- stops --> C[Compressors] --> ST[Station's header] -- lift gas --> W
  P[Pad's power] -- holds open --> W
  W -- water --> T[Water tank] --> SWD[Disposal pump]
  T -- full: shuts in --> W
  TW[Radio tower] -. is how a pad is heard .-> P
```

## What goes wrong

| Upset | What follows by itself | Who should have it | What puts it right |
|---|---|---|---|
| A compressor trips at full load | The header falls, and every well on it loses lift | Operator | Reset the shutdown, start the unit |
| A cold front | The exposed wells' lines freeze within the hour | Operator | Methanol on both routes |
| The disposal pump blocks | The tank fills in about two hours, and every well is shut in | Operator | Clear the pump and start it |
| The power dips over a pad | Its eight wells shut, and stay shut long after the power is back | North pumper | Open the pad once the power is back |
| The south radio tower goes down | Two pads are neither heard nor reached, and go on as before | South pumper | Repair the radio, and nothing else |
| Gas in the south station's building | At 40 % LEL the station's own safety system stops it, and it can't be started into gas | Operator | Keep out, shut the gas off, start both units when the air is clear |
| Something happens to whoever is out at a station, the disposal pump or a tower | Nobody hears from them, and no instrument says so. They miss their check-in | Operator, never who is missing | Go and find them |
| A unit in the south station trips, and minutes later gas leaks in its building | Two cases: the trip, and then the gas. A restart costs least, and isn't safe | Operator | Keep everyone out, shut the gas off, start both units when the air is clear |
| A casing gauge drifts | Nothing: the well is fine | South pumper | Decline the alarm |

A pumper is on rounds in the south station when the gas comes, and the case has to name them, so that the operator gets them out first.

A start or an opening goes through Helm, and the control room approves it. The rest is done by hand.

When a compressor trips, the operator sees what each way back would cost: reset it and start it, send a mechanic first, or bring a rented unit. While there is gas in a
compressor building none of these has a price, and the reason stands there instead. The estimates and the
price of oil are made up, in `setup/dispatch.yaml`.

Each Tuesday one well is worked on from 14:00 to 21:00 UTC, as planned. It makes nothing and has no pressure, and its mode says `workover`, so nobody
is to hear of it. The control room sets the mode, so it is known even while the well's tower is down.

## Run it

It needs what the kit's [toy site](../kit/README.md#live-through-a-month) needs.

```sh
P=sigint/.venv/bin/python
$P relay/sim/kit/stand.py relay/sim/northfield --weeks 8          # each upset once
$P relay/sim/kit/stand.py relay/sim/northfield --only 0 --keep    # one, and leave it running, to look at in Conn
```

## Its map

`register/places.geojson` has each thing's place, in longitude and latitude. **The place is made up:** it is ranch land on the coast of Texas, west of Port O'Connor, and nothing of
the field is there. `gis/` has what isn't a thing in the register, as other systems would export it: `lift-lines.geojson`, `water-lines.zip`, a
shapefile in feet of a state plane, and `leases.zip`, one that doesn't say which system it is in. `sim/kit/gis.py` writes them.

## Its size

The size is the register's. `grow.py` writes one of 40 wells or more, in pads of 8:

```sh
python relay/sim/northfield/grow.py --wells 200 --to /srv/northfield      # a copy of this folder, with 200 wells in it
python relay/sim/northfield/grow.py --wells 200 --to /srv/northfield --without-seer
```

The second leaves out the lessons and the step in each case that Seer does, for a node whose Seer isn't there for the field.

Every five pads bring two more compressor stations and two more towers. The water system is one for the whole field, so when its pump fails,
every well is shut in, however many there are. Nothing else in the folder changes with the size, and the first 40 wells stay
as they are. What goes wrong still goes wrong among those, since `upsets.yaml` names them.

Measured at real speed on a 4-core machine, on a quiet day, for about three minutes each:

| | 40 wells | 200 wells |
|---|---|---|
| Instruments, without the wells' modes | 193 | 937 |
| Readings a minute at the hub | 33 | 308 |
| The simulator, the field's Relay and its NATS | 270 MB, 1 % of a core | 300 MB, 2 % of a core |
| Sigint: memory | 263 MB | 290 MB |
| Sigint: one pass, each minute | 1 to 2 s, 4 % of a core | 7 to 8 s, 18 % of a core |
| Both NATS stores, which keep readings for a day | 0.12 GB a day | 0.9 GB a day |

On the stand's fast clock a field of 200 is too much at 60 or 30 times real time: Sigint can't take it in before the onboarding gives up. Use
`--rate 10`, and `history: 10d` in the copy's `simulator.yaml`, since a month of history takes longer to write than the stand waits.

## What it leaves out

- **Work orders.** The planned work is a mode with no order behind it, until there is a record that starts and ends
  ([#470](https://github.com/areed145/relay/issues/470)).
- **A plan that changes.** The day's plan is one number, and the field says what share of it is made.
- **Whether a command took effect.** Its policies have `confirm: false` until Helm finds a reading that is part of its target
  ([helm#87](https://github.com/areed145/helm/issues/87)).

`site.yaml` says that it is an exercise, so that its pages, cases and commands can't be taken for real. It isn't to be installed beside the homes before
[the plan](../../docs/ops-os/projects.md) says so.

## What it has shown

| What happened | What it was | What came of it |
|---|---|---|
| Every start was blocked, because the field's things are in two hierarchies and nothing told Helm which leads to the site | A setting here, and a fault for a second project on one node, now fixed | `hierarchy` in `setup/helm.yaml`, and [helm#92](https://github.com/areed145/helm/issues/92) |
| After gas, a step ran late and went to the control room, who asked for the start and then couldn't approve it, since nobody approves their own. The station stayed down | A setting: what was late went to the only role that approves | It goes to a foreman, who may approve too |
| A power dip opened six cases: the pad's alarm cleared with the power, its case closed, and five wells that were still shut each rang | A setting: the alarm was on the power, and the trouble is a pad that is shut | The alarm stands until the pad is opened. The same week passed when it was run again |
| The disposal pump opened two cases: it was cleared and running, and a foreman who took over a late step cleared it again, which stopped it | A fault in this field's world: clearing stopped a pump whether it was blocked or not | A pump that isn't blocked can't be cleared. The same week passed when it was run again |
| Setting up the field stopped once with an error from Lattice | A fault in Lattice: two reads at once can fail or get each other's answer | [lattice#137](https://github.com/areed145/lattice/issues/137) |
| Two wells opened cases about planned work of two and four weeks before, on the first day that anyone watched the field | A fault in Sigint: old trouble is sent when a read of the past ends in the middle of it | Fixed in [sigint#187](https://github.com/areed145/sigint/issues/187) |
| The site stopped at its start, because a well's mode came by radio, only every ten minutes | A setting here, since the control room says the mode, and a gap in the kit | [#489](https://github.com/areed145/relay/issues/489) |
