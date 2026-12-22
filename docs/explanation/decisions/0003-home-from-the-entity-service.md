# 3. The home starts from the entity service

Accepted December 2026. Issues: [#155](https://github.com/areed145/relay/issues/155),
[#46](https://github.com/areed145/relay/issues/46).

## Context

Lattice's `home` namespace was loaded from Home Assistant's registry. The homelab already runs an entity service that
matches Home Assistant's devices, Proxmox's guests and hand-made entries at both houses, and holds a person's names,
links and corrections. Loading the registry alone would ask that person to make every match again.

## Decision

- **Lattice loads the entity service's export as it is.** Its rules are not copied. It stays the place to edit the home's
  things for as long as it runs, and Lattice gets the result.
- **Each device or guest is a record beside its thing.** The entity service's own ids can change when a thing is merged
  or named by hand. The members hold the Lattice id steady through that.
- **Home Assistant's registry stays a second source.** It has the device classes and units Sigint's limits need. The two
  join on Home Assistant's ids, and the entity service's names win.
- **The links carry no `impact`.** `connects_to` and `runs_on` say what connects, not which way a failure travels, so no
  alarm joins another's case because of them ([decision 2](0002-one-failure-one-case.md)).

## What it costs

- Lattice is as fresh as the last load, until the loader runs on a schedule.
- A thing whose devices are in different areas is in all of them once the registry is loaded too. Lattice lists it as
  an issue.
- `mac` and `zigbee` are no longer `unique` in the `home` ontology, because one thing can have several.
