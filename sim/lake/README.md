# The lake house, simulated

The lake's own files, run on one machine off the lake, on a clock that runs about 20 times faster
([#63](https://github.com/areed145/relay/issues/63)). The [drills](../../drill/README.md) check the loop's logic, each in a
setup of its own. This checks the setup the house runs from, over simulated hours: Home Assistant to Relay to the
historian, Sigint on its own schedule, and every delay as long as the file says.

```bash
python3 sim/lake/sim.py                 # build, start, run, stop: under 2 minutes once the images are built
python3 sim/lake/sim.py --day --rate 80 # a whole day of trouble: about 20 minutes
python3 sim/lake/sim.py --day outages --rate 60   # a day of things going down: under 25 minutes
python3 sim/lake/sim.py --rate 10       # slower, for a machine that can't keep up
python3 sim/lake/sim.py --keep          # leave it running, to look at
python3 sim/lake/sim.py --no-build      # with the images of the last run
```

It needs Docker with Compose 2.24 or newer, and `relay`, `lattice`, `sigint`, `dispatch` and `conn` cloned side by side. Exit 0 when every
step passed. Every piece's log is then in `sim/lake/.run/log.txt`.

**Nothing in it can reach the house or a phone.** Its network has no route off the machine, it publishes no port, and its tokens are made
up for each run. Its containers and volumes are its own (`ops-os-sim`), and each run starts by removing the last one's.

| File | What it is |
|---|---|
| `compose.yaml` | Includes `deploy/docker-compose.hub.yml` and `drill/freezer/compose.yaml` as they are, and adds what stands in for the house |
| `hub.yaml`, `home.yaml` | What changes in those two: no ports, the fast clock, this run's tokens |
| `house.py` | A stand-in Home Assistant: its WebSocket API, its registries, and the phone's notify service |
| `host.py` | The lake server's ports, for the pieces that call each other through them |
| `fastclock.c` | The clock |
| `door.py` | The steps: the front door is left open, pages, is accepted in Conn, has its steps done, and is shut |
| `day.py` | The day: what goes wrong and when, what should come of each, and the check at the end |
| `inside.py` | What `door.py` and `day.py` share: the pieces' addresses, the phone, and waiting |
| `sim.py` | Starts it all, runs the steps, and stops it |

## The day

`--day` lives through a list of faults in place of the one door: `TROUBLE` in `day.py`. Some should ring the phone, some should
only leave a note, and some are near misses that should do nothing, such as a door shut just in time. A person answers two
minutes after a page: accepts it, declines it, or ignores it. They do each step of a case they accepted, choosing the first
option when a step asks what they decided, except the last step, which waits for the alarm to clear. Once, they accept and do nothing more.

The day passes when:

- every alarm rang in time, and rang again only if nobody answered it, when it should
- nothing rang after an accept while the steps were done in time, and it rang once when the first one wasn't
- each answer reached Sigint, as true or false
- every case closed soon after the trouble was over, and not before
- every note came once, without a sound
- no page or case is left that belongs to nothing on the list

Each thing that went wrong is a line with `✗`.

`--day outages` is a second list, `OUTAGES`: an alarm goes on while Home Assistant drops its connection, can't be reached, or
can't send to the phone, while each piece, NATS and the historian lose power in turn, and twice while the whole server does. Each
alarm must still ring and close, late by no more than what was down explains. A repeat may be the first page to arrive.

Both days run each Monday in GitHub's runners (`.github/workflows/sim.yml`), and by hand from its page. The log of every piece is
kept with the run.

## The clock

`fastclock.c` is a small library that each Python piece loads (`LD_PRELOAD`). Reading the time gives simulated time, and a
wait ends when the simulated clock says so, so nothing in a piece or its config changes. What to know:

- **NATS and InfluxDB keep real time.** They are written in Go, which doesn't use the C library's clock. So the simulated
  clock starts a day in the past. It must not pass the present: a piece that asks NATS for what came since a time would miss some.
  It catches up after a little over 24 simulated hours, so a run can't be longer than that.
- **Timeouts shrink too.** Three seconds is 0.15 real seconds at 20 times. On a slow machine, a failure that goes away at
  `--rate 10` is the machine's.
- **NATS waits in real time before it delivers again.** After a page fails, a retry 30 seconds later comes 30 simulated minutes
  later at 60 times. So the outages show that the repeats get through, not how soon a retry does.
- **Nothing NATS does by age is tested**, such as a stream dropping what is older than 30 days.

libfaketime isn't used, because a thread's wait never came back in time under it (0.9.10, Python 3.13), and Sigint's schedule
is one.
