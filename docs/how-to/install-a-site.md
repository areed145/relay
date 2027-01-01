# Install a site

A wizard installs Ops OS at a site as one thing: it asks what the site is for, shows what it will do, and does it after a yes. So far it installs a **feeder**, a site that
sends its data to a hub. A site that works alone and a hub are planned ([#735](https://github.com/areed145/relay/issues/735)). Why it is one install is in
[decision 28](../explanation/decisions/0028-a-site-is-one-install.md).

A feeder runs NATS and Relay. It keeps 14 days of messages, so a link that drops loses nothing. No alarm goes off and nobody is paged from there while the link is down.

## Before you start

- A machine at the site with [Docker](https://docs.docker.com/engine/install/), [uv](https://docs.astral.sh/uv/) and about 11 GB of free disk. It opens no port to the internet. Its clock has to be right:
  a new machine in the place of an old one is heard only if its clock isn't behind what the old one's said.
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
| The address of the hub's Lattice, or none | Putting the ids of things on messages |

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

If the hub doesn't carry one of the site's domains, the command says so and stops: add it to `topology.domains` with how long to keep it, and run it again.

## What is where

| | In it |
|---|---|
| `sites/shed/bundle.yaml` | What the site is. Change it by hand or with the wizard, and keep it in Git if you like |
| `sites/shed/kinds/` | Message kinds of the site's own, if it has any |
| `~/.ops-os/shed/secrets.env` | The site's secrets, which only its owner can read. They are nowhere else, and there is no copy |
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

`images: {relay: ...}` runs another image of Relay or NATS in place of the release's. `check` then says that this set wasn't tested.

## Afterwards

| To | Do |
|---|---|
| See what is wrong, and whether it is linked | `uv run deploy/site/ops_os.py check sites/shed` |
| Change something | Edit `bundle.yaml`, and `uv run deploy/site/ops_os.py up sites/shed`. Or run `setup` again, which starts from what you said before. If the site now reads something new, run the hub's line again too, with the new `--domains` |
| Let Zigbee2MQTT in | Its server is `mqtt://<this machine>:1883`, its user `devices`, and its password is `DEVICES_PASSWORD` in `secrets.env` |
| Give it a token for Lattice, if Lattice protects its reads | `LATTICE_TOKEN='...'` in `secrets.env`, then `up` |
| Replace the keys, when somebody else may have them | Take the two `HUB_..._SEED` lines out of `secrets.env`, run `up`, and run the hub's line that it prints, with `--replace` |
| Put the site on a new machine | Run `setup` there with the same `bundle.yaml`, and the hub's line with `--replace`: it shuts out the old machine. What the hub had copied from the old one stays. What it hadn't is lost |
| Stop it | `docker compose -p ops-os-shed stop`. It starts again with the machine unless it is stopped |

Ports 4222 and 8096 answer only on the machine itself. Port 1883 is open to the local network, and only if Zigbee2MQTT was chosen.

## Try it first

`deploy/site/trial.py` installs a feeder with the wizard beside a test hub, joins them, cuts the link and compares what arrived. It needs Docker and the ports above, so run it on a machine
where no site runs. GitHub does it for each change to these files.

```bash
docker build -t relay:trial . && uv run --with pyyaml --with nkeys deploy/site/trial.py --relay relay:trial
```
