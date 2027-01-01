# Let a site work alone

A site that only has a Relay loses nothing while its link to the hub is down, but nobody hears of a problem there until the link is
back. With its own Sigint and Dispatch it goes on finding problems, opening cases and paging people, and the hub shows its cases as
before. [Decision 17](../explanation/decisions/0017-a-site-owns-its-cases.md) says how the two share the work, and the
[pad drill](https://github.com/areed145/relay/tree/main/drill/pad) runs it with a link that really drops.

[The wizard](install-a-site.md) does the site's part of this, and says what is left to do at the hub. The steps below are for a site that was set up by hand, and for what the
wizard doesn't ask, such as `from_hub`.

You need a site that is already [a leaf](home-deployment.md#the-leaf-at-the-other-house), called `hewie` here, with `lake` as its hub.

## 1. Give the site its pager

The site's Relay delivers the site's own pages. In its config, the notify bridge needs the people, a way to reach them that works
without the hub, and a route:

```yaml
    routes:
      - {match: "work.hewie.page.*", page: true}
```

Check that the bridge is on. The one in `deploy/relay.leaf.yaml` is `enabled` only when `HEWIE_WATCHES_LAKE` is `true` in `leaf.env`,
and it goes to the phone in `HEWIE_PHONE`. The same switch has the site page when it hasn't heard the hub for 5 minutes.

What people choose under **How to reach me** in the hub's Conn can count here too. Name the channels whose addresses mean the same at both:

```yaml
    from_hub: [ntfy, email]
```

- Give such a channel the same name and settings as at the hub: the same ntfy server, or the same web push key.
- Leave out Home Assistant when the site has its own, because its phones have other names there. `people` lists those.
- The site asks the hub every 15 seconds, and goes by the last answer while the link is down.
- When none of the ways someone chose takes a page, it goes to their ways in the site's `people` too, or to `everyone`'s.
- People change it at the hub only. A change made at the site is refused. What someone chose at the site before you turned this on
  counts until they save their ways at the hub.
- If you take a channel out of `from_hub`, what people chose on it at the hub counts until the site next hears from the hub.
- If you take `from_hub` out again, what people chose at the hub last stays, as if they had chosen it at the site.

`relay reach` at the site shows what a page there would use. A test page from the hub's Conn only shows that the hub's Relay reaches them.

A phone's app usually needs the internet. If the site loses that together with the link, a page only gets out by something
at the site, such as a siren or a light in Home Assistant.

## 2. Start Dispatch and Sigint at the site, with no setup yet

Dispatch, on the site's own NATS. Without a `paging` section it pages nobody:

```yaml
site: hewie
nats: {servers: ["nats://nats:4222"], user: hewie}
relay: {enabled: true}
paging: {}
hub:
  site: lake
  roles: [on-call]       # who the hub puts on call counts here too
```

Sigint, publishing on the site's own Relay. It reads its assets from Lattice at the hub and keeps them for when the link is down. It
needs the readings from a historian at the site, or it is blind then. If the hub's InfluxDB is the only one, run a second one at
the site, and give the site's Relay the hub's [`influxdb` bridge](../explanation/bridges.md) with that address. A new historian is empty, so
an alarm that learns what is normal needs a few weeks there first. Fixed limits work at once.

## 3. Write down what the hub does for the site

From step 4 on, the hub's Dispatch leaves alone everything that the site says: its triggers open no case, and its page rules page
nobody. So the site's setup has to hold all of it. Look in both places at the hub, the site's setup and the config file, for:

- each trigger, and the process it starts
- each page rule, such as one for a door that opens
- the roles, the rota and the escalation they use

Then check it against the site's own pieces, which changes nothing: [`onboard.py --check`](onboard-a-site.md) with `DISPATCH_URL` and
`SIGINT_URL` naming them.

## 4. Turn it over

Do the first four together, in a quiet moment. Until they are done, an alarm at the site can page twice.

1. Send the site's setup to its own Dispatch and Sigint, with `onboard.py`. From here it works its cases.
2. At the hub's Dispatch, list the site, and restart it. It opens no more cases for the site:

    ```yaml
    sites:
      hewie: {}
    ```

3. At the hub's Relay, send only the hub's own pages. With `work.*.page.*` each of the site's would arrive twice:

    ```yaml
        routes:
          - {match: "work.lake.page.*", page: true}
    ```

4. Take the site's assets away from the hub's Sigint: `DELETE /ops/setups/hewie` if they came as a setup, or out of its assets file.
   Its open alarms there end, and so do their cases at the hub. What is still wrong opens a case at the site.
5. Once the hub has no open case of its own about the site, take the site's setup away from the hub's Dispatch:
   `DELETE /api/setups/hewie` if it was sent as one. Its triggers are what hears an alarm clear, so not before.

## 5. Check it

- `GET /api/sites` at the hub's Dispatch says `reachable: true`, and lists no `problems`.
- Try an alarm at the site, and each page rule you moved. One phone rings once, and the case is in Conn with the site's name on it.
- Take the link down for a minute, such as with `tailscale down` at the site. The hub pages that the site is quiet. An alarm at the site
  still rings. When the link is back the case is in Conn.

## Go back

1. Finish or close the site's open cases. They stay in its store, and nobody sees them or is paged for them afterwards.
2. Stop the site's own Dispatch and Sigint.
3. At the hub, take the site out of `sites`, put `work.*.page.*` back, send the site's setup to the hub's Dispatch and Sigint, and put
   back whatever you took out of their files.
   Between these two steps nobody works the site's alarms, so do them together.
