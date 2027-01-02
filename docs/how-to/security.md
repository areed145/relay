# Security

## Accounts and sites

Each deployment is a NATS account (`HOME` at home). At work, each operations center or team is its own account,
joined by explicit exports and imports. Inside an account, every site has its own credentials.

The shipped configs give three kinds of user:

| User | Can publish | Can subscribe | For |
|---|---|---|---|
| `relay` | Anything | Anything | Relay itself: streams, guard, bridges, console |
| `lake`, `hewie` | Only `*.<site>.*.*`, requests, its own dead letters, the JetStream API | Anything | Services at that site |
| A site's link, such as Hewie's | Only `*.<site>.*.*`, its dead letters, what the hub needs to copy its streams, and one question to the hub's Relay | Only the hub's requests to copy, that the hub is there, and answers to itself | The other house's leaf node |

A service's limits are kept by the NATS server it connects to, and the link's by the hub. So a leaf node's machine can say what it likes at its own
site, and nothing for another.

A message's site can be trusted, because three things agree on it:

1. The hub's NATS takes from a link only that site's subjects.
2. Relay takes a message only when its `source.site` is the site in its subject.
3. Relay takes a stored copy only when it came from that site's own stream. NATS writes on each copy where it is from.

A message that fails 2 or 3 is set aside with the dead letters. The service name is only what the publisher says; per-service users can narrow it further when needed.
The other pieces read messages with Relay's client, so 2 and 3 hold in each once it is updated.

## A key for each site's link

Each site links in to the hub with a key of its own (an NKEY). The site keeps the secret half in `leaf.env` and never sends it: it signs what the hub gives it. The
hub has the public half, which is no secret, and checks it itself, so nothing else has to be running. Of the hub, the leaf knows only the address: at home, Tailscale
vouches for the machine behind it.

Each site's link is also in a NATS account of its own, which walls it off from everything else at the hub. This is all that crosses:

| From the site to the hub | From the hub to the site |
|---|---|
| Messages and dead letters under the site's own name | That the hub is there (its heartbeat) |
| Its stored messages, which the hub copies, also after the link was down | Who chose to be reached how, when the site asks |
| Its pieces' answers to requests | Requests to the site's own pieces |

Whatever else is sent over the link goes nowhere, whether as another site or to delete what the hub stores.

