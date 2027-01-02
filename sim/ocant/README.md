# Ocant, a synthetic offshore field

An offshore field that isn't real, on the [simulation kit](../kit/README.md): a production platform, a gas platform with three compressor trains, two
satellites, a platform with new wells, 24 jackets, 177 wells and the lines between them. About once a week something goes wrong, a made-up crew of eight
responds through Ops OS, and the response is scored. [Three projects, one Ops OS](../../docs/ops-os/projects.md#then-an-offshore-field) says what it is for.

Ocant is the made-up field that Fuzer was tried on. It comes here as files, and nothing here needs Fuzer. What is new is that it answers: Fuzer's own copy is a record of
what happened, and this one goes on, goes wrong, and can be put right.

```mermaid
flowchart LR
  W[Wells on a jacket] --> J[A neighboring jacket] --> ST[Satellite] --> PP[Production platform] --> M[Oil meter] --> E[Escravos, onshore]
  PP -- gas, over the bridge --> V[Inlet separator] --> T[Three trains] --> H[Lift gas header]
  G[Three gas wells] --> H
  H -- lift gas --> W
  H --> EGP[Gas plant, onshore]
  V -- what the trains can't take --> F[Flare]
  V -- too much liquid: trips --> T
  J -- shut: shuts in --> W
```

## What is in it

| Things | How many | What they are |
|---|---|---|
| Jackets `OKJ-01` to `OKJ-24` | 24 | Small platforms with wells. Nine send their oil by way of a neighbor, and are shut when it is |
| Wells `OK-J01-01` and so on, `OK-NWP-G1` to `G3` | 177 | 142 on gas lift, three gas wells, and the rest flow by themselves |
| Trains `GGCP-TRAIN-A`, `B` and `C` | 3 | A gas turbine, three compressors such as `20-K-2200B` and three coolers each. Together they have 15 % to spare |
| Lines | 61 | On the sea floor and over the bridges, most of them for oil and lift gas |
| Readings | 1,145 | Ocant's own instruments, and eleven that the alarms need, such as whether a train runs |
| Documents | 45 | Fourteen drawings, seven procedures, 24 manuals and datasheets |
| Records | 13 tables | Work orders, notifications, maintenance plans, permits, isolations, spare parts, the log book, downtime, wall thickness, lab results, alarm settings, and two equipment lists |

- **The gas wells and the trains fill one header.** When a train stops, or the largest gas well does, there is too little lift gas, and every well on gas lift makes less.
- **Everything has three names,** as it would in a real field: the drawing's, `20-K-2200B`; the maintenance system's, `OCANT-20-K2200B`; and for a reading the historian's,
  `OK_GGCP:20-VT-2200B.PV`. Lattice has them all.
- **Ocant's documents have mistakes in them,** which Fuzer put there for its own tests. Two of the coolers' alarm settings are wrong, and Sigint shows them beside its own.

**The place is as Ocant has it,** off the coast of Nigeria, and nothing of it is there. Where things are on a platform is made up here: they stand in rows, so
that each can be seen.

## How it breaks down

Lattice's hierarchy `equipment` says what is part of what, with about ten things at each level:

| Under | There is |
|---|---|
| The field | `Central platforms`, `Central jackets`, `Satellite 1 area`, `Satellite 2 area`, the platform `OKA_NWP`, `Main pipelines` and `Shore` |
| A satellite's area | The satellite and the jackets whose oil goes by way of it |
| `OKA_PP`, `OK_GGCP` and `OKA_NWP` | Their systems, such as `GGCP gas compression` with the trains and their headers |
| A jacket | Its wells, its flowline, its lift gas line and its camera |
| `Main pipelines` | The lines that serve no one jacket, by what they carry |

Ocant's own records have no levels between the field and its platforms, or between a platform and its equipment, so the areas and systems are made here (`AREAS` and `SYSTEMS`
in `take.py`). A hold on a platform covers everything in its systems.

The hierarchy `flow` has the oil and gas from where they end, the two terminals onshore and the flare: under each are the lines that go there and the
platforms and jackets that feed them. A platform with several lines out is under each of them.

## Its cameras

They are drawn, and every picture says that it is made up. Ocant has none of its own. They are at the simulator's door, `/cameras/GGCP-CAM/now.png`, and for the last two days at
`/cameras/GGCP-CAM/<Unix seconds>.png`. A case shows the nearest one.

