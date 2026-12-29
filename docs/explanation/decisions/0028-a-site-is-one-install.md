# 28. A site is one install, in one of three sizes

Proposed December 2026. Issue: [#683](https://github.com/areed145/relay/issues/683). Nothing here is built.

## Context

Ops OS is eight pieces, and each is built and started on its own. Adam asked for one bundle that every site runs, and what that looks like at several sites and as
a mesh. In the repos today:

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
- **A site grows by changing its size.** From `relay` to `alone` it also takes over its cases, in [the order that page gives](../../how-to/a-site-that-works-alone.md).

### One release

- **A release names one version of everything:** each piece's image by its digest, NATS, the historian and Relay's client. It is published only when every drill passes on
  exactly those versions.
- **Each piece keeps its own version and changelog.** A fix to one is a new release of the bundle with one line changed.
- **Sites pull images, and build nothing.**

### One folder, one secrets file, one command

```text
sites/hewie/
  site.yaml             # as today: what onboard.py sends
  bundle.yaml           # release, size, hub, and what is switched on
  config/               # each piece's own config file: adapters, callers, channels
  setup/ sigint/ ...    # as today
secrets.env             # on the machine only, never in Git
```

| Command | What it does |
|---|---|
| `check` | Says what is wrong with the folder, the secrets and the machine, and changes nothing |
| `up` | Starts what the size needs, waits until each piece is ready, then sends the site's setup |
| `upgrade` | Pulls the new release, copies every store, then replaces the pieces one at a time: Relay and the message kinds first. Stops at the first one that isn't ready |
| `rollback` | Goes back to the release before, with the stores as they were copied |
| `backup` | Copies every store and the messages while they run |

- **Each piece is given only the secrets it uses.** Today everything in `hub.env` goes to every container of that file.
- **The machine keeps running without the command.** It starts Docker Compose and isn't needed afterwards.
- **It lives in Relay's repo, in `deploy/site/`,** beside the drills and `onboard.py`. Relay's Python has no part in it, so Relay's [scope](../scope.md) stays as it is.
- **The gateway of [decision 27](https://github.com/areed145/relay/pull/678) would be one of its switches,** off by default.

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

**Upgrades go to the hub first, then to each site when someone is ready for it.** A site may be one release behind and no more. That needs the
[version rules between pieces](https://github.com/areed145/relay/issues/14), and a drill with a site on the release before. The hub never upgrades a site by itself, because a
bad release would then reach every site at once.

## As a mesh

In a mesh, sites also link to each other, so two of them can go on sharing what they need when the hub is gone ([#88](https://github.com/areed145/relay/issues/88)).
The bundle doesn't need it, and two houses gain nothing from it: between them there is only one link. It starts to pay at three sites, or where neighbors must work together without the center.

**It can't be had by adding links to what runs now.** Tried in December 2026 with NATS 2.12.3, a hub and two sites:

| The two sites are also linked | What happened |
|---|---|
| In the account they use for the hub | NATS found the loop and refused links. One site heard neither of the others |
| In an account of their own, which passes on chosen subjects | It worked, and went on when the hub was stopped. With the hub up, each message came by both ways |

So a mesh would be a second link beside the hub's, for the few subjects that neighbors share, such as alerts and pages, and whoever listens drops what it has already had. The trial used live
messages only: catching up after an outage is still to be tried.

**The harder part is who owns what,** and that stays as in the table above. A neighbor may see and pass on, and doesn't take over: with only a link down, both would work the
same cases. Another site can become the hub, but a person decides it and restores the hub's backup there, since the ids, the on-call list and sign-in live at the hub.

## In steps

Each is useful without the next.

1. **Releases.** A tag and an image for each piece, Relay's client at a fixed version, Dossier in the drills, and a list of versions that passed them.
2. **Sizes `relay` and `alone`, tried at Hewie.** Hewie has only a Relay to replace, and [#648](https://github.com/areed145/relay/issues/648) wants it to work alone. The pad drill then starts from the
   bundle, and cuts the link and rolls back an upgrade.
3. **Size `hub`, at the lake.** Last, because it moves stores that are in use. It leaves one way to run each piece there, and closes [#152](https://github.com/areed145/relay/issues/152).
4. **A mesh,** when there is a third site that needs one.

## What it costs

- **A fix reaches a site only through a release,** after all the drills. An urgent one can name one piece's new version in `bundle.yaml`, and `check` says that this set wasn't tested.
- **A rollback loses what happened since the upgrade.** Stores go back to their copy, and cases, commands and new ids from after it are gone, while other pieces may still
  name them. Messages aren't rolled back, and a piece doesn't hear again what it had already taken. So it is for the first minutes. After that the way out is a new release.
- **Hewie needs more machine.** Under the simulators' load an InfluxDB [took 1.6 GB of memory](../../ops-os/projects.md), more than all of Ops OS did for one house (0.8 GB). A new one also needs a few weeks
  before alarms that learn what is normal work.
- **Eight release workflows to add and keep,** and images to store.
- **One machine for each site.** The bundle doesn't spread a site over several.

## Alternatives

- **One program, or one image, with all eight in it.** One crash or one conflict between libraries would stop everything, and Helm's checks would run beside Seer's calls to a
  model and Dossier's reading of documents. It would save some memory, which isn't short.
- **Kubernetes, k3s for example.** It upgrades and restarts well over many machines. For one machine at a site it is more to run than the eight pieces are.
- **A repo of its own for the bundle.** [#13](https://github.com/areed145/relay/issues/13) planned one, and the drills went into Relay's repo instead. The bundle and the drills that test it are best kept together.
- **Leave it.** The lake runs well today. Each update is then done by hand, piece by piece, and a second site that works alone would double that.
