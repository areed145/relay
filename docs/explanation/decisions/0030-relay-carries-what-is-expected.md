# 30. Relay carries what is expected, and Conn puts it in order

Accepted December 2026. Issue: [#581](https://github.com/areed145/relay/issues/581).

## Context

A person on shift wants one look at the hours ahead: the weather, the next shift, the shelved alarm that comes back, the repair that is due. Each of these had an owner
but the weather. A screen that shows them together could easily become a place that keeps them.

## Decision

- **A forecast from outside is a message.** It is an *outlook*: what one source expects now, sent whole, with a time for each part. A bridge translates it and Relay
  keeps the last one, as it does for a radar's picture. *Forecast* stays Sigint's word, for where a site's own reading is heading.
- **Dispatch owns the rest**, and already served it: shifts, shelved alarms, repairs that are put off, check-ins and reminders.
- **Conn asks both and sorts by time.** It keeps nothing and works nothing out.
- **What isn't known is said.** The view says when no forecast comes in, when the last one is old, and which piece couldn't be read.
- **A home's source is off until whoever lives there decides.** Asking a weather service about a place tells it where the place is. Adam agreed for both houses on
  December 29, 2026, by county and never by a point ([#704](https://github.com/areed145/relay/issues/704)). The county stays in the house's env file.

## Consequences

- Another source, such as another country's weather office, is one more bridge. Nothing in Conn changes.
- No alarm comes from an outlook. If one should open a case, that is a Dispatch trigger on `outlook.<site>.report.issued`.
- Planned work ([#519](https://github.com/areed145/relay/issues/519)) joins from Dispatch once that has it.
- At the synthetic sites the simulator is the weather office. What it says comes true, though not to the minute.

## Alternatives

- **A list of what is coming, kept by Dispatch.** It would need the weather, which isn't work, and copies of what others own.
- **Conn asks the weather service.** Then Conn would talk to something that isn't a piece, and nobody else could use the forecast.
- **Sigint takes it in as readings.** A warning is a span of time with a name, and not a value of a tag.