**What a copied key can do.** The secret half is in `leaf.env` at the site and nowhere else. Somebody who copied it can say things as that site, which is what the key is for: false messages, and false answers
to what the hub asks of it. They can also keep the hub from copying what that site really says; the site itself keeps it. And they hear what
the hub asks of the site. They don't hear the site's own messages, can't send it a command, and can't read or delete what it stores: the hub has limits
on the key for that, in `hub.sitekeys.conf` and `hub.twolinks.conf`. They reach no other site. [Replace the key](#a-key-for-each-sites-link) when it may be known, and compare the site's newest
messages at both ends afterwards.

NATS doesn't look at the name on a stored message that it copies. So Relay does: it takes a message only from the site that it names. In a consumer the others go to the
dead letters, and elsewhere they are left out and logged. A program that reads the hub's streams without Relay's client has to check that itself, by `Nats-Stream-Source`.

The hub needs NATS 2.14.10 or later, or 2.15.3 of the 2.15 versions. An older one leaves some of the limits to the machine at the other end. `relay check` at the hub says
when NATS is too old. The site's own can be older.

| | At the hub, `hub.env` | At the site, `leaf.env` |
|---|---|---|
| Which file NATS runs on | `HUB_CONF=hub.sitekeys.conf` | `LEAF_CONF=leaf.sitekeys.conf` |
| Which NATS | `NATS_TAG=2.14.11-alpine` | The same, or without the line the 2.12 it had |
| The key | `HEWIE_LINK_KEY`, the public half | `HUB_LINK_SEED`, the secret half |
| The hub's address | | `HUB_LEAF_URL=nats-leaf://<hub>:7422`, with no password in it |

New set-ups use the files for [two links](#a-second-link-for-readings), which take one more key and are otherwise the same.

Without these lines NATS runs as it did before, on `hub.conf` and `leaf.conf`: every site has the same password, `LEAF_NATS_PASSWORD`, and whoever has it can publish as any
site. To change to keys, first update Relay, at the site and then at the hub. An older one at the site doesn't hear over such a link that the hub is there, and an older one at the
hub copies nothing over it. At each:

```bash
git pull
docker compose -f docker-compose.leaf.yml --env-file leaf.env up -d --no-deps --build relay    # at the hub: docker-compose.hub.yml and hub.env
```

Then:

1. At the site, make the key. It goes into `leaf.env`, and only the public half is shown. Nothing changes yet:

    ```bash
    cd deploy
    docker compose -f docker-compose.leaf.yml --env-file leaf.env run --rm --no-deps --user 0 -v "$PWD:/deploy" relay \
      python /deploy/nats/link_key.py /deploy/leaf.env
    ```

2. At the hub, put that in `hub.env` as `HEWIE_LINK_KEY`, with the hub's other lines of the table. Then:

    ```bash
    docker compose -f docker-compose.hub.yml --env-file hub.env up -d --no-deps nats
    ```

    The site's link is down from here to the end of step 3. Its messages wait there, for as long as its `site_buffer` holds.

3. At the site, put its other lines of the table in `leaf.env`, and run
   `docker compose -f docker-compose.leaf.yml --env-file leaf.env up -d --no-deps nats`.
4. At the hub, `relay streams --status` shows the site's lag at 0. That can take a minute, since NATS first waits for an answer to what it asked before the link was back.

To go back, take the lines out of both files (at the site, put the password back in `HUB_LEAF_URL`), and run both `up` commands again. The older NATS reads what
the newer one stored.

**Replace a key** that may be known: step 1 with `--replace` at the end, its answer in `HEWIE_LINK_KEY`, and both `up` commands. **Revoke one** by putting a new key's
public half there and giving its secret half to nobody. Either way, no other site's key changes.

**Add a site:** with [two links](#a-second-link-for-readings), one command does it ([Install a site](install-a-site.md#at-the-hub)). By hand, in `nats/hub.sitekeys.conf`, copy the account `HEWIE`, and what `HOME` exports to it and imports from it, with the new site's name in place of `hewie` and
`HEWIE`, and a key of its own. The limits on the key name the site too.

What the limits leave out: a leaf's `topology.from_hub` (decisions made at the hub, copied to the site) doesn't cross a link with a key, because asking for that copy would
take more than speaking for itself. The simulators' machine links in to the houses' account with a password, and may speak only for its two sites
([Run the simulators](run-the-simulators.md)).

## A link between neighbors

Two sites that work alone can [send each other's pages](install-a-site.md#neighbors). The site that asks links in to its neighbor with a key made for that alone. The link is in an account of its own
at both ends, which passes one request, `rpc.relay.<neighbor>.page.send`, and its answer. So whoever has the key can page the people of that neighbor, and can read, say or
command nothing else there. The neighbor can send nothing into the site. `add-neighbor <site> --remove` at the neighbor shuts the key out.

## A second link for readings

After an outage the hub copies what a site stored meanwhile. NATS sends what is on a link in turn, so on a slow line with one link a new alarm waits behind the
readings that were already sent, for seconds or minutes. With a second link, those readings cross on their own. In the test, 40,000 readings catch up and each new alarm
reaches the hub in less than 2 seconds.

The hub copies the domains in `topology.readings` this way: at home, `ha` and `z2m`. New readings are heard live at once, as alarms are. In the hub's stream they
come after the older ones, since a stream keeps its order.

It takes a second key, which can send nothing but those copies. The lines are the ones for [a key](#a-key-for-each-sites-link), with these in place of the
file names there, and one more key at each end:

| | At the hub, `hub.env` | At the site, `leaf.env` |
|---|---|---|
| Which file NATS runs on | `HUB_CONF=hub.twolinks.conf` | `LEAF_CONF=leaf.twolinks.conf` |
| The second key | `HEWIE_READINGS_KEY`, the public half | `HUB_READINGS_SEED`, the secret half |

Make the second key with `link_key.py` too, with `--readings` at the end. Then the order is as it is for the first one: **the hub, then the site**. The hub on this file works with
a site that has one link. A site with two links and a hub that knows one would get its alarms through, and its stored readings would wait until the hub is changed.
A house that has no key yet can do both at once. If the site keeps an older NATS, 2.12.3 works.

To go back to one link, put `leaf.sitekeys.conf` back at the site first, and then the hub's file. Nothing is copied twice either way.

**Add a site:** [one command](install-a-site.md#at-the-hub). By hand, copy the account `HEWIE_READINGS` too, and its line in `HOME`'s imports.

## Tokens

- `RELAY_TOKEN` guards the HTTP API and the console. Keep the API on the LAN and tailnet regardless.
- The [terminal console](../reference/console.md) in a browser asks for the same token once, then keeps a signed cookie
  for 30 days that opens that console and nothing else. `http.console_sign_in: false` (`RELAY_CONSOLE_SIGN_IN`) opens it
  to anyone who can reach the node. The console only reads, but it shows every message, and a web site opened
  on the same network could reach it by pointing its own name at the node (DNS rebinding). The lake hub runs this way for
  now; the HTTP API there still needs the token.
- People can also come in with [their own sign-in](#people-who-sign-in). The token goes on working beside it.
- Each webhook has its own token, so a leaked webhook token can only publish that
  webhook's kind, and those its `cloudevents` names. Relay doesn't start when a webhook's `token_env` isn't set.
- Secrets come from the environment (`hub.env`, `leaf.env`, or `/etc/relay/relay.env`), never from config files in
  git.

## People who sign in

With `sign_in`, the HTTP API also takes the token a person got when they signed in with the site's OpenID Connect provider, such as Pocket ID at home or
Microsoft at work. [Badge's door](a-name-for-each-piece.md#one-sign-in-for-every-name) at the gateway signs them in and passes that token on. Relay checks it itself, against the provider's published keys.

```yaml
sign_in:
  issuer: https://id.example.net
  audience: ["<the client id that Ops OS has there>"]
  roles:
    admins: [watch, kinds, send, sites]   # a group at the provider, and what it may change here
```

- Everyone who signed in can read all that this Relay carries, for every project, and change how they are reached themselves. So let only people who may see all of it sign in to this client.
- `watch` lets a group change which pieces are watched, `kinds` register kinds of message, `send` send a message, and `sites` [add a site](add-a-site.md) and let it in. A group that isn't listed changes nothing.
- A person is only themselves. A request that says it is `by` someone else is refused.
- `RELAY_TOKEN` can still do everything. The other pieces and the hub's own scripts need it, and it is the way in while the provider is down. Keep it set: without it, only people
  who signed in get in, and the terminal console can read nothing.
- Nothing that Relay carries or pages waits for the provider. Take `sign_in` out and start Relay again to have it as before.

## Plant networks

At work, data goes up and out through a DMZ, not down into the control layer. A leaf node in the DMZ connects
outward to the hub; nothing connects inward. Anything that writes back to equipment is a separate route owned by
Helm, with its own approval, not an ordinary subscription.

## Next

Credentials on NATS itself for people from the shared sign-in, through its auth callout, are planned
([#35](https://github.com/areed145/relay/issues/35)).
