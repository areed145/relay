# 2. One failure is one case

Accepted December 2026. Issues: [#119](https://github.com/areed145/relay/issues/119),
[#98](https://github.com/areed145/relay/issues/98), [#72](https://github.com/areed145/relay/issues/72),
[#104](https://github.com/areed145/relay/issues/104),
[#340](https://github.com/areed145/relay/issues/340).

## Context

When one thing fails, everything it feeds alarms. The gas lift drill's compressor trip was 25 cases and 25 pages, and
a person merged 24 of them by hand. The outage drill's freezer, sump and battery reached the lake hours after the
power cut that caused them. Lattice already knew that the wells take their gas from that station and that the freezer
is on that panel, but nothing read it.

## Decision

- **The ontology says which way a failure travels.** A Lattice relation may declare `impact: upstream` (what it points
  at can bring this down: `powered_by`) or `downstream` (it points at what this can bring down: `flows_to`). A relation
  without it carries nothing. No piece names a relation in code.
- **Sigint marks, because it sees both alerts.** An alert that opens while something upstream is alerting carries
  `consequence_of`, `root_entity` and `root_correlation`, all naming the first alert in the chain. It keeps its own
  correlation, class and priority, and it is always published: a mark is evidence, not suppression.
- **Dispatch groups, because it owns the work.** A trigger with `group_by: data.root_entity` puts a marked alert in its
  root's open case, within a `window`, with no page of its own. The case closes when its last alert clears. If a person
  declines the root, the knock-ons still open get a case again.
- **Seer and Conn only read.** Seer picks lessons along the same relations, and Conn lists what Dispatch says the case
  holds.

## What it costs

- An alert found in an earlier run than its cause stays unmarked and opens its own case. A person can still merge it.
- An unrelated fault that starts downstream during an outage is marked as a knock-on too. It is listed on the case and
  holds it open. If it is more urgent than the case, it rings whoever has the case's step, whoever was paged for it,
  or else a role of the case that someone holds. If not, it pages nobody. An alarm that must
  never wait on another's case, such as gas at a well during a compressor trip, goes under the trigger's `apart`, and
  always opens its own. The window, and declining the root, are the other ways out.
- An alarm that the control system raises too would be two cases, so its record says that they are one
  ([decision 20](0020-a-control-systems-alarm-is-a-reading.md)).
- Only an alert with an alarm record can be a root, so a site has to write one for what it wants named as a cause.
