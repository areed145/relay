# Harbor, a synthetic airport

Two runways, two concourses with four gates each, and a day's flights that need all of it: power, a bag line, a ramp that people can work
on, deicing fluid when there is ice, and an open runway. It runs on the [simulation kit](../kit/README.md), and about once a week
something goes wrong. It began as the navigation aids and lights of the [tower drill](../../drill/tower/README.md).

**It stands in for no certified system, and never commands an aircraft.** It isn't real, and `site.yaml` says so: its pages begin with
"Exercise:", and Helm runs its commands only on an adapter that is marked for exercises. Run it on a setup of its own until it is agreed that
it may run beside the homes (#464).

```sh
P=sigint/.venv/bin/python
$P relay/sim/kit/stand.py relay/sim/airport --weeks 9                            # each upset once
$P relay/sim/kit/stand.py relay/sim/airport --seed 5 --start 2026-11-01 --only 1 # a thunderstorm
```

Its crew of eight are on Badge's list (`setup/badge.yaml`), and Dispatch goes by it. Badge's repository is private, so a machine without it runs the month
by Dispatch's setup alone and says so.

## What it asks that a house doesn't

- **Trouble against a plan.** A flight is late when it leaves after its time, so nothing at the gate is past a limit of its own. The
  flight feed says how many minutes each gate is behind, and Sigint watches the average of a concourse.
- **Effects that outlive their cause.** Each gate has a flight every hour and forty minutes. A flight that leaves late keeps the next from its
  gate, so after two hours of storm it takes hours to catch up, and flights three hours late are canceled.
- **More than one team.** An aircraft on a runway takes three of them on one case: operations decide, a tow crew gets it off, and tech ops inspect the
  runway before it opens. Operations see what towing it and repairing it where it stands would each cost, with the hourly cost of a closed runway,
  before they choose. The prices are made up. The alarm clears once the aircraft is off, but the case goes on until the runway was inspected. The operations desk answers for the weather, the runways and the fluid, and tech ops for what is
  broken. The duty manager approves each command, and is asked when a team doesn't answer.

| Goes wrong | Who | What is right |
|---|---|---|
| A thunderstorm | Operations, tow crew, tech ops | Hold the ramp, and say when work starts again |
| An aircraft stuck on a runway | Operations, tow crew, tech ops | Have it towed, then inspect the runway |
| Deicing fluid runs short in icy weather | Operations | Order more before the tank is empty |
| A bag line jams | Tech ops | Clear it, then start it through Helm |
| A dirty photo eye says a line is jammed | Tech ops | Decline it: the bags still move |
| One concourse loses its feeder | Tech ops | Transfer it to the standby feeder through Helm |
| A glide slope wanders out of tolerance | Tech ops | Transfer it to the standby transmitter through Helm |
| The flight feed freezes | Tech ops | Restart it through Helm |
| Nobody hears from a technician out at a glide slope | Operations | Go and find them |

Somebody of the tow crew is on the ramp when the thunderstorm comes. The case has to name them, though it is about the weather.

Three teams then work that case at the same time (`airport-storm` in `setup/dispatch.yaml`): operations tell the airlines, the tow crew count everyone in, and tech ops
try the standby power from indoors. Each is paged and has a deadline of its own, and the case goes on to getting flights moving once all three are done.

A thunderstorm watch comes about eight hours before the storm, and an advisory about ten hours before the freezing rain, from a made-up weather office. Conn shows them under
*The next 12 hours*, and the score checks that it did.

A storm is one case until the last gate is back on time (`back_for` in `setup/dispatch.yaml`). Run by day (seed 17), the lightning was over by 15:05, six gates
were still behind at 18:18, the last was back at 19:39, and the case closed by itself 15 minutes later.

These are irregular operations, as [ACRP Report 65](https://nap.nationalacademies.org/read/14667/chapter/2) has them.

## Its aircraft

Two made-up sensors see them, and speak what real ones do, so the airport's Relay reads them with the bridges it would read real ones with
([Bridges](../../docs/explanation/bridges.md#ads-b-receivers-and-radars)). Nothing here listens to a real receiver or radar.

| | ADS-B receiver (`ADSB`) | Approach radar (`RADAR`) |
|---|---|---|
| **Where** | `/adsb/data/aircraft.json` at the simulator's door | ASTERIX over UDP to 127.0.0.1:8932, a turn every 5 seconds |
| **Sees** | Whatever says where it is within 150 miles, on the ground too | Whatever flies above its horizon within 60 miles |
| **Misses** | Small aircraft that have no ADS-B | The ground, so also an aircraft that is stuck on a runway |

- **The airport's own** come 23 minutes before their hour at a gate and leave after it. They wait for a runway as the gates do: in a storm the arrivals circle
  east of the airport, and go elsewhere after 40 minutes. When an aircraft is stuck on one runway, they take the other.
- **What passes by**: airliners up high at all hours, and small aircraft down low by day. Some of those only the radar sees.
- **They follow the world and change nothing in it.** A flight whose aircraft went elsewhere still leaves from its gate, and nothing keeps two aircraft apart but
  at the runway.
- **None can be taken for a real one**: every address begins with `f8`, which no country's do, and every callsign with `HARB`.

`traffic.py` is how they fly, `../kit/sensors.py` the sensors, and `examples/` has a scan of each, as it is on Relay.

## Its cameras

`CAM-1` is over the bag line of concourse A and `CAM-2` over that of concourse B, at `/cameras/CAM-1/now.png` of the simulator's door, and `/cameras/CAM-1/<Unix seconds>.png` for
the last two days. They are drawn, and every picture says that it is made up. A case about a bag line shows the one that sees it. In a jam the bags lie in a heap at the photo eye, and when only the
eye is dirty they go by as ever, though the instruments say the same of both.

## Its map

`register/places.geojson` has each thing's place, in longitude and latitude, and `gis/taxiways.geojson` has the taxiways again, as another system would export them. A taxiway, a navaid and a
runway's lights are under their runway in the hierarchy, so a hold on a runway covers them, and a camera is under the bag line it looks at. **The
place is made up:** it is farmland on the coast of Texas, about 8 km northeast of Oyster Lake Park and across the bay from Palacios, and no airport is there.

## What Seer can work out here

The test setup has a Seer without a model, with the [airport pack](../../packs/airport/README.md). Anybody can ask it, and it reads the tags from Sigint:

| Question | Method | Readings |
|---|---|---|
| When are flights back on time after a storm, and how many are canceled? | `flight_recovery` | Each gate's `behind`, and `FEED.rate`: the flights an hour that the open runways take, 0 while none is open |
| Will the deicing fluid last? | `fluid_lasts` | `DEICE.level`, and `DEICE.truck`: the minutes until the truck on its way is here, 0 when none is |

`packs/airport/tests` asks both during the exercise's own storms and shortages, and compares the answers with what the simulator then does. The rest is
in `register/details.csv`, so in Lattice: each gate's `timetable` and `turn`, what each runway `takes`, and the tank's `capacity`, `truck` and `delivery`.
Whoever asks takes them from there. A tag needs the site in front, such as `harbor/A1.behind`, as Sigint gives it in `GET /ops/readings`.

## What it can't show yet

- **A flight isn't a thing of its own.** It lives inside the world, and only its gate is in Lattice. A work order at the oilfield needs the same
  ([#470](https://github.com/areed145/relay/issues/470)).
- **Nobody hears whether a command took effect**, until Helm finds a reading that is part of its target
  ([helm#87](https://github.com/areed145/helm/issues/87)).
