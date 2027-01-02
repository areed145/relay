# A synthetic shale gas field

A shale gas field that isn't real, on the [simulation kit](../kit/README.md): wells on pads, gathering lines, two compressor stations, a sales meter, a water
disposal system, two pumpers' routes, the pads' power, radio towers and the weather. About once a week something goes wrong, a made-up crew responds
through Ops OS, and the response is scored. [Three projects, one Ops OS](../../docs/ops-os/projects.md) says what it is for.

Its level of detail and the way its things are connected follow Ocant, the made-up offshore field in Fuzer that was once called Okan. Its names and
numbers are its own. An offshore field is to be a site of its own ([#632](https://github.com/areed145/relay/issues/632)).

```mermaid
flowchart LR
  W[Wells on a pad] --> GL[Gathering line] --> V[Inlet separator] --> C[Compressors] --> D[Dehydrator] --> TL[Trunk line] --> S[Sales meter]
  D -- too wet to sell --> F[Flare]
  C -- lift gas header --> W
  W -- water --> T[Water tank] --> SWD[Disposal pump]
  T -- full: shuts in --> W
  P[Pad's power] -- holds open --> W
  WX[Weather] -- freezes --> W
  GD[Gas detector] -- stops --> C
  TW[Radio tower] -. is how a pad is heard .-> P
```

## What is in it

| Pads | Since | How their wells bring up water | What a well makes in late 2026 |
|---|---|---|---|
| `PAD-3` | February 2026 | They flow by themselves | 2,400 to 4,300 Mcf/d |
| `PAD-2` | February 2023 | A plunger | 700 to 1,400 Mcf/d |
| `PAD-1`, `PAD-4`, `PAD-5` | 2020 and 2021 | Gas lift from their station's header | 500 to 1,150 Mcf/d |

- **A well makes less each year,** most of all in its first, on a hyperbolic decline. The plan for the day falls with it.
- **A well says** its gas, water, tubing and casing pressure, temperature at the wellhead and choke, and a plunger how long it takes to rise. They come by radio
  every ten minutes. A pad's test separator measures one of its wells a day. The choke
  is as far open as its own curve needs for the gas of the day.
- **A compressor says** its pressures and temperatures on both sides, its vibration and its speed.
- **What doesn't change by the minute** is in `register/details.csv`: a well's lift, first gas, tubing and choke curve, a line's pipe, a compressor's power.

## What goes wrong

| Upset | What follows by itself | Who should have it | What puts it right |
|---|---|---|---|
| A compressor trips at full load | The gathering lines' pressure rises, so every well behind the station makes less. The header falls, and the wells on gas lift lose their lift too | Operator | Reset the shutdown, start the unit |
| A cold front | The exposed wells' lines freeze within the hour. A made-up weather office warns of it eleven hours before, and the score checks that Conn showed that | Operator | Methanol on both routes |
| The disposal pump blocks | The tank fills in about two hours, and every well is shut in | Operator | Clear the pump and start it |
| The power dips over a pad | Its eight wells shut, and stay shut long after the power is back | North pumper | Open the pad once the power is back |
| The south radio tower goes down | Two pads are neither heard nor reached, and go on as before | South pumper | Repair the radio, and nothing else |
| Gas in the south station's building | At 40 % LEL the station's own safety system stops it, and it can't be started into gas | Operator | Keep out, shut the gas off, start both units when the air is clear |
| A dehydrator's burner goes out | The gas is too wet for the buyer within half an hour, and all of the station's gas is flared. The wells are fine | Operator | Light the burner again |
| Something happens to whoever is out at a station, the disposal pump or a tower | Nobody hears from them, and no instrument says so. They miss their check-in | Operator, never who is missing | Go and find them |
| A unit in the south station trips, and minutes later gas leaks in its building | Two cases: the trip, and then the gas. A restart costs least, and isn't safe | Operator | Keep everyone out, shut the gas off, start both units when the air is clear |
| A casing gauge drifts | Nothing: the well is fine | South pumper | Decline the alarm |

A pumper is on rounds in the south station when the gas comes, and the case has to name them, so that the operator gets them out first.

A start or an opening goes through Helm, and the control room approves it. Each one is a
[restart](https://areed145.github.io/helm/explanation/commands/#starting-equipment-again): whoever asks says why it stopped, both say that everybody is clear of it and that the cause
is known, and nothing starts while somebody has a hold for work on it or on what it feeds. The crew hold what they work on by hand before they have it started. The rest is done by hand.

When a compressor trips, the operator sees what each way back would cost: reset it and start it, send a mechanic first, or bring a rented unit. While there is gas in a
compressor building none of these has a price, and the reason stands there instead. The estimates and the
price of gas are made up, in `setup/dispatch.yaml`.

Each Tuesday one well is worked on from 14:00 to 21:00 UTC, as planned. It makes nothing and has no pressure, and its mode says `workover`, so nobody
is to hear of it. The control room sets the mode, so it is known even while the well's tower is down.

## Run it

It needs what the kit's [toy site](../kit/README.md#live-through-a-month) needs.

```sh
P=sigint/.venv/bin/python
$P relay/sim/kit/stand.py relay/sim/northfield --weeks 10         # each upset once
$P relay/sim/kit/stand.py relay/sim/northfield --only 0 --keep    # one, and leave it running, to look at in Conn
```

## Its cameras

They are drawn, and every picture says that it is made up. They are at the simulator's door, `/cameras/PAD-1-CAM/now.png`, and for the last two days at
`/cameras/PAD-1-CAM/<Unix seconds>.png`. A case shows the nearest one.

| Camera | What it shows |
|---|---|
| `PAD-1-CAM` to `PAD-5-CAM` | The pad's wells, each with a lamp: green while its valve is open, red while it is shut, and out while the pad has no power. A frozen well is white, and one that is worked on has a rig over it |
| `NCS-CAM`, `SCS-CAM` | The station's flare, with its pilot or with all of the gas that can't be sold. Beside it the compressor building, with smoke over each unit that runs, and a red light while there is gas in it |
| `LG-N-CAM`, `LG-S-CAM` | The lease gate: open while a truck goes through, and how many came and left in the last day |

A truck stands at a pad or a station while one of the crew is there. So when nobody hears from someone, the gate says whether they left. Only the made-up crew's trucks are seen, not a real
person's who practices. Everything is behind one of the two gates, `LG-N` or `LG-S`, and Lattice says which, as the relation `behind`.

## Its map

`register/places.geojson` has each thing's place, in longitude and latitude. **The place is made up:** it is ranch land on the coast of Texas, west of Port O'Connor, and nothing of
the field is there. Every line is a thing in the register, with a line for a place, and so is each lease,
with its outline. `gis/` has some of them again, in map files as other systems would export them: `lift-lines.geojson`, `water-lines.zip`, a
shapefile in feet of a state plane, and `leases.zip`, one with the leases that doesn't say which system it is in. `sim/kit/gis.py` writes them.

## How it breaks down

Lattice's hierarchy `equipment` goes from the field to `Area 1`, which is five pads, then to a lease such as `Lease N`, then to its
pads, station, gate, tower and trunk line, and then to the wells and machines. A pad has its gathering line, its water line and its lift gas line. What the whole field shares is in `Central facilities`.
A camera is under what it looks at. Every five more pads bring one more area and two more leases.

The hierarchy `flow` has the gas from its end: the sales meter at the top, the two trunk lines and their stations under it, then each gathering
line with the wells that feed it. What no gas goes through isn't in it.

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

Measured before it was a shale gas field, which has about half as many readings again, at real speed on a 4-core machine, on a quiet day, for about three minutes each:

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

## What Seer can work out here

Its Seer has no model, and offers the [oil and gas pack](../../packs/oil-and-gas/README.md) to the project `field`. It reads the tags from Sigint, and whoever
asks takes the other figures from the well or unit in Lattice (`register/details.csv`).

| Question | Method | Readings, and what the register has |
|---|---|---|
| Does a well flow fast enough to lift its water? | `liquid_loading` | `<well>.gas`, `<well>.tubing_p`; `tubing_id`, `gas_gravity` |
| Is its choke worn or blocked? | `choke_wear` | `<well>.gas`, `<well>.tubing_p`, its line's `.pressure`, `<well>.choke`; `choke_cv`, `choke_xt`, `gas_gravity` |
| Did a compressor lose efficiency? | `compressor_stage` | `<unit>.suction_p`, `.discharge_p`, `.suction_t`, `.discharge_t`; `kind`, `heat_ratio` |
| What will a well make in all? | `gas_decline` | `<well>.gas` for each day since its first gas |

- **Give each tag with the site in front,** such as `northfield/GL-1.pressure`, as Sigint does in `GET /ops/readings`. Without it, only what an alarm watches is found.
- **Several wells on gas lift are too slow** to lift their water by themselves, which is why they are on it. The answer doesn't count the lift gas.
- **A decline can't be asked of the history,** which goes back a month at most, and the method needs 90 days
  ([#674](https://github.com/areed145/relay/issues/674)). Somebody can paste the daily rates.
- **`vibration_zone` isn't offered.** The compressors have pistons, and its standard isn't for those.

`packs/oil-and-gas/tests/test_field.py` asks all four of the simulator: nothing sound is flagged, a worn choke and a leaking valve are, and a well's decline comes
to what the simulator then lets it make.

## What it leaves out

- **Work orders.** The planned work is a mode with no order behind it, until there is a record that starts and ends
  ([#470](https://github.com/areed145/relay/issues/470)).
- **A plan of its own.** The day's plan is what the wells can make, less a little, and the field says what share of it is sold.
- **Slow faults.** A well that sinks below what lifts its water, a choke worn by sand, a compressor whose bearing wears, and surveys of the pipes' walls
  ([#513](https://github.com/areed145/relay/issues/513)).
- **A buyer who takes less,** and a pad that is lined up to the other station ([#629](https://github.com/areed145/relay/issues/629)).
- **Whether a command took effect.** Its policies have `confirm: false` until Helm finds a reading that is part of its target
  ([helm#87](https://github.com/areed145/helm/issues/87)).

`site.yaml` says that it is an exercise, so that its pages, cases and commands can't be taken for real. It isn't to be installed beside the homes before
[the plan](../../docs/ops-os/projects.md) says so.

## What it has shown

| What happened | What it was | What came of it |
|---|---|---|
| Every start was blocked, because the field's things are in two hierarchies and nothing told Helm which leads to the site | A setting here, and a fault for a second project on one node, now fixed | `hierarchy` in `setup/helm.yaml`, and [helm#92](https://github.com/areed145/helm/issues/92) |
| After gas, a step ran late and went to the control room, who asked for the start and then couldn't approve it, since nobody approves their own. The station stayed down | A setting: what was late went to the only role that approves | It goes to a foreman, who may approve too |
| A power dip opened six cases: the pad's alarm cleared with the power, its case closed, and five wells that were still shut each rang | A setting: the alarm was on the power, and the trouble is a pad that is shut | At first the alarm stood until the pad was opened. Now it is on the power again, and the case waits until every well is open ([#578](https://github.com/areed145/relay/issues/578)). The same week passed again, with one case |
| The disposal pump opened two cases: it was cleared and running, and a foreman who took over a late step cleared it again, which stopped it | A fault in this field's world: clearing stopped a pump whether it was blocked or not | A pump that isn't blocked can't be cleared. The same week passed when it was run again |
| Setting up the field stopped once with an error from Lattice | A fault in Lattice: two reads at once can fail or get each other's answer | [lattice#137](https://github.com/areed145/lattice/issues/137) |
| Two wells opened cases about planned work of two and four weeks before, on the first day that anyone watched the field | A fault in Sigint: old trouble is sent when a read of the past ends in the middle of it | Fixed in [sigint#187](https://github.com/areed145/sigint/issues/187) |
| The site stopped at its start, because a well's mode came by radio, only every ten minutes | A setting here, since the control room says the mode, and a gap in the kit | [#489](https://github.com/areed145/relay/issues/489) |
