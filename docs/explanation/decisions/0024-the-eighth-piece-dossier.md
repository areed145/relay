# 24. The eighth piece: Dossier

Accepted December 2026. Issue: [#507](https://github.com/areed145/relay/issues/507).

## Context

Drawings, procedures and business systems hold much of what an operator has to know: what is joined to what, what to check before a start,
when a strainer was last blocked. Several pieces need it, and none may hold it. Lattice's scope leaves out work orders, connectors and
finding names in text. Sigint's test is "if the answer would be the same with no history, it isn't Sigint's". Seer keeps no files.

At the synthetic oilfield the drawing alarms on the water tank at 85 % and trips it at 95 %, and Sigint alerts at 75 %. All three are right.
In Lattice the 85 % would be a value of the tank that one source set, and Lattice would have to choose one. In Sigint it would be an alert
that nobody asked for.

## Decision

- **Dossier is a piece of its own.** It owns what documents and other systems say, and where they say it. It owns nothing about whether it is
  true, which thing is meant, or what to do about it.
- **Everything it reads is a fact with its place:** the document, the version, and the page and box, the line or the row.
- **It takes only what is said *about* things.** A list of equipment loads into Lattice. Readings, alarms and events of a control system go to
  the historian and Sigint. Work that people of a site do now is Dispatch's.
- **Lattice says which thing a name is.** `GET /api/ns/<ns>/match` suggests, a person answers in Dossier, where they can see the drawing, and
  the answer is kept in Lattice.
- **Lattice holds the mapping between sources and a copy of the key facts; Dossier holds the documents and tables.** A fact is copied only for a
  matched thing, and only when the site's setup names it: its maker, its serial number, its shape on a map. The copy keeps its source and date.
  Where sources differ, Lattice picks by its source priority and lists the conflict, and Dossier keeps every claim. Limits and readings aren't
  copied. Names, accepted connections, shapes and the other key facts ([#596](https://github.com/areed145/relay/issues/596)) go,
  each under the record source it is from, such as `dossier.cmms`.
- **Nothing unsure is used before a person says so,** and an agent can't say it.
- **Drawings are read by their geometry,** with no model. A model for scans comes later, with a limit in money
  ([#592](https://github.com/areed145/relay/issues/592)).
- **It publishes as `records.<site>.*`** and serves on port 8106.

## Consequences

- One more service to run. A site's folder can have a part for it where it isn't running yet: `tools/onboard.py` leaves it out and says so.
- A limit in a document can be compared with Sigint's, and never sets an alarm by itself ([#591](https://github.com/areed145/relay/issues/591)).
- Map files are documents too: Dossier reads them and matches what is on them, Lattice keeps a thing's shape, and Conn draws it
  ([#586](https://github.com/areed145/relay/issues/586)).
- Planning, engineering calculations and skills keep the homes proposed in #507, and are decided when they are built.

## Alternatives

- **A loader into Lattice.** It keeps one present record for each thing and chooses the best value, so versions, places on a page and
  sentences about several things would be lost.
- **A part of Sigint.** Most of what documents say has no history of readings to judge.
- **A part of Seer,** where reading manuals was first planned. People, Lattice and Sigint need the facts without a model in between.
- **A piece for drawings alone.** A row in a table and a tag on a drawing are the same thing: a claim by a source that has to be matched and may
  be wrong.
