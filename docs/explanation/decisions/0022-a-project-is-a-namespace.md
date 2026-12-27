# 22. A project is a namespace

Accepted December 2026. Issues: [#451](https://github.com/areed145/relay/issues/451), [#452](https://github.com/areed145/relay/issues/452).

## Context

One set of pieces can hold a home, an oilfield and an airport. When three such sites were put on one node, an alarm at the airport opened a case
under each one's rules and paged three people. Helm looked for the airport's glide slope in the home's namespace, and found nothing.

## Decision

- **A project is a namespace in Lattice and the sites whose things are in it.** No piece keeps a list of projects.
- **A site's setup says its namespace**, and `tools/onboard.py` sends it to Dispatch, Helm and Sigint from the one line in `site.yaml`.
- **A rule is for its own project.** That covers Dispatch's triggers and page rules, and Helm's policies and routes.
- **What an event is about decides whose it is**, not where the piece that said it runs: Sigint puts the `site` in every alert.
- **A setup that says no namespace is in the node's own project**, and so is everything in the node's config file.

## Consequences

- A node with one project works as it did.
- Two houses in one namespace go on hearing each other's alarms.
- A rule for every project can't be written. Each project needs its own, even when they say the same.
- Projects are kept apart so that one doesn't disturb another. It is not a wall between people who mustn't see each other's data: whoever may read a
  piece reads all of it.

## Alternatives

- **A set of pieces for each project.** Nothing would leak, but every upgrade and every screen would come three times, and nothing would test that the
  pieces hold more than one kind of site.
- **A new id for a project, on every message.** Lattice's namespace is that id already.
- **Let each rule list its sites.** One that forgets to would hear everybody, which is how this was found.
