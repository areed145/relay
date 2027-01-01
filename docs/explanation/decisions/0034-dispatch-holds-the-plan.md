# 34. Dispatch holds the plan of the work ahead

Accepted January 2027. Issue: [#507](https://github.com/areed145/relay/issues/507).

## Context

Dispatch knows what is open now. Nothing says what happens on Thursday, for how long, with whom, or what a shutdown holds. Fuzer has such a plan. It first
kept the plan apart from its cases, and then had to bring both onto one model. Adam agreed on January 1, 2027 that planning goes in Dispatch.

## Decision

- **Dispatch owns what is planned,** because the plan is who does what, and by when. That is Dispatch's own sentence, so there is no new piece.
- **The plan is the cases, seen by day.** A *booking* puts a case's task on a day, with how long it takes and who does it. There is no second list of work, and
  closing a case clears its bookings.
- **A *work window* holds the bookings of several cases,** such as a shutdown or a runway closure, and moves them together.
- **A *resource* is anything that can run out,** such as a crew, beds, boats or a gate. Its kinds are configuration.
- **What another system planned stays that system's.** Dossier has what it says, and the plan shows it beside Dispatch's own work. Dispatch doesn't copy it, and a
  change goes back only once a person approved it ([#511](https://github.com/areed145/relay/issues/511)).
- **Seer may suggest a changed plan, and a person takes it.** Conn draws the plan and keeps nothing.

## Consequences

- Rounds, and work from a date, are triggers of Dispatch's ([#524](https://github.com/areed145/relay/issues/524), [#516](https://github.com/areed145/relay/issues/516)).
- Sigint holds alarms back for planned work by its own record today. The plan has to tell it, or a shutdown is entered twice.
- Dispatch gets larger. Critical paths and clashes come last ([#520](https://github.com/areed145/relay/issues/520)), after one plain plan is in use
  ([#519](https://github.com/areed145/relay/issues/519)).

## Alternatives

- **A planning piece.** It would need every case and every person from Dispatch, and the two would disagree, as they did in Fuzer.
- **The plan in Conn,** where it is drawn. Conn owns no data.
- **Leave it to the maintenance system.** A house and the airport have none, and that one doesn't know of Dispatch's cases.
