# Rebuild from a backup

One command backs up every piece of Ops OS on a machine, and one puts it all back on an empty machine. A made-up hub with open cases, a shelved alarm, changed alarms and a
waiting command was back in **1 minute 8 seconds** (January 2027, 36 MB of stores, images already there). A real one takes longer: in a trial
with 5.7 GB of stores, the pieces stood still for 48 seconds, and it was back in 16 minutes, most of that for its images. [Decision 38](../explanation/decisions/0038-a-backup-is-one-moment-of-every-piece.md) says why it works this way.

Both need Docker with Compose, [uv](https://docs.astral.sh/uv/), a checkout of Relay, and an account that may use Docker and read the files that the containers use. At most sites that is root.

## Back up every night

Make the key once. It has two halves:

```bash
uv run deploy/site/backup.py key
```

- **The machine's half** is in `~/.ops-os/backup.key`. It makes backups, and can't read them.
- **Your half** is on the screen, once. Keep it in a password manager, and not on this machine. Without it, nobody can read a backup.

Then make one. Name every Compose project that belongs to Ops OS, which `docker compose ls` lists, and a folder on another machine's disk:

```bash
uv run deploy/site/backup.py make --project ops-os --to /mnt/nas/ops-os --keep 14
```

The pieces stand still while their stores are copied, and it says for how long. After five minutes they go on, whatever became of the copy, and that backup isn't kept. What others
send meanwhile is kept for them by NATS or asked for again. The file is called after the machine and the first project, so several machines can use one folder.

It refuses to make a backup that would lack something, and says what to do:

- a service without a container, or a volume that no container uses. `--leave <name>` says that it may be missing.
- a container that runs with another command, volumes or ports than its files say now. Make it again the way you start it, then back up.
- a Compose file that takes a path from the shell, such as `env_file: ${CONFIGS}/nats.env`, when that variable isn't set. Put it in front of the command, in the crontab too:
  `CONFIGS=/root/configs uv run deploy/site/backup.py make ...`.

If you start the pieces with a script of your own, or an updater does, add each with `--also <path>`. Without them the rebuilt machine runs, but you can't start or update it the usual way.

To do it each night, put it in root's `crontab -e`, with the paths of your machine and a way to hear that it failed, such as a topic in ntfy that your phone listens to:

```text
30 3 * * * cd /root/relay && /root/.local/bin/uv run deploy/site/backup.py make --project ops-os --to /mnt/nas/ops-os --keep 14 >> /root/.ops-os/backup.log 2>&1 || curl -s -d "Ops OS has no backup of tonight" https://ntfy.example.com/house
```

If something on the machine makes the containers again by itself, such as an updater, pick a minute at which it doesn't. A backup that meets it fails, and doesn't go wrong quietly.

| In the backup | Not in it |
|---|---|
| Every named volume of those projects: NATS's messages, each piece's store, and readings | What another system holds, such as Home Assistant or a historian elsewhere |
| Each Compose file, every environment file, and every mounted file or folder, secrets too. What came from a shell is taken from the container | The checkout of a repo, and files that a Compose file takes in with `include` or `extends`. What those say is in it |
| Which image each container ran, and beside it, in `.images.tar`, those that no registry has | Docker, and what the machine itself is set to do, such as its timers and proxy |

- `--also <path>` adds a file or folder. `--leave` leaves out a mounted one, or a volume by the name in `docker volume ls`, such as that of a historian that is backed up some other way. The rebuild says what was left out.
- `--work <folder>` writes the backup on this machine's own disk first. Use it when the other disk is slow, since the pieces stand still for a shorter time.
- `--all-images` puts every image beside it, for a site without internet. `--no-images` puts none there.

!!! warning "The `.images.tar` beside a backup isn't encrypted"

    It has the code of the pieces you built yourself, and no settings or secrets, unless you built those into an image.

## See what there is

```bash
uv run deploy/site/backup.py look /mnt/nas/ops-os/ops-os-20270131T093000Z.backup
```

It says when the backup was made, on which machine, of what, and with which images. That much can be read without a key.

## Put it back

1. **Make sure that the old machine is off, or its containers are.** Two hubs at once both page people and both answer the other sites.
2. Get an empty machine with Docker, and give it the old one's address, or its name in your DNS, so that the other sites find it.
3. Put the newest backup on it, with its `.images.tar` if there is one, and a checkout of Relay **in a folder of its own**, such as
   `/root/rebuild/relay`. Where the old machine had its checkout, the backup puts back the files that the containers use.
4. Run this. It asks for your half of the key, when the old machine stopped, and who you are in Helm:

    ```bash
    uv run deploy/site/backup.py restore ops-os-20270131T093000Z.backup
    ```

It reads the whole backup before it changes anything, so a damaged one, or the wrong key, stops it there. It also stops if the machine already has one of the projects, volumes or
files, and never writes over them. Then it puts every store back, and starts each piece with the image it was backed up with.

If it stops halfway, it has started nothing, and says what to take away before you begin again. If Helm can't hold its commands or Dispatch can't keep its pages back, such as from a
backup of an older one, that piece isn't started, and it says how to start it all the same.

## Check by hand afterwards

It ends with what you need for this: how old the backup is, the commands that were waiting, and the cases that were open.

- **Helm runs nothing.** One hold stops every command. Look at the equipment, since Helm doesn't know what ran after the backup. Then lift the hold. Nothing runs by
  itself: a command that was waiting still needs its approval.
- **Cases are as old as the backup.** For an hour, Dispatch pages nobody about what began before the old machine stopped, since they may have answered it. Close what is done before
  then. What began later pages at once.
- **Look for sites that are still quiet.** One that hasn't found the new machine has a case "went quiet", which also waits the hour. Until it is back, its alarms reach nobody.
- **What people did after the backup is gone**: cases they closed, alarms they shelved or changed, approvals. Go through it with whoever was on duty.
- **Other sites send again what the hub missed**, for as long as they keep their messages.
- **The machine itself**: its timers, its proxy and certificates, and the nightly backup.

The Compose file that each project now runs from is in `~/.ops-os/rebuilt/`, with its secrets filled in and its images fixed. Your own files are in their old places too, but
a folder that was a checkout is no longer one. Once all is well, get the checkouts again, start the projects from them the way you did before, and delete that copy. An updater that
follows a checkout needs this before it runs.

## Try it first

`deploy/site/trial_rebuild.py` makes a hub and a house, backs the hub up, destroys it, puts it back, and checks all of the above. CI does it every Monday and when this changes. It
needs Docker and an image of each piece it names:

```bash
uv run --with pyyaml --with pynacl --with nkeys deploy/site/trial_rebuild.py --relay relay:trial --sigint sigint:trial --dispatch dispatch:trial --lattice lattice:trial --helm helm:trial
```

`deploy/site/trial_backup.py --relay relay:trial` tries what goes wrong: a copy that hangs, a tool that is killed, a piece that is missing, and a Helm that can't hold its commands.

Then try it with a backup of your own, on a spare machine that **can't reach** your equipment, your phones or the other sites. A rebuilt hub is a real one: it pages people.
