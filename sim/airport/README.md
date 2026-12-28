# Harbor, a synthetic airport

Two runways, two concourses with four gates each, and a day's flights that need all of it: power, a bag line, a ramp that people can work
on, deicing fluid when there is ice, and an open runway. It runs on the [simulation kit](../kit/README.md), and about once a week
something goes wrong. It began as the navigation aids and lights of the [tower drill](../../drill/tower/README.md).

**It stands in for no certified system, and never commands an aircraft.** It isn't real, and `site.yaml` says so: its pages begin with
"Exercise:", and Helm runs its commands only on an adapter that is marked for exercises. Run it on a setup of its own until it is agreed that
it may run beside the homes (#464).

```sh
P=sigint/.venv/bin/python
$P relay/sim/kit/stand.py relay/sim/airport --weeks 8                            # each upset once
$P relay/sim/kit/stand.py relay/sim/airport --seed 2 --start 2026-11-01 --only 7 # a thunderstorm at eleven in the morning
```

## What it asks that a house doesn't

- **Trouble against a plan.** A flight is late when it leaves after its time, so nothing at the gate is past a limit of its own. The
  flight feed says how many minutes each gate is behind, and Sigint watches the average of a concourse.
- **Effects that outlive their cause.** Each gate has a flight every hour and forty minutes. A flight that leaves late keeps the next from its
  gate, so after two hours of storm it takes hours to catch up, and flights three hours late are canceled.
- **More than one team.** An aircraft on a runway takes three of them on one case: operations decide, a tow crew gets it off, and tech ops inspect the
  runway before it opens. The alarm clears once the aircraft is off, but the case goes on until the runway was inspected. The operations desk answers for the weather, the runways and the fluid, and tech ops for what is
  broken. The duty manager approves each command, and is asked when a team doesn't answer.

| Goes wrong | Who | What is right |
|---|---|---|
| A thunderstorm | Operations | Hold the ramp, and say when work starts again |
| An aircraft stuck on a runway | Operations, tow crew, tech ops | Have it towed, then inspect the runway |
| Deicing fluid runs short in icy weather | Operations | Order more before the tank is empty |
| A bag line jams | Tech ops | Clear it, then start it through Helm |
| A dirty photo eye says a line is jammed | Tech ops | Decline it: the bags still move |
| One concourse loses its feeder | Tech ops | Transfer it to the standby feeder through Helm |
| A glide slope wanders out of tolerance | Tech ops | Transfer it to the standby transmitter through Helm |
| The flight feed freezes | Tech ops | Restart it through Helm |

These are irregular operations, as [ACRP Report 65](https://nap.nationalacademies.org/read/14667/chapter/2) has them.

## Its map

`register/places.geojson` has each thing's place, in longitude and latitude, and `gis/taxiways.geojson` the taxiways, which aren't in the register. **The
place is made up:** it is marsh on the coast of Texas, and no airport is there.

## What it can't show yet

- **A flight isn't a thing of its own.** It lives inside the world, and only its gate is in Lattice. A work order at the oilfield needs the same
  ([#470](https://github.com/areed145/relay/issues/470)).
- **One team has a case at a time**, since Dispatch's steps come one after another.
- **Nobody hears whether a command took effect**, until Helm finds a reading that is part of its target
  ([helm#87](https://github.com/areed145/helm/issues/87)).
