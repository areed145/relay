# 41. A site joins with a code and a person's yes

Accepted January 2027. Issue: [#874](https://github.com/areed145/relay/issues/874).

## Context

The wizard installs a site in one go, but joining it to the hub took a second line, with two long keys in it, run by somebody who can sign in to the hub's machine. And the new machine had to reach the hub first, which
the wizard left to whoever installs it. Adam asked for a new site to be as simple as connecting Tailscale, and for Tailscale to stay a choice, since a site may have a network of its own.

## Decision

- **Relay owns joining.** Whether a site may link in is about how messages get there. Badge says who acts, and a site isn't somebody.
- **One line, with a code that works once.** The line installs the site and asks the hub. The first machine to use the code is the only one that can: a second is refused. It lasts a day.
- **A code lets nobody in.** It only lets a machine ask. A person that the hub's setup names then says yes at the hub, beside a check that both screens show. Each machine works the check out by itself, from the site's name, keys and alarms, and not from what the other one says. An agent can't be named there.
- **The code isn't sent.** The machine signs what it asks with it, and the hub signs its answer. So the line works over plain HTTP, and whoever listens on the network can't join or answer in the hub's place.
- **The site makes its own keys,** as before, and sends only their public halves.
- **Asking has a port of its own,** 8097, which answers nothing else. Relay's API stays on the hub's own machine.
- **Something outside the containers lets the site in.** NATS and Relay have to start again on new files. A service on the hub's machine asks Relay every three seconds what a person approved, and runs the `add-site` that a person ran until
  now. So Relay can't control Docker, and a fault in it can't do more than add a site that somebody approved.
- **Tailscale is a choice, and outside Relay.** The installer offers it where the hub's setup says so, and only to a machine that can't reach the hub. The person signs in on Tailscale's own page, and Ops OS keeps no key to anybody's tailnet. With a tag in the hub's setup, the machine is a site there and not one of that person's, so the tailnet's own rules can hold it to three ports at the hub. Any other
  network works the same, a Headscale too.

## Consequences

- It works at a hub that the wizard installed, and at one that runs from a checkout of Relay, such as the lake. There the sites are listed in a folder beside the checkout, and NATS and Relay run on files made from both ([#887](https://github.com/areed145/relay/issues/887)).
  So an update replaces the checkout and keeps the sites. Moving such a hub to the wizard would do it too, and would move every store.
- The hub's NATS, Relay and Dispatch start again for some seconds at each new site, as they did.
- Whoever has Relay's token can speak for any person, here as in the rest of its API.
- The yes is given with a command on the hub's machine, where being there is enough. Relay's API takes it from a person who [signed in](0042-one-sign-in-at-the-front-door.md) too, where their group has `sites`, and its own page comes next.
- Who was let in, and by whom, is kept for 90 days, in Relay's store. Nothing is published, since no other piece acts on it.

## Alternatives

- **Ask and approve in Conn.** It was built, and taken out: a site's link is Relay's own business, and Conn would be one more place to keep up with it. Conn links to Relay's page as to any piece's.
- **Bundle Tailscale with Relay.** A site with its own VPN would run two, and Ops OS would stop working with an account somewhere else.
- **Join as soon as the code is right,** as Tailscale does with a key. A line that was pasted in the wrong chat would be enough to send the hub made-up readings.
- **Have the hub make a Tailscale key for each code.** Nobody would sign in at the new machine. The hub would keep a credential that can add machines to the tailnet, so it is left for when somebody asks for it.
- **NATS's own accounts and tokens,** with a server that hands them out. No restart for a new site, but each site's limits are in the hub's file now, and would all have to move.
- **Give Relay the Docker socket.** One thing less to run, and whoever gets into Relay has the machine.
