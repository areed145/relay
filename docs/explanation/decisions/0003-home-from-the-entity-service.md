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
- **Home Assistant's registry is loaded beside it, whole.** It has the device classes and units Sigint's limits need, an
  area's named sensors, areas with nothing in them, and what the entity service hides. The two join on Home Assistant's
  ids. The entity service's names win, and Home Assistant's own are kept without being listed as conflicts.
- **Both say where things are.** Sigint finds a room's sensor by its area. Leaving Home Assistant's areas out looked
  tidier ([#214](https://github.com/areed145/relay/issues/214)), but then a device merged, moved or mistyped in the entity
  service took its sensor out of the room, and an alarm stopped or read the room's other sensor. The areas that
  showed twice in Lattice's tree are Lattice's to fix ([lattice #59](https://github.com/areed145/lattice/issues/59)).
- **Lattice takes the entity service's place in the end** ([#213](https://github.com/areed145/relay/issues/213)). Until
  then this load is how its work is kept.
- **The links carry no `impact`.** `connects_to` and `runs_on` say what connects, not which way a failure travels, so no
  alarm joins another's case because of them ([decision 2](0002-one-failure-one-case.md)).

## What it costs

- Lattice is as fresh as the last load. The loads can run every 10 minutes
  ([#557](https://github.com/areed145/relay/issues/557)). Nobody watches those, so one that comes back without a kind of thing
  Lattice has, or with less than 80% of a source, is held for a person instead of retiring what is missing. They leave the
  ontology alone, so pulling a new one changes nothing until a person sends it.
- A thing is in every area that either source gives it or one of its devices. Lattice lists each thing in more than one
  area as an issue for a person to settle.
- A thing in neither house, such as the internet, is wherever Home Assistant has its devices.
- `mac` and `zigbee` are no longer `unique` in the `home` ontology, because one thing can have several.
