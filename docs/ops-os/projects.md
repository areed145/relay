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
| The oilfield | `field` | `northfield` | No, an exercise |
| The airport | `airfield` | `harbor` | No, an exercise |

Nothing new keeps a list of projects. A site's setup says its namespace, as Sigint's already does, and a site with no setup of its own is in
the node's project. So the two houses, which share a namespace, go on hearing each other's alarms, and a node with one project works as it does today.

An **exercise** is a project that isn't real. Its folder says so once, and every piece that could mistake it for real asks.

## What leaks between projects today

In December 2026 the lake house, the gas lift field and the tower were onboarded from the drills' folders to one set of pieces, and one alarm
was raised, at the airport.

| What happened | Should be | Issue |
|---|---|---|
| It opened three cases, and rang Adam's phone, the field's operator and the tower's controller | One case, one page, to the controller | [#451](https://github.com/areed145/relay/issues/451) |
| The page said the glide slope was at the lake | At `harbor` | [#453](https://github.com/areed145/relay/issues/453) |
| Helm couldn't tell where the glide slope is, and refused the command. The field's routes found nobody | Each piece asks about the project's own namespace | [#452](https://github.com/areed145/relay/issues/452) |
| The second folder was refused, because both have a trigger called `sigint-alarms` | Each project has names of its own | [#454](https://github.com/areed145/relay/issues/454) |
| Nothing said it wasn't real | Pages, cases and commands of an exercise are marked, and can't reach a real phone or device | [#455](https://github.com/areed145/relay/issues/455) |
| Conn's measures counted it with the house's alarms | Counted by project | [#457](https://github.com/areed145/relay/issues/457) |

Until the first three and the exercise mark are done, no synthetic site may run beside the homes.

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
- **The crew** accepts, does the steps, hands over at shift change, and is sometimes late or wrong. A real person can take any place in it.
- **The answer key** stays with the simulator. No piece can read it.

| | Oilfield | Airport |
|---|---|---|
| **Upsets** | A compressor trip at full load; wells that freeze in a cold front; a disposal pump that fails and shuts wells in; a power dip over one pad; a radio tower down; a gas detector; a gauge that drifts, which is a false alarm | A thunderstorm that stops departures; a disabled aircraft on a runway; a baggage jam; a power cut in one concourse; deicing fluid running short; a glide slope out of tolerance; a flight feed that freezes |
| **What it asks that a house doesn't** | Hundreds of the same thing, routes, a loss in barrels, work on equipment that a hold protects | Things that live for hours, trouble measured against a plan rather than a limit, many teams on one case |

The airport's are irregular operations, as [ACRP Report 65](https://nap.nationalacademies.org/read/14667/chapter/2) has them. Neither site stands in
for a safety system or a certified one.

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
4. **Living together:** names ([#454](https://github.com/areed145/relay/issues/454)), a project picker in Conn
   ([#456](https://github.com/areed145/relay/issues/456)), measures and lessons by project ([#457](https://github.com/areed145/relay/issues/457)) and the load
   ([#459](https://github.com/areed145/relay/issues/459)).
5. **Beside the homes at the lake** ([#464](https://github.com/areed145/relay/issues/464)), once Adam says yes to installing it.

**Done when** all three have run on one set of pieces for four weeks, with an upset at each synthetic site every week, none of it reaching a house, its phones or
its measures, and each finding filed.
