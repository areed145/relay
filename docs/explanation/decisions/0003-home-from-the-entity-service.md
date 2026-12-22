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
- **Home Assistant's registry only adds what the export lacks.** It has the device classes and units Sigint's limits
  need, an area's named sensors, areas with nothing in them, and what the entity service hides. The two join on Home
  Assistant's ids. Where a thing is and what it is part of comes from the entity service alone, and so do the names.
  A house without the entity service still loads its registry whole.
- **A sensor is never moved out of its Home Assistant room.** Sigint finds a room's sensor by its area. When the entity
  service has a device in another area, because it was merged, moved or renamed there, its entities still say the room
  Home Assistant gives them, and the load lists the difference for a person to settle.
- **Lattice takes the entity service's place in the end** ([#213](https://github.com/areed145/relay/issues/213)). Until
  then this load is how its work is kept.
- **The links carry no `impact`.** `connects_to` and `runs_on` say what connects, not which way a failure travels, so no
  alarm joins another's case because of them ([decision 2](0002-one-failure-one-case.md)).

## What it costs

- Lattice is as fresh as the last load, until the loader runs on a schedule.
- The registry has to be loaded again after each load of the export. Something the export has dropped is nowhere until
  then, and a Sigint limit on its area can't find it.
- A thing whose devices are in different areas is in the one the entity service gives it. Its entities can be in another,
  so they show in two places.
- A thing in neither house, such as the internet, has no place.
- `mac` and `zigbee` are no longer `unique` in the `home` ontology, because one thing can have several.
