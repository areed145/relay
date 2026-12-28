# 25. Seer holds the methods, and no model does the math

Accepted December 2026. Issue: [#507](https://github.com/areed145/relay/issues/507).

## Context

Fuzer has 69 calculation methods, such as a decline curve, a pump against its maker's curve and a remaining life. The plan to replace it put them
in Sigint, as a proposal, so that an alarm and an answer would use the same number. Adam decided otherwise on December 28: Seer works across the
other pieces, answers questions, keeps knowledge and lessons, and holds the advanced analysis.

Most of these are asked for, not watched. They need a curve, a rating or a list of failures as much as readings, and what comes out is one number
to explain. Sigint's part is the opposite: it judges every reading as it comes, with nobody asking.

## Decision

- **Seer holds the methods.** A method is a calculation run for a question, a case or a person: `GET /methods`, `POST /methods/{name}`.
- **Sigint keeps what it watches all the time:** detection, forecasts that alarm, and the lost production and virtual well tests it already has.
- **A method is plain, tested code.** It gives the same answer every time, with its range, its basis and the readings behind it. A model may pick
  one and explain the result. It never does the math.
- **A method that can't answer refuses** and says what is missing. It never estimates instead.
- **Inputs stay with their owners:** readings in Sigint, what a document says in Dossier, what a thing is in Lattice, failures in Dispatch's
  cases. Seer keeps a result only on the answer that rests on it.
- **An alarm on a result is Sigint's.** Seer sends the number on Relay and Sigint watches it ([#600](https://github.com/areed145/relay/issues/600)).
- **Seer has only methods that any project can use.** Oil and gas ones come in the pack ([#512](https://github.com/areed145/relay/issues/512)), as plug-ins.
- **Seer drafts knowledge and lessons, and a person approves them.** Each links to its evidence, and no answer uses one before that
  ([#28](https://github.com/areed145/relay/issues/28), [#599](https://github.com/areed145/relay/issues/599)).
- **Nothing changes for equipment.** Seer can suggest a command, and Helm asks a person.

## Consequences

- Sigint and Seer can both say when a reading reaches its limit. Sigint's forecast is for an alarm on one reading. Seer's is for any condition,
  also a wall measured once a year. Where both could answer, they have to agree, which #600 has to settle.
- Today a person or a model gives a method its curve and its limit. Finding them by the thing's id is
  [#601](https://github.com/areed145/relay/issues/601).
- Picking a method from a question needs a model, and none runs at the homes yet ([#31](https://github.com/areed145/relay/issues/31)). Running one by name
  doesn't.

## Alternatives

- **All of it in Sigint,** as first proposed. One number for alarms and answers, but Sigint would need curves, ratings and failure records that it
  has no use for when it watches.
- **Let the model calculate.** Nothing to build, but the answer changes from one time to the next, and nobody can check it.
- **A piece for engineering.** It would keep nothing of its own.
