# Install a site

A wizard installs Ops OS at a site as one thing: it asks what the site is for, shows what it will do, and does it after a yes. It installs two sizes of site so far. A hub is
planned ([#735](https://github.com/areed145/relay/issues/735)). Why it is one install is in
[decision 28](../explanation/decisions/0028-a-site-is-one-install.md).

| Size | Runs | While its link to the hub is down |
|---|---|---|
| `relay`, a **feeder** | NATS and Relay | It keeps 14 days of messages, so nothing is lost. No alarm goes off and nobody is paged from there |
| `alone`, a site that **works alone** | Also Sigint, Dispatch, and InfluxDB unless the site has one | It goes on finding problems, opening cases and paging its people. The hub has all of it once the link is back |

## Before you start

- A machine at the site with [Docker](https://docs.docker.com/engine/install/), [uv](https://docs.astral.sh/uv/) and about 11 GB of free disk. It opens no port to the internet. Its clock has to be right:
  a new machine in the place of an old one is heard only if its clock isn't behind what the old one's said. A site that works alone needs 4 GB of memory too.
- A hub that it can reach, with a key for each site's link and NATS 2.14.10 or later ([Security](security.md#a-key-for-each-sites-link)).
- A [release](make-a-release.md). If its run warned that a site has to sign in to fetch the images, run `docker login ghcr.io` first.

## At the site

```bash
git clone https://github.com/areed145/relay && cd relay
uv run deploy/site/ops_os.py setup sites/shed
```

| It asks | For |
|---|---|
| What the site is for | Which pieces run there |
| Its name, the hub's name and address | The site's place in every message, and its link |
| The project | The site's namespace in Lattice |
| What it reads from | Home Assistant, Zigbee2MQTT, a control system over OPC UA, or weather warnings. Each has a question or two of its own |
| The address of the hub's Lattice | Putting the ids of things on messages, and telling Sigint what there is to watch. A feeder can do without |

A site that works alone is asked four more:

| It asks | For |
|---|---|
| Where readings are kept | An InfluxDB of its own, or the address, organization and bucket of one that is there |
| How people are paged from there | Home Assistant's app, or [ntfy](page-people.md). It has to work without the hub |
| Who, and their phones | The people that the site's setup puts on call |
| The time zone | When shifts change, and the times in pages |

It reads from Home Assistant or a control system at least, since only their readings are kept for Sigint.

Then it shows what will run, what is missing on the machine, and which secrets it will ask for. Until you type `yes` it has changed nothing.

At the end it prints one line for the hub.

## At the hub

Run that line in Relay's repo there. It has the public halves of the site's two keys, which are no secret:

```bash
uv run deploy/site/ops_os.py add-site shed --key U... --readings-key U... --domains ha,z2m
```

It adds the site to the hub's NATS file and to `topology.sites` in its Relay config, after a yes. The site can then speak for itself and for no other. NATS and Relay
there start again, which takes some seconds: whoever is connected comes back by itself. If either doesn't start on the change, both files go back to what they were, and it says so.

The command finds the two files by the hub's compose file, `deploy/docker-compose.hub.yml` with `deploy/hub.env`. For others, name them with `--compose` (more than once if there are
several) and `--env-file`. If a file is in Git, it reminds you to commit it.

For a site that works alone the line ends in `--works-alone`. The hub's pager is then given only the pages of the hub's own Dispatch, or the site's would arrive twice. The command also
says what to add to the config of the hub's Dispatch, which it doesn't know the place of.

If the hub doesn't carry one of the site's domains, the command says so and stops: add it to `topology.domains` with how long to keep it, and run it again.

## What a site that works alone watches

Its alarms, the steps of its cases and who is on call are in [the site's folder](onboard-a-site.md), beside `bundle.yaml`, as for any site. `up` sends the `dispatch` and `sigint` parts to
the site's own pieces, each time. Until there is a `site.yaml`, no alarm goes off there, and `up` and `check` say so.

The other parts are the hub's. Send them there, and first, since Sigint asks Lattice for the things it watches:

```bash
relay/.venv/bin/python relay/tools/onboard.py sites/shed --only lattice        # with LATTICE_URL, and seer or helm if the folder has them
```

While the site is cut off, people answer on Dispatch's own page, `http://<this machine>:8100`. It asks for `DISPATCH_TOKEN`, which is in `secrets.env`.

**To turn a feeder into one,** run `setup` again and choose the second size. It keeps its keys and its messages. Do the hub's part right after, because both work the site's alarms until then.
If the hub already worked them, [turn it over](a-site-that-works-alone.md#4-turn-it-over) says what to take away there.

**To go back,** the hub has to take over first: [the steps](a-site-that-works-alone.md#go-back). Until they are done and its `dispatch.yaml` is taken away, `setup` and `up` refuse the smaller size.

## What is where

| | In it |
|---|---|
| `sites/shed/bundle.yaml` | What the site is. Change it by hand or with the wizard, and keep it in Git if you like |
| `sites/shed/kinds/` | Message kinds of the site's own, if it has any |
| `sites/shed/site.yaml` and what it names | What is watched and who does what, at a site that works alone |
| `~/.ops-os/shed/secrets.env` | The site's secrets, which only its owner can read. They are nowhere else, and there is no copy |
| `~/.ops-os/shed/at-the-hub` | The line for the hub, as it was printed last. `check` names it, since only you know whether it was run |
| `~/.ops-os/shed/`, the rest | The files that Docker runs on, made from the bundle. A change there is lost the next time |

```yaml
# sites/shed/bundle.yaml
site: shed
size: relay                # a feeder
hub: {site: lake, address: lake-nuc}
project: home
reads:
  homeassistant: {address: "homeassistant.local:8123"}
  zigbee2mqtt: {topic: zigbee2mqtt}
store: 10GB                # the most that messages may take
release: 2027.01.05
```

A site that works alone has these too:

```yaml
size: alone
lattice: http://lake-nuc:8095
historian: own             # or {url: "http://influx:8086", org: home, bucket: readings}
pager: {ntfy: "https://ntfy.sh"}       # or {homeassistant: "homeassistant.local:8123"}
people: {jo: a-topic-nobody-can-guess} # with Home Assistant: the phone's service, such as mobile_app_jos_phone
timezone: America/Chicago
```

`images: {relay: ...}` runs another image of a piece in place of the release's. `check` then says that this set wasn't tested.

## Afterwards

| To | Do |
|---|---|
| See what is wrong, and whether it is linked | `uv run deploy/site/ops_os.py check sites/shed` |
| Change something | Edit `bundle.yaml`, and `uv run deploy/site/ops_os.py up sites/shed`. Or run `setup` again, which starts from what you said before. If the site now reads something new, run the hub's line again too, with the new `--domains` |
| Let Zigbee2MQTT in | Its server is `mqtt://<this machine>:1883`, its user `devices`, and its password is `DEVICES_PASSWORD` in `secrets.env` |
| Give it a token for ntfy, if the server asks for one | `NTFY_TOKEN='...'` in `secrets.env`, then `up` |
| Give it another token for an InfluxDB of yours | `HISTORIAN_TOKEN='...'` in `secrets.env`, then `up` |
| Give it a token for Lattice, if Lattice protects its reads | `LATTICE_TOKEN='...'` in `secrets.env`, then `up` |
| Replace the keys, when somebody else may have them | Take the two `HUB_..._SEED` lines out of `secrets.env`, run `up`, and run the hub's line that it prints, with `--replace` |
| Put the site on a new machine | Run `setup` there with the same `bundle.yaml`, and the hub's line with `--replace`: it shuts out the old machine. What the hub had copied from the old one stays. What it hadn't is lost |
| Stop it | `docker compose -p ops-os-shed stop`. It starts again with the machine unless it is stopped |

Ports 4222, 8096 and 8000 answer only on the machine itself. Port 8100 is open to the local network at a site that works alone. Port 1883 is open to the local network, and only if Zigbee2MQTT was chosen.

## Try it first

`deploy/site/trial.py` installs a feeder with the wizard beside a test hub, joins them, cuts the link and compares what arrived. It needs Docker and the ports above, so run it on a machine
where no site runs. GitHub does it for each change to these files.

```bash
docker build -t relay:trial . && uv run --with pyyaml --with nkeys deploy/site/trial.py --relay relay:trial
```

Without `--relay` it installs the newest release, which CI does every Monday.

`deploy/site/trial_alone.py` turns a feeder into a site that works alone, stops the hub, and has a pump's pressure fall. It checks for one case, one page, and the same case at the hub
afterwards. It needs the images of Sigint, Dispatch and Lattice as well.
