# 28. A site is one install, in one of three sizes

Proposed December 2026, accepted January 2027 with a wizard, a switch for a mesh, and sites that fetch a release themselves. Issue: [#683](https://github.com/areed145/relay/issues/683).
Releases are built ([#733](https://github.com/areed145/relay/issues/733)). So is the wizard for a feeder ([#734](https://github.com/areed145/relay/issues/734), [how](../../how-to/install-a-site.md)). It installs a site that works alone ([#797](https://github.com/areed145/relay/issues/797)) and a hub ([#735](https://github.com/areed145/relay/issues/735)) too. `backup` and `restore` are [a tool of their own](../../how-to/rebuild-from-a-backup.md). So are `upgrade` and `rollback` ([#824](https://github.com/areed145/relay/issues/824), [how](../../how-to/install-a-site.md#to-a-new-release-and-back)). They keep a copy of the stores on the machine and not a backup, which would need its key at each upgrade. The mesh isn't built yet.
A site can also [join from Conn](0041-a-site-joins-with-a-code.md), with nothing to run at the hub.

## Context

Ops OS is eight pieces, and each is built and started on its own. Adam asked for one bundle that every site runs, and what that looks like at several sites and as
a mesh. In the repos in December 2026:

| | Today |
|---|---|
| Deploy files | Relay, Lattice, Dispatch, Conn and Dossier each have their own. Helm and Seer have none, and Sigint's is for trying it out |
| All of it at the lake | A second compose file, the freezer drill's, runs some of the same pieces on the same ports ([#152](https://github.com/areed145/relay/issues/152)) |
| Releases | None. No repo has a tag or publishes an image, though the [conventions](../../conventions.md#versioning-and-releases) say how. Each site builds from a checkout |
| Relay's client | Sigint, Dispatch, Helm, Seer and Dossier take it from GitHub's `main`, so the same commit built twice can differ |
| Tested together | The drills run every night on each piece's `main`, without Dossier. Nothing records which versions passed |
| A site's setup | One folder, which [`onboard.py`](../../how-to/onboard-a-site.md) sends to every piece. Each piece's own config file and secrets are apart from it |

## Decision

**The pieces stay eight programs with their own repos. A site gets them as one install, called the site bundle, at one release.**

### Three sizes

| Size | Runs | For |
|---|---|---|
| `relay` | NATS and Relay | A site whose problems can wait for the link. It loses no messages, and nobody there is told of a problem until the link is back |
| `alone` | Adds Sigint, Dispatch and a historian | A site that [works its own cases](0017-a-site-owns-its-cases.md) and pages its people while cut off, such as Hewie or a well pad |
| `hub` | Adds Lattice, Helm, Conn and Seer | The lake, or an operations center. Dossier is an option |

- **The historian isn't optional at `alone`.** Without readings on the site, Sigint is blind as soon as the link drops. An address of one the site already has will do.
- **Cut off, a site of size `alone` has no Conn and no Helm.** People answer on Dispatch's own console there, and equipment is worked by hand or by its own controls.
  Either piece can be added.
- **A site that only sends its data is a *feeder*:** the word the wizard uses for size `relay`.
- **A site grows by changing its size.** From `relay` to `alone` it also takes over its cases, in [the order that page gives](../../how-to/a-site-that-works-alone.md).

### One release

- **A release names one version of everything:** each piece's image by its digest, NATS, the historian and Relay's client. It is published only when every drill passes on
  those commits, and each image gets the libraries that the drills ran with.
- **Each piece keeps its own version and changelog.** A fix to one is a new release of the bundle with one line changed.
- **One workflow in Relay's repo makes it,** for all nine, and a release is named by its day: `2027.01.05` ([how](../../how-to/make-a-release.md)). A release workflow in each repo was the
  plan until now. It would take eight tags to fix one thing, and publish images that no drill had seen.
- **Sites pull images, and build nothing.**

### One folder, one secrets file, one command

```text
sites/hewie/
  site.yaml             # as today: what onboard.py sends
  bundle.yaml           # release, size, hub, and what is switched on
  config/               # each piece's own config file: adapters, callers, channels
  setup/ sigint/ ...    # as today
~/.ops-os/hewie/         # on the machine only: secrets.env, and what is made from the bundle
```

| Command | What it does |
|---|---|
| `check` | Says what is wrong with the folder, the secrets and the machine, and changes nothing |
| `up` | Starts what the size needs, waits until each piece is ready, then sends the site's setup |
| `upgrade` | Pulls the new release, copies every store, then replaces the pieces one at a time: Relay and the message kinds first. Stops at the first one that isn't ready |
| `rollback` | Goes back to the release before, with the stores as they were copied |
| `backup` | Copies every store and the messages while they run |
| `restore` | Rebuilds the site on an empty machine from a backup, at the release it was made with ([#744](https://github.com/areed145/relay/issues/744)) |

- **Each piece is given only the secrets it uses.** Today everything in `hub.env` goes to every container of that file.
- **The machine keeps running without the command.** It starts Docker Compose and isn't needed afterwards.
- **It lives in Relay's repo, in `deploy/site/`,** beside the drills and `onboard.py`. Relay's Python has no part in it, so Relay's [scope](../scope.md) stays as it is.
- **The gateway of [decision 27](0027-events-on-nats-requests-over-http.md) would be one of its switches,** off by default.

### A wizard picks

It asks what the site is for, and writes `bundle.yaml`. A person can read and change that file, and running the wizard again starts from it.

| It asks | That turns on |
|---|---|
| Does this site send its data, work alone when cut off, or is it the hub? | The size |
| What does it read from? | Relay's bridges: Home Assistant, MQTT, OPC UA and the others |
| `alone`: is there a historian already? | Its address, or one in the bundle |
| `alone`: must equipment be commanded from here while cut off? | The site's own Helm |
| `alone`: does someone here need the one screen while cut off? | The site's own Conn |
| `alone`: which neighbors must it keep sharing with if the hub is gone? | [A direct link to each](#as-a-mesh) |
| `hub`: how do people sign in? | Nothing for a word each. Badge for passkeys, with a Pocket ID of its own or the site's |
| `hub`: documents to read, a model for answers? | Dossier, and Seer's provider |
| `hub`: dashboards of its own? | Trends, which is Grafana with the site's view files ([#729](https://github.com/areed145/relay/issues/729)) |

It shows what will run and why, what the machine is short of and which secrets are missing, before it changes anything. It asks for a secret on the machine, and never
writes one in the site's folder. It also joins the site to the hub, which takes one command at the hub.

### What the bundle doesn't merge

- **No shared database server.** Each piece keeps a SQLite file of its own. Lattice and Sigint can't use Postgres, and a shared server would be one more thing that
  stops all of them. `backup` gives what a shared one was wanted for: one copy of everything.
- **No sign-in at the front door.** Each owner goes on checking who is asking ([decision 6](0006-who-is-asking.md)).

## Several sites

```mermaid
flowchart TB
  HUB[Lake<br/>size hub]
  H[Hewie<br/>size alone] -- link out --> HUB
  P[A well pad<br/>size alone] -- link out --> HUB
  S[A shed<br/>size relay] -- link out --> HUB
```

Every site has its own folder and links out to the hub, so it opens no port. Each thing has one owner:

| | Owner | While the link is down |
|---|---|---|
| Messages | The site that says them | Kept at the site, and copied to the hub afterwards |
| Readings | The site's historian at `alone`, and the hub's has every site's | Alarms go on at `alone`, and wait at `relay` |
| Cases | The site's Dispatch at `alone`, else the hub's | Worked at the site. The hub shows its last copy and takes no answers |
| Commands | One Helm for each piece of equipment, the hub's by default | The hub's can't reach the equipment, so nothing is commanded unless the site has its own Helm |
| Ids of things | The hub's Lattice | The site uses the last ones it heard |
| Who is on call | The hub's Dispatch | The site uses the last it heard |

**Upgrades go to the hub first. Then each site fetches the release itself, one at a time.** Nothing reaches in to a site. A site can be held where it is, and Conn shows what each runs. A site may be one release behind and no more. That needs the
[version rules between pieces](https://github.com/areed145/relay/issues/14), and a drill with a site on the release before. One at a time, and only
after the hub runs it well, because a bad release would otherwise reach every site at once.

## As a mesh

In a mesh, sites also link to each other, so two of them can go on sharing what they need when the hub is gone ([#88](https://github.com/areed145/relay/issues/88)).
It is a switch on a site of size `alone`, off by default, and not a fourth size. Two houses gain nothing from it: between them there is only one link. It starts to pay at three sites, or where neighbors must work together without the center.

**It can't be had by adding links to what runs now.** Tried in December 2026 with NATS 2.12.3, a hub and two sites:

| The two sites are also linked | What happened |
|---|---|
| In the account they use for the hub | NATS found the loop and refused links. One site heard neither of the others |
| In an account of their own, which passes on chosen subjects | It worked, and went on when the hub was stopped. With the hub up, each message came by both ways |

**What is built is smaller than that** ([#88](https://github.com/areed145/relay/issues/88), January 2027). What a site needs of a neighbor while the hub is gone is that somebody is
told. So the link between two sites carries one request and its answer: *send this page, I can't*. It is in an account of its own at both ends, so neither site's file has to be trusted with the
other's messages, and NATS sees no loop.

- **The site asks, only after its own ways failed.** If the neighbor listened for pages and decided by itself, a phone could ring twice, or not at all.
- **The neighbor sends it by the ways it has for that person,** and never passes it on. So no site's list of phones crosses the link.
- **Copies of a neighbor's alarms were tried too** and worked, with catching up after an outage, which took about 40 seconds. They aren't built: no piece would read them, and the
  hub has them all once it is back. They would be a stream at each site that copies chosen subjects from the other's.

**The harder part is who owns what,** and that stays as in the table above. A neighbor may see and pass on, and doesn't take over: with only a link down, both would work the
same cases. Another site can become the hub, but a person decides it and restores the hub's backup there, since the ids, the on-call list and sign-in live at the hub.

## In steps

Each is useful without the next.

1. **Releases** ([#733](https://github.com/areed145/relay/issues/733)). An image of each piece, Relay's client at a fixed commit, Dossier tested with the rest, and a list of versions that passed the drills.
2. **The wizard, for a feeder** ([#734](https://github.com/areed145/relay/issues/734)), on a throwaway machine joined to a test hub.
3. **Sizes `alone` and `hub`** ([#735](https://github.com/areed145/relay/issues/735)). The pad drill starts from the bundle, and cuts the link and rolls back an upgrade. The lake is last, because it moves stores that are in
   use. It leaves one way to run each piece there, and closes [#152](https://github.com/areed145/relay/issues/152). Hewie ([#648](https://github.com/areed145/relay/issues/648)) and the lake change only with Adam's yes.
4. **Sites follow releases, and Conn shows them** ([#736](https://github.com/areed145/relay/issues/736)). This can come any time after the first.
5. **The mesh switch** ([#88](https://github.com/areed145/relay/issues/88)), tried with two sites that work alone and no hub. Built: `neighbors` in the bundle, and `add-neighbor`.

## What it costs

- **A fix reaches a site only through a release,** after all the drills. An urgent one can name one piece's new version in `bundle.yaml`, and `check` says that this set wasn't tested.
- **A rollback loses what happened since the upgrade.** Stores go back to their copy, and cases, commands and new ids from after it are gone, while other pieces may still
  name them. Messages aren't rolled back, and a piece doesn't hear again what it had already taken. So it is for the first minutes. After that the way out is a new release.
- **Hewie needs more machine.** Under the simulators' load an InfluxDB [took 1.6 GB of memory](../../ops-os/projects.md), more than all of Ops OS did for one house (0.8 GB). A new one also needs a few weeks
  before alarms that learn what is normal work.
- **Images to store,** eight for each release.
- **One machine for each site.** The bundle doesn't spread a site over several.

## Alternatives

- **One program, or one image, with all eight in it.** One crash or one conflict between libraries would stop everything, and Helm's checks would run beside Seer's calls to a
  model and Dossier's reading of documents. It would save some memory, which isn't short.
- **Kubernetes, k3s for example.** It upgrades and restarts well over many machines. For one machine at a site it is more to run than the eight pieces are.
- **A repo of its own for the bundle.** [#13](https://github.com/areed145/relay/issues/13) planned one, and the drills went into Relay's repo instead. The bundle and the drills that test it are best kept together.
- **Leave it.** The lake runs well today. Each update is then done by hand, piece by piece, and a second site that works alone would double that.
