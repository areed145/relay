# 23. A console shows one project at a time

Accepted December 2026. Issue: [#550](https://github.com/areed145/relay/issues/550).

## Context

The homes, an oilfield and an airport share one set of pieces ([decision 22](0022-a-project-is-a-namespace.md)). Rules are kept apart, but the
consoles listed everything together: a person at home read past hundreds of made-up wells. Lattice's console picks a namespace with `N`.

## Decision

- **`N` picks a project in every console**, with Lattice's look. A line at the top of each tab says which one is shown, and can be tapped.
- **A console opens on the node's own project**, each time. A choice isn't kept, because a console left on an exercise would hide a house.
  *Changed for Conn on December 28, 2026 ([conn#265](https://github.com/areed145/conn/issues/265)): there the project is one setting for all of
  its pages and its console, and the browser keeps it. A person who picked the oilfield on one page and opened the map saw home again. What
  the choice was guarding against is covered by the next line, and by an exercise's name being marked at the top of Conn's pages.*
- **Trouble in a real project always shows.** While another is picked, the line says what is open there, and a tap goes to it. An exercise
  doesn't call from the homes; the picker says what it has open.
- **The piece filters, not the console.** Lists take `project=` before their `limit`, so a busy exercise can't push a house's case out of
  the newest 200.
- **Each piece says which projects it has**, at `GET /api/projects`, from what its sites already say. A new one appears by itself.
- **What nobody can place is the node's own.** A row with no known project shows with the homes, not nowhere.

## Consequences

- A node with one project has no line and no key, and works as it did.
- Relay has to be told a site's namespace, since it is the one piece that hears sites and has no setup from them
  ([#554](https://github.com/areed145/relay/issues/554)).
- It is a view, not a wall: whoever may read a piece can pick any project.

## Alternatives

- **A list of projects in one variable, like `OPS_OS_LINKS`.** Simple, but it would be a second place that says what a project is, and a new site
  would be missing until someone edits it.
- **Ask Lattice or Dispatch from each console.** A console would stop working when another piece is down.
- **Filter by site.** The two houses are one project, so it would take two choices to see home.
