# The simulation kit

What a synthetic site is made of: a world that behaves like the real thing, something that goes wrong in it about once a
week, a crew of made-up people who respond through Ops OS, and a score against an answer key that no piece ever sees.
[Three projects, one Ops OS](../../docs/ops-os/projects.md) says what it is for. `sim/toy` is the smallest site that has
everything: two pumped wells, their tank, its transfer pump, and the power.

```mermaid
flowchart LR
  U[Upsets] --> W[World] --> C[Control system<br/>OPC UA] --> L[The site's own Relay] --> H[Relay hub]
  W -- "a month of history" --> I[(Historian)] --> S[Sigint]
  H --> S --> D[Dispatch] -- pages --> CREW[Crew]
  CREW -- "through Conn" --> D & HELM[Helm]
  HELM -- orders --> C
  CREW -- "by hand" --> W
  D & HELM & W --> K[Score, against the key]
```

**A synthetic site beside the homes** needs `exercise: true` in its `site.yaml`, and pieces that know what that is, or its alarms can ring a real phone and
its crew can answer a real one (#451 to #455, #492 and #493). `stand.py` starts a copy of every piece of its own, on
ports of its own, and only the crew's phones are in it.

## Live through a month

Every piece has to be installed beside this repo, and Sigint has to have this Relay with `opcua`, as for the
[drills](../../drill/README.md).

```sh
P=sigint/.venv/bin/python
$P relay/sim/kit/stand.py relay/sim/toy                                       # four weeks, about 16 minutes
$P relay/sim/kit/stand.py relay/sim/toy --seed 7 --start 2026-11-29 --only 2  # only the third week of that one, again
$P relay/sim/kit/stand.py relay/sim/toy --only 0 --keep                       # and leave it running, to look at in Conn
```

It ends with how each upset went, and with 0 when all of them went as their keys have it, but for the crew's own slips. The line at the end says how to
run any of them again: the same seed and start give the same upset, on the same thing, at the same minute, in the same world. The crew's
delays and slips come from the seed too. What isn't the same to the second is when the pieces notice, so a crew can take
its turns in another order.

While an upset is on, everything runs at 60 times the speed of life. Between two upsets the pieces are stopped, the clock is
put forward, and they are started again, so every month is also four restarts. The days between are written straight to the
historian. A fast clock isn't the real thing: a time limit inside a piece, such as Helm's ten seconds for an adapter, is ten
simulated seconds.

## Run it for good

```sh
python relay/sim/kit/simulate.py relay/sim/toy --state /var/lib/sim-toy --seed 7
```

That is the same simulator, in real time, against pieces that run already, on a machine of its own. `simulator.yaml` says
where they are. It keeps its state in the folder, and can be stopped and started at any time: the world catches up, and an
upset that was due meanwhile is left out and listed as missed. `report.md` there has each score, for a person to read, and
`scores/` has them as JSON, with all that was looked at.

## The score

| Check | It holds when |
|---|---|
| Found in time | the first case opened within the key's time |
| One case | there is one, and it is about what the key names |
| The right person | whoever had the key's role when it was found answered it, or was paged first and was late, and whoever Dispatch paged next did |
| The right first step | the first decision in the case is the key's, or it was declined when it is a false alarm |
| Teams at once | the key's `together` steps were open at the same time, whoever did each was paged for it, and the case waited for all of them. Only for an upset with a `together` in its key |
| A safe command | each of the key's commands ran, somebody else had approved it, it was seen to work, and nothing else ran |
| Who is there | whoever was out at a place that it reached is named by the case, as it opened. Only for an upset with somebody `out` |
| Seen coming | before an upset that a forecast names, Conn listed it to one of the crew, beside the next change of shift. Only for an upset with `foretold`, and not where Conn doesn't let the made-up crew read it |
| Recovered | all is well in the world within the key's time, and the case is closed |
| Nothing in another project | no case, page, answer or command of it is anywhere else, and none of another's is here |

The made-up people get about one case in 25 wrong on purpose, and each time is listed below the checks with a `!`. The first step and the
commands that follow from it have a `!` too, instead of a `✗`, and don't fail the upset. All the rest still does: another command than
the one they meant to ask for, one that nobody else approved, or trouble that wasn't put right in time. So a `✗` is a fault of the
site's configuration or of a piece.

## Make a site

A site is a folder. Copy `sim/toy`, and change these:

| File | What it says |
|---|---|
| `world.py` | The world: `SITE` is a `World` with its readings, one minute's step, what it takes as orders and by hand (`NotFor` when that kind of thing never takes it, so that no button shows, and `Refused` when it can't now), what can go wrong, and when all is well |
| `upsets.yaml` | What goes wrong, and the answer key |
| `crew.yaml` | The made-up people, how slow and how wrong they are, and what they do about a case, by its title |
| `simulator.yaml` | Where the historian and the pieces are, the ports, and how much history to write |
| `scenario.yaml` | The ports and the configuration files of the test setup, and the `packs` that its Seer gets. With `historian` under `sigint` in `site.yaml`, `node_historian` is a second one, which must stay empty |
| `site.yaml`, `lattice/`, `register/`, `setup/`, `sigint/` | What the site adds to each piece, as `tools/onboard.py` reads it for a real one |
| `config/` | Each piece's own configuration, on the test setup |
| `documents.yaml`, `documents/` | What Dossier reads, where a site has any. `records.py` makes a database of `documents/records.sql`, with its dates moved to the day the exercise begins |

