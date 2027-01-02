# Three projects, one Ops OS

The homes run on Ops OS with every piece working. Beside them, on the same running pieces, are two projects that aren't real: an
oilfield and an airport. Something goes wrong at each about once a week, and Ops OS has to work through it. What that teaches comes back as a better
Ops OS for all three, never as a special case for one.

This page is the plan. The work is [epic #450](https://github.com/areed145/relay/issues/450) and the milestone
[Three projects, one Ops OS](https://github.com/areed145/relay/milestone/11).

## What a project is

A **project** is a namespace in Lattice and the sites whose things are in it.

| Project | Namespace | Sites | Real |
|---|---|---|---|
| The homes | `home` | `lake`, `hewie` | Yes |
| The oilfield, a shale gas field near Port O'Connor, Texas | `field` | `northfield` | No, an exercise |
| Ocant, an offshore field, not at the lake yet ([#743](https://github.com/areed145/relay/issues/743)) | `offshore` | `ocant` | No, an exercise |
| The airport | `airfield` | `harbor` | No, an exercise |

Nothing new keeps a list of projects. A site's setup says its namespace, as Sigint's already does, and a site with no setup of its own is in
the node's project. So the two houses, which share a namespace, go on hearing each other's alarms, and a node with one project works as it does today.

An **exercise** is a project that isn't real. Its folder says so once, and every piece that could mistake it for real asks.

Every console shows one project at a time. It opens on the node's own, `N` picks another or all of them, and a line at the top still says what is open in another
real one. An exercise never calls from there. In Conn the choice is one setting for all its pages, the map and its console, and it stays until another is picked.

## What leaked between projects

In December 2026 the lake house, the gas lift field and the tower were onboarded from the drills' folders to one set of pieces, and one alarm
was raised, at the airport. Most of what it showed is fixed since.

| What happened | Should be | Issue | Now |
|---|---|---|---|
| It opened three cases, and rang Adam's phone, the field's operator and the tower's controller | One case, one page, to the controller | [#451](https://github.com/areed145/relay/issues/451) | Fixed |
| The page said the glide slope was at the lake | At `harbor` | [#453](https://github.com/areed145/relay/issues/453) | Fixed |
| Helm couldn't tell where the glide slope is, and refused the command. The field's routes found nobody | Each piece asks about the project's own namespace | [#452](https://github.com/areed145/relay/issues/452) | Fixed |
| The second folder was refused, because both have a trigger called `sigint-alarms` | Each project has names of its own | [#454](https://github.com/areed145/relay/issues/454) | Open |
| Nothing said it wasn't real | Pages, cases and commands of an exercise are marked, and can't reach a real phone or device | [#455](https://github.com/areed145/relay/issues/455) | Fixed |
| Every console listed all three together | One project at a time, picked with `N` | [#550](https://github.com/areed145/relay/issues/550) | Fixed |
| Conn's measures counted it with the house's alarms | Counted by project | [#457](https://github.com/areed145/relay/issues/457) | In part: Seer's lessons are kept by project. Dispatch's and Helm's counts aren't |

No synthetic site could run beside the homes until the first three and the exercise mark were done.

## How a synthetic site runs

A synthetic site is as much like a real one as it can be, so that nothing in a piece knows the difference. It has its own small Relay,
linked to the hub as Hewie's is.

```mermaid
flowchart LR
  subgraph SITE[A synthetic site]
    W[World: causes and effects,<br/>in real time] --> C[Control system and<br/>other feeds] --> L[Its own Relay]
    U[Upsets: about<br/>one a week] --> W
    K[Answer key]
  end
  L --> H[(Relay hub and historian)] --> P[Sigint, Dispatch,<br/>Seer, Conn]
  P <--> CREW[Made-up crew,<br/>or a real person]
  P --> HELM[Helm] -- commands --> C
  P -- what was done --> S[Score] --> R[Weekly review]
  K --> S
```

- **The world** steps in real time. A compressor that trips lowers a pressure, which lowers what each well makes. It first writes a month of
  history, so that Sigint knows what is normal.
- **Other data** comes too: weather and work orders at both, a production plan at the field, a flight schedule at the airport.
- **The crew** accepts, does the steps, hands over at shift change, and is sometimes late or wrong. A real person can take a seat in it from Conn,
  for an upset of their own ([Practice at a made-up site](https://areed145.github.io/conn/how-to/practice/)).
- **The answer key** stays with the simulator. No piece can read it.

| | Oilfield | Airport |
|---|---|---|
| **Upsets** | A compressor trip at full load; a dehydrator that goes out, so that the gas is flared; wells that freeze in a cold front; a disposal pump that fails and shuts wells in; a power dip over one pad; a radio tower down; a gas detector; a gauge that drifts, which is a false alarm | A thunderstorm that stops departures; a disabled aircraft on a runway; a baggage jam; a power cut in one concourse; deicing fluid running short; a glide slope out of tolerance; a flight feed that freezes |
| **What it asks that a house doesn't** | Hundreds of the same thing, routes, a loss in gas, work on equipment that a hold protects | Things that live for hours, trouble measured against a plan rather than a limit, many teams on one case |

The airport's are irregular operations, as [ACRP Report 65](https://nap.nationalacademies.org/read/14667/chapter/2) has them. Neither site stands in
for a safety system or a certified one.

## Where the simulators run

On the lake's Proxmox host, in **one virtual machine of their own**, with both simulators, both small Relays and a historian for them. It
runs since December 28, 2026 ([#464](https://github.com/areed145/relay/issues/464)). [Run the simulators beside the homes](../how-to/run-the-simulators.md)
has the steps, which were rehearsed in containers first. With a real InfluxDB, everything on it used 2.1 GB of memory, 1.6 GB of it InfluxDB.

The host is an Intel Core Ultra 5 225H (14 cores) with 32 GB of memory and a 1 TB disk. From its recorded settings in December 2026:

| Guest | Memory it may use |
|---|---|
| Home Assistant | 4 GB |
| InfluxDB, Grafana | 3 GB |
| The web apps | 12 GB |
| Ops OS | 4 GB |
| **Free for Proxmox, its disk cache and anything new** | **9 GB** |

| The simulators' machine | To start with | Why |
|---|---|---|
| Memory | 4 GB, fixed | The oilfield with 200 wells and the airport, each with its Relay and NATS, took 600 MB. A real InfluxDB took 1.6 GB more |
| Processor | 2 cores, with a lower share than the homes' guests | Both sites together took under 5 % of one core |
| Disk | 64 GB, with a limit on its speed | About 1 GB for the day of messages NATS keeps at 200 wells, then a month of history for each site |

The oilfield starts with **200 wells**. It was measured in December 2026 at real speed, for about three minutes of a quiet day on a 4-core test machine:

| | 40 wells | 200 wells |
|---|---|---|
| Things Sigint watches | 60 | 284 |
| Readings a minute | 33 | 308 |
| The simulator, its Relay and NATS | 270 MB, 1 % of a core | 300 MB, 2 % of a core |
| Sigint, on Ops OS's own machine | 263 MB, 4 % of a core | 290 MB, 18 % of a core |
| One pass of Sigint, each minute | 1 to 2 s | 7 to 8 s |
| Messages stored a day, at the field and the hub together | 0.12 GB | 0.9 GB |

So the simulators' machine has room to spare, and **Ops OS's own machine, with 2 cores and 4 GB, is the one to watch**: Sigint's work grows with the number of
things. If more memory is ever needed, one of the host's two slots is empty.

**What it does to a house's alarm** was measured on December 28, 2026, at real speed: a pretend house of 60 rooms, the oilfield with 200 wells and the airport on one Ops OS, held
to 2 cores as at the lake ([#459](https://github.com/areed145/relay/issues/459)). Six rooms went cold one after another in each part, and Sigint looked once a minute.

| | From Sigint's next look to the house's alarm, median and worst | A pass over the house | Ops OS's memory and processor |
|---|---|---|---|
| The house alone | 0.3 s, 0.4 s | 1.5 s | 0.8 GB, 5 % of a core |
| A quiet day at both sites | 1.1 s, 1.6 s | 3.7 s | 0.9 GB, 19 % |
| An upset at both | 2.0 s, 2.7 s | 4.4 s | 0.9 GB, 22 % |
| Their historian hangs | 0.8 s, 0.9 s | 1.7 s | 0.9 GB, 8 % |
| The oilfield floods Relay, 500 readings a second | 3.3 s, 3.5 s | 5.2 s | 0.9 GB, 69 % |
| It floods it as fast as it can, 4,700 a second | 3.2 s, 4.3 s | 4.8 s | 1.2 GB, 144 % |

The hub kept 300,000 of the oilfield's readings in the flood, as its limit said, and every message of the house. Not covered: a real InfluxDB, Seer, and the readings of each well's
mode, which came to the oilfield later.

**If a simulator misbehaves:**

| It | The homes |
|---|---|
| Uses all its memory, processor or disk | Don't notice. All three are capped, which is why it is a virtual machine: Proxmox can cap [how fast one writes](https://pve.proxmox.com/pve-docs/qm.1.html), and a container has no such setting of its own |
| Floods Relay with readings | Get an alarm up to 4 s later, and lose nothing. [`max_msgs_per_subject`](../explanation/topology.md#retention) keeps each site to its own share of the hub's room |
| Fills the historian | Don't notice. The simulators have a historian of their own, written by their own Relays, and Sigint reads each historian on its own ([#471](https://github.com/areed145/relay/issues/471)) |
| Reaches for a house | Can't. Its network is closed but for the Relay hub's port for sites, and it holds no key to a house |
| Has to go | One command stops the machine. The homes' pieces see two sites go quiet, which rings nobody who isn't taking part |

Hewie's host is a smaller one, and its link to the lake is the one thing the homes' alarms cross. A rented server would keep the load away from the houses, but not from
Ops OS, and would cost money each month.

## Then an offshore field

The oilfield onshore is a shale gas field since December 2026 ([#626](https://github.com/areed145/relay/issues/626)), though the lake still runs the older one. The offshore
field is a site of its own ([#632](https://github.com/areed145/relay/issues/632)), in [`sim/ocant`](https://github.com/areed145/relay/tree/main/sim/ocant). It is Ocant, the made-up field that Fuzer was tried on: six platforms,
24 jackets and 177 wells, with its own drawings, procedures, work orders and logs. They come as files, so nothing of Fuzer runs here. Ocant was a record of what had happened. Here it
answers: things go wrong, a command changes them, and a made-up crew puts them right. It took the place of a smaller field in Matagorda Bay in January 2027
([#743](https://github.com/areed145/relay/issues/743)), and can be laid beside Fuzer's own pages while [Fuzer is replaced](fuzer.md).

It asks for things that neither a house nor the field onshore does, and most show at the airport too:

| Need | Also at | Where it stands |
|---|---|---|
| Who is on board, and who has reached the muster point | A ramp when lightning is close | [#577](https://github.com/areed145/relay/issues/577), without a headcount yet |
| A job waits for a boat, a helicopter, a seat or the weather | A stand, a tug | [#520](https://github.com/areed145/relay/issues/520), [#521](https://github.com/areed145/relay/issues/521) |
| Leaving ahead of a storm is decided on a forecast, days before | Cancelling flights | Conn shows the next 12 hours ([#581](https://github.com/areed145/relay/issues/581)). Days ahead isn't built |
| A platform goes on alone when its link drops | A house | [#89](https://github.com/areed145/relay/issues/89) |
| What a failure reaches depends on which valves are open | A concourse on its second feeder | [#629](https://github.com/areed145/relay/issues/629) |
| Starting a whole facility again, in order, as one approved thing | Lighting after a power cut | [#630](https://github.com/areed145/relay/issues/630) |
| Decks one above another | The levels of a terminal | [#631](https://github.com/areed145/relay/issues/631) |
| Nobody starts a train again alone, or while somebody works on it | Power put back on a concourse | Built, and on at every made-up site ([#866](https://github.com/areed145/relay/issues/866)). Who isolated what, and how it was proven dead, goes with the permit below |
| A trip that is bypassed, a permit that is open | A navigation aid out for maintenance | [#522](https://github.com/areed145/relay/issues/522) |

Until then nothing in the kit or in a piece may take a pad, a road or a route for granted. Those are words of one site's folder.

## From an upset to a better Ops OS

Each upset is scored against its key: found in time, one case, the right person, the right first step, a safe command, recovered, and nothing in another
project. Then a review sorts each finding:

1. **The site's own configuration.** A limit, a step or a role was wrong. Change the site's folder.
2. **A fault in a piece.** File a bug.
3. **Something no piece can do.** File a gap, but only if it says how the same need shows in **at least two of the three projects**, in words that
   fit each. Otherwise it is configuration, or it waits for a second case.

A fix comes with the upset replayed from its seed, which failed before, and with the drill that runs all three side by side passing. This is how emergency
exercises work: a list of timed events, a cell that plays everyone outside, an evaluation guide written beforehand, and an improvement plan
([FEMA's HSEEP](https://www.fema.gov/sites/default/files/2020-04/Homeland-Security-Exercise-and-Evaluation-Program-Doctrine-2020-Revision-2-2-25.pdf)).

## The order

1. **Keep projects apart:** [#451](https://github.com/areed145/relay/issues/451), [#452](https://github.com/areed145/relay/issues/452) and
   [#453](https://github.com/areed145/relay/issues/453), then the exercise mark ([#455](https://github.com/areed145/relay/issues/455)), with a drill that has all
   three side by side ([#458](https://github.com/areed145/relay/issues/458)).
2. **The simulation kit** ([#460](https://github.com/areed145/relay/issues/460)). It can start at once, on a machine of its own.
3. **The oilfield** ([#461](https://github.com/areed145/relay/issues/461)) **and the airport** ([#462](https://github.com/areed145/relay/issues/462)), each on its
   own, with the weekly review ([#463](https://github.com/areed145/relay/issues/463)).
4. **Living together:** names ([#454](https://github.com/areed145/relay/issues/454)), a project picker in every console
   ([#550](https://github.com/areed145/relay/issues/550), and Conn's [#456](https://github.com/areed145/relay/issues/456)), measures and lessons by project ([#457](https://github.com/areed145/relay/issues/457)), a historian of
   its own for a site ([#471](https://github.com/areed145/relay/issues/471)) and the load ([#459](https://github.com/areed145/relay/issues/459)).
5. **Beside the homes at the lake** ([#464](https://github.com/areed145/relay/issues/464)): both run there since December 28, 2026, after Adam's yes. The project picker is on there too.

6. **The offshore field** ([#632](https://github.com/areed145/relay/issues/632)): Ocant's world, documents, alarms, crew and upsets are there, and it is lived through each week in CI. It runs beside the others next ([#695](https://github.com/areed145/relay/issues/695)).

**Done when** all three have run on one set of pieces for four weeks, with an upset at each synthetic site every week, none of it reaching a house, its phones or
its measures, and each finding filed.