| Camera | What it shows |
|---|---|
| `GGCP-CAM` | The compression deck: smoke over each train that runs, and the flare, which is larger the more of the gas the trains can't take |
| `NWP-CAM` | The line of each gas well, white with ice as far as hydrates have grown in it |
| `ST2-CAM`, and `J01-CAM`, `J05-CAM`, `J07-CAM` and `J18-CAM` | The landing of Satellite 2, and of four jackets. A jacket's lamp is green while its shutdown valve is open and red while it is shut |

A landing has a boat at it while one of the crew is there, and the deck has a person on it. Only the made-up crew is seen, not a real person who practices.

## What goes wrong

| Upset | What follows by itself | Who should have it | What puts it right |
|---|---|---|---|
| A compressor's bearing wears | It shakes more and more, and trips its whole train. Gas is flared, the header drops, and every well on gas lift makes less | Mechanic | Stop the train, change the bearing, start it |
| A cooler fouls | The gas leaves it too warm, and its train takes less | Mechanic | Wash it, while the train runs |
| Liquid carries over | The inlet separator fills within minutes, and all three trains trip | Operator | Free the drain, then start each train |
| Hydrates form at a gas well | Its pressure climbs, and its line is shut within an hour and a half. Without `OK-NWP-G2` the header drops too | Operator | Put methanol into the line |
| A jacket's shutdown valve closes | Every jacket that sends its oil by way of it is shut in | Operator | Open the valve |
| The oil meter drifts | The platform says that it sends more oil than comes ashore. The pumps' pressure says that no oil is lost | Operator | Nothing: it is a false alarm. Prove the meter |
| Somebody doesn't check in | Nobody hears from whoever is at a platform or jacket | Operator | Go and look |

## Try it

From the folder that has the pieces side by side, with what [the kit](../kit/README.md#try-a-site) needs:

```sh
P=sigint/.venv/bin/python
$P relay/sim/kit/stand.py relay/sim/ocant --weeks 7          # each upset once
$P relay/sim/kit/stand.py relay/sim/ocant --only 0 --keep    # one, and leave it running, to look at in Conn
relay/.venv/bin/python relay/sim/documents.py ocant          # its documents, read by Dossier and scored
```

The drawings and four of the datasheets are scans. `take.py` had Dossier recognize their text once and put it behind the picture, mistakes and all, so reading
them needs neither the `scan` extra nor its memory.

## What it costs

Measured on a machine with four cores, where everything runs sixty times as fast as it will for good:

| | |
|---|---|
| Readings | About 147,000 a day: 66 of the instruments every minute, which are those that the alarms need, and the rest every half hour, in turns |
| The simulator | 170 MB, and less than a hundredth of a core at real speed |
| Its small Relay, and that Relay's NATS | 140 MB and 90 MB, and a hundredth of a core or two |
| Sigint's pass over its 54 assets | 3 s as a rule, and 35 s for the first, which reads ten days |

A thousand instruments that all report in the same minute make everything after them wait, which is why the slow ones take turns.

## Where its files come from

`take.py` made `register/`, `documents/` and `places.geojson` from the folder that Fuzer's `fakeplant generate` writes. It was run once, and needs to be
run again only if Ocant changes:

```sh
cd fuzer && uv run fakeplant generate
uv run python ../relay/sim/ocant/take.py fakeplant/data/ocant --day 2027-01-01
```

- **Old versions of a manual** are left out, and so are the parts of Ocant that only Fuzer has a use for, such as its costs and its emails.
- **The records are as of the day in the first line of `documents/records.sql`.** `sim/kit/records.py` makes a database of them in which every date has moved to
  the day when the exercise begins. They move once, and from then on time goes by.

## What it leaves out

- **Its records don't grow.** A bearing that was changed yesterday has no work order in the maintenance system.
- **A headcount.** Who is out at a platform is known, and who has reached the muster point isn't ([#577](https://github.com/areed145/relay/issues/577)).
- **Boats, helicopters and the weather for them** ([#520](https://github.com/areed145/relay/issues/520), [#521](https://github.com/areed145/relay/issues/521)). A made-up crew is wherever
  its work is.
- **A platform shutdown, and the start after it in order** ([#630](https://github.com/areed145/relay/issues/630)).
- **Valves that send oil or lift gas another way** ([#629](https://github.com/areed145/relay/issues/629)). The valve that lets gas past the trains is there, and can't be told to open.
- **Whether a command took effect.** Its policies have `confirm: false` until Helm finds a reading that is part of its target
  ([helm#87](https://github.com/areed145/helm/issues/87)).

`site.yaml` says that it is an exercise, so that its pages, cases and commands can't be taken for real. It isn't to be installed beside the homes before
[the plan](../../docs/ops-os/projects.md) says so.