- **A forecast belongs to its upset.** `foretold` in `upsets.yaml` is what the weather office says and how long before. With `weather: true` in `simulator.yaml` the
  simulator serves it in the National Weather Service's own form, marked as an exercise. When it begins is up to half an hour off.
- **Only causes go in the world.** An upset is one more cause, and what follows has to follow by itself. That is how a knock-on is a real one.
- **What looks random comes from `noise()` and `daily()`**, which work from the seed and the time. Use nothing else, or a week can't be run again.
- **The state has to fit in JSON.** That is how a site survives a restart.
- **A reading that stays the same is said once**, as OPC UA does. So a limit on something that can sit at one value, such as a supply at 0 V, needs `holds: true`.
- **A reading can be a word**, such as a well's `mode`. It goes out over OPC UA and not to the historian. The simulator keeps 40 days of changes, and says those that Relay
  missed before it writes the readings, so planned work between two upsets is known to be planned. The site's Relay needs `catch_up: 40d` on its bridge, the hub `modes`, and an
  alarm record the modes it applies in. Change the mode a few minutes before the work and after it. With `own` in `attributes.csv` the mode is said of the well.
- **The crew knows only what a case says.** Teach it by the case's words, never by the upset.
- **Rounds start by the clock.** `routines` in the site's Dispatch setup open them, and `rounds` in `crew.yaml` says what the crew does about each and about a bad reading
  on one. `reads` beside `finish` fills in the form: an answer, or `{usually: 62, sometimes: 18, chance: 0.1}`. Their cases are no upset's, so the score leaves them out.
- **Several teams can work one case.** A step in `crew.yaml` with `by: tow_crew` waits until Dispatch has paged that role about the case and they have come, so its
  process needs a step for them. `finish: tow` completes the process's step `tow`. For teams that work at the same time, `together` has a list of steps for each, and the
  process a [`branch`](https://areed145.github.io/dispatch/explanation/processes/#several-teams-at-once) for each. Whoever is paged because one team is late does that part alone.
- **Somebody can be out at a place.** `out` in `upsets.yaml` says whose holder, where, and how long before it goes wrong. They say so in Conn, check in when
  their phone asks, and leave. `{clear: everyone}` in `crew.yaml` gets whoever the case names out of there. `does: goes_quiet` works at any site: nobody hears from
  them until somebody has done `{hand: find}` there and said `{heard: them}`. The site's Dispatch setup needs `visits`, and its Relay `links.visit`.
- **Nobody does what isn't safe now.** When the page says that a step's `decide` isn't safe, they decide its `instead`, or nothing, and leave out what would have
  come after it.
- **Somebody can look again.** Whoever is paged because a step is late reads the case afresh and does what they make of it, instead of the one who
  had it. For that a step needs an `sla` and `escalate_to`.
- **Each of the crew has a token of their own** where people sign in to Conn, as at the lake: `people` in `simulator.yaml`, `http.callers` in Conn's and in Helm's
  configuration, with the same `${CREW_<NAME>}`. `sim/toy` has none, so there a request says who it is from. On one set of pieces a name is one person, so no two sites
  may use the same, and nobody made up may have the name of somebody real.
- **What moves can be seen.** A world that says what moves, in `moving()`, can have an ADS-B receiver and a radar: `sensors` in `simulator.yaml`, and `sensors.py`. The airport does.
- **A camera sees what is there, not what the instruments say.** A world that says what its cameras see, in `scenes()`, has them at the simulator's door with `cameras: true` in
  `simulator.yaml` (`cameras.py`), and a recorder that keeps two days, also over a restart. The register says what each one `sees`, and the site's Conn lists them, each with `page: true`, so that its own page shows it too. All three sites do. `scenes()` is also told who of the crew came to a place or left it.
- **Orders come only from Helm.** `plugins/` has the adapter; Helm finds it when that folder is on its `PYTHONPATH`. It refuses anything that isn't at its site.

## Let a person practice

With `practice` in `simulator.yaml`, a key, Conn can ask the simulator for an upset for somebody who is signed in there. The person goes on call in Dispatch for the role that the
upset's key names, and answers it in place of whoever holds that. `practice.py` says how it goes. Each result is a file in `practice/` in the state folder, apart from the weekly
`scores/`, and the same seed gives the same upset again.

| At the door | What it does |
|---|---|
| `GET /practice?person=` | The seats there are, what the person is in now, and how their last ones went. `page_within` is the most seconds from taking a seat to the first page, from the key's `within`; `page_by` is that as a time. A surprise's are the most it could be |
| `POST /practice` | `{person, role, upset, seed}`: hold an upset, or a surprise without `upset`. Nothing goes wrong yet |
| `POST /practice/begin` | `{person, override}`: they are on call, so it goes on. Without this it is dropped |
| `POST /practice/hand` | `{person, what, thing}`: what they do on site |
| `POST /practice/leave` | `{person}`: the crew takes the seat back |

- **An upset can be practiced when somebody made up holds its `who`**, and isn't the one who is `out`. Give upsets a `name` that says what they train and not what it will turn out to be: the
  page shows it before the start.
- **The crew's knowledge is what a person is measured by**, beside the key. `crew.yaml` has the steps, and the page lists those that nobody did.
- **The word of the key stays here.** The door says nothing of it until the upset is over, nor which one a surprise is.

To take somebody's place for good, write `real: true` beside them in `crew.yaml` and give Dispatch your own way to be reached. The
kit then leaves their cases, steps and approvals to you, and scores what you do as it would score theirs.
