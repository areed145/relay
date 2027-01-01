# A synthetic offshore field

An offshore field that isn't real, on the [simulation kit](../kit/README.md): small wellhead platforms, two satellites that gather what they make, a
production platform and a gas platform joined by a bridge, a flare on a structure of its own, and two lines to shore. About once a week something goes wrong, a
made-up crew of eight responds through Ops OS, and the response is scored. [Three projects, one Ops
OS](../../docs/ops-os/projects.md#then-an-offshore-field) says what it is for.

How its things are connected follows Ocant, the made-up offshore field in Fuzer that was once called Okan. Its names and numbers are its own.

```mermaid
flowchart LR
  W[Wells on a wellhead platform] --> FL[Flowline] --> S[Satellite] --> PL[Line] --> MBP[Production platform] --> XO[Oil line] --> OM[Meter onshore]
  MBP -- gas, over the bridge --> V[Inlet separator] --> T[Three trains] --> H[One header]
  H -- lift gas --> W
  H --> XG[Gas line] --> GM[Meter onshore]
  V -- what the trains can't take --> F[Flare]
  V -- too much liquid: trips --> T
  S -- shut: shuts in --> W
  MP[Methanol pump] -- keeps ice out of --> G[A gas platform's flowline] --> V
```

## What is in it

| Things | How many | What they are |
|---|---|---|
| Wellhead platforms `WP-1` to `WP-8` | 8, up to 20 | Five wells each. Nobody lives there. Some send what they make by way of a neighbor |
| Wells `M-101` to `M-805` | 40, up to 100 | 20 on gas lift, 10 that flow by themselves, 5 gas wells and 5 water injectors |
| Trains `MBG-A`, `MBG-B`, `MBG-C` | 3 | Three compressor stages each, with a cooler after each that runs on sea water. Together they have 6 % to spare |
| Lines to shore | 2 | Oil and gas, each with a meter at both ends for the oil |

- **The lift gas and the buyer draw on one header,** and nobody puts either first. When a train stops there is too little for both.
- **A well on gas lift** makes what its own well tests say it makes at that much lift gas. The tests are in `register/details.csv`.
- **A gas well's flowline is as cold as the sea.** It stays open only while methanol goes into it.
- **Decks are one above another,** so what is on a platform says which deck it is on and how high that is.

**The place is made up,** and so are the water depths. The points are in Matagorda Bay on the coast of Texas, which is a few meters deep, and nothing of the field is
there. The register says 185 to 233 ft of water, so that the platforms are of the kind that a field like this has.

## What goes wrong

| Upset | What follows by itself | Who should have it | What puts it right |
|---|---|---|---|
| A train's bearing wears | It shakes more and more, and trips itself. A third of the gas is flared, the header drops, and every well on gas lift makes less | Mechanic | Stop the train, change the bearing, start it |
| A cooler fouls | The gas leaves it too warm, and its train takes less | Mechanic | Wash it, while the train runs |
| Liquid carries over | The inlet separator fills within minutes, and all three trains trip | Operator | Free the drain, then start each train |
| The methanol pump stops | The gas wells' flowline begins to block after half an hour and is shut two hours later | Operator | Get the pump going |
| A satellite's shutdown valves close | Every platform behind it is shut in, those by way of a neighbor too | Operator | Open it |
| The platform's oil meter drifts | Nothing: the line's pressure is steady, and no oil is lost | Operator | Decline the alarm, and prove the meter |
| Something happens to a mechanic who is out at a platform | Nobody hears from them, and no instrument says so. They miss their check-in | Operator, never who is missing | Go and find them |

A start, a stop or an opening goes through Helm. The platform's manager approves it, or the superintendent onshore. The rest is done by hand. A train that is stopped on
purpose hasn't tripped, so its repair raises no alarm of its own.

## Run it

It needs what the kit's [toy site](../kit/README.md#live-through-a-month) needs.

```sh
P=sigint/.venv/bin/python
$P relay/sim/kit/stand.py relay/sim/matagorda --weeks 7          # each upset once
$P relay/sim/kit/stand.py relay/sim/matagorda --only 0 --keep    # one, and leave it running, to look at in Conn
```

## Its size

```sh
python relay/sim/matagorda/grow.py --platforms 20 --to /srv/matagorda      # a copy of this folder, with 100 wells in it
```

The first eight platforms stay as they are, whatever the size.

## What it leaves out

- **A headcount.** Who is out at a platform is known, and who has reached the muster point isn't ([#577](https://github.com/areed145/relay/issues/577)).
- **Boats, helicopters and the weather for them** ([#520](https://github.com/areed145/relay/issues/520), [#521](https://github.com/areed145/relay/issues/521)). A made-up crew is wherever
  its work is.
- **A platform shutdown, and the start after it in order** ([#630](https://github.com/areed145/relay/issues/630)).
- **A storm that is days away.** Conn shows the next 12 hours ([#581](https://github.com/areed145/relay/issues/581)), and leaving a platform is decided days before.
- **A buyer who takes less, and valves that send oil or lift gas another way** ([#629](https://github.com/areed145/relay/issues/629)).
- **Whether a command took effect.** Its policies have `confirm: false` until Helm finds a reading that is part of its target
  ([helm#87](https://github.com/areed145/helm/issues/87)).

`site.yaml` says that it is an exercise, so that its pages, cases and commands can't be taken for real. It isn't to be installed beside the homes before
[the plan](../../docs/ops-os/projects.md) says so.
