# 8. A site is a folder, sent to each piece over its own API

Accepted December 2026. Issues: [#115](https://github.com/areed145/relay/issues/115),
[#127](https://github.com/areed145/relay/issues/127).

## Context

A new site meant editing the config files of Dispatch and Helm, placing two more on Sigint's machine and restarting all
three, while Lattice, Relay and Seer took their part over HTTP. Setting up the lake house showed what that costs: a file
from one version beside a service of another, and mistakes found one restart at a time.

## Decision

- **Each piece takes its own part over its own API.** Dispatch, Helm and Sigint each keep one *setup* per site. Sending it
  replaces the last one whole, so the folder is the truth and the same folder twice changes nothing. Each checks a setup
  before it takes it, and can be asked to only check.
- **No piece owns onboarding.** A service that knew what every other piece needs would have to change with each of them.
  The tool is a script in Relay's repo, beside the kinds it registers and the drills that prove it, and holds no state.
- **What is the node's stays on the node**: stores, tokens, addresses, adapters, and how pages are batched. A site's
  folder has no secrets, so it can be kept in Git and reviewed.
- **The node's file comes first.** A setup only adds. A name belongs to the file or to one site, so a site can't change
  what another relies on. People's roles add up.
- **Helm is stricter than the rest.** A setup decides who approves a command, so Helm takes one only from a caller given
  that right by name, never from an agent, and writes it whole in its audit log.
- **The drills onboard with the same tool**, and each does it twice.

## What it costs

- Six calls to six services are not one transaction. The check first, and being able to run it again, stand in for that. Only Dispatch,
  Helm and Sigint can check a whole part without taking it; for the others the tool looks for the refusals it knows.
- Three pieces have two places for the same settings. The file is for a node that serves one site and changes rarely.
- A person's role in one setup counts at every site on that node.

## Alternatives

- **An onboarding service, or a screen in Conn.** More to run, and it would hold every piece's rules. A screen can call the
  same routes later.
- **Configuration management** (Ansible or the like) that writes the files. It still restarts services, and no piece could
  say what is wrong before the change.
