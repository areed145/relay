# Ops OS plan

## Goal

One small operating system of services for running operations, at home and at work. The same code serves two houses
and an oil and gas operations center. Seven pieces each own one question, and a new capability goes in the first
piece whose question it answers. See the [architecture](../ops-os.md) for the pieces and how they fit.

**Done at home when** the person on shift handles an alert end to end from one screen: Sigint raises it, Dispatch
opens a case, Seer suggests a cause and a fix, Helm makes the change after a person approves it, and Conn shows all of
it ([one alert, end to end](../ops-os.md#one-alert-end-to-end)).

**Done at work when** the same flow runs in the operations center, with Fuzer's work on the shared pieces and Helm
writing to equipment only inside the approved network zones, behind the plant's own approval.

## The order it's built in

Home first, because it's safe to learn on; work once the seams have run for real. Each phase has a done-when test,
tracked as a [milestone](https://github.com/areed145/relay/milestones) in Relay's repo.

1. **Relay core.** Everything else talks through it.
2. **Lattice and Sigint on Relay.** The two pieces that already run on real data start publishing, so the alert flow
   has something to carry.
3. **Dispatch.** Alerts become cases and tasks.
4. **Fuzer onto the shared pieces.** Fuzer's own workflow engine goes; its processes become a Dispatch process pack.
5. **Helm.** Changes to equipment, behind approvals.
6. **Seer.** Reasoning over the other pieces, and lessons.
7. **Conn.** One screen over all of it.

**Shared foundations** run beside the phases: sign-in, paging, watching Ops OS itself, the home historian and
systems of record. Shared sign-in, paging and Helm's written safety line come before Helm writes anything at work.

Dispatch, Helm, Seer and Conn were built ahead of phase 2 as first cuts against stand-ins, so phase 2 is what turns
them from tested code into a running system. See the [roadmap](roadmap.md) for where each stands.

## Decisions already made

- **Names:** Lattice, Relay, Sigint, Dispatch, Helm, Seer, Conn. Together they're Ops OS.
- **Separate repos, contracts not imports.** Pieces talk over HTTP, MCP and Relay. The only shared code is Relay's
  client: `relay.client`, `relay.envelope`, `relay.registry` and `relay.subjects`. Each piece runs on its own and
  gets better with neighbors.
- **Lattice ids are the only shared keys.**
- **One guiding sentence per piece,** shown under the logo on its docs home page, with a scope page that uses the
  "first yes decides" test.
- **Relay is NATS JetStream,** with an envelope in the CloudEvents shape, subjects as
  `<domain>.<site>.<kind>.<event>` and a schema registry. The hub is on the lake NUC with a leaf node at the other
  house, and it can move to the cloud later.
- **Shared stack:** typed Python 3.11+ (mypy strict, ruff), FastAPI, FastMCP, nats-py, Pydantic, and Postgres or
  SQLite. Plug-ins go under entry-point groups. Every change writes its event through an outbox in the same
  transaction.
- **Dispatch is designed fresh.** Fuzer's engine is a reference for requirements and tests, not code to copy.
- **Helm is safe by default:** refuse by default, the requester can't approve their own command, agents can preview
  but never approve, and the audit log is hash-chained.
- **Docs:** MkDocs Material in the shared areed145 style, in the same [Diátaxis](https://diataxis.fr/) structure in
  every repo: Tutorials, How-to guides, Reference, Explanation, and Project (plan, roadmap and gaps).
- **Relay hosts the overall buildout:** this plan, the roadmap milestones and the cross-repo issues.

## Each piece's plan

Each piece keeps its own plan, roadmap and gaps under Project in its docs:
[Lattice](https://areed145.github.io/lattice/project/plan/), [Relay](../project/plan.md),
[Sigint](https://areed145.github.io/sigint/project/plan/), [Dispatch](https://areed145.github.io/dispatch/project/plan/),
[Helm](https://areed145.github.io/helm/project/plan/), [Seer](https://areed145.github.io/seer/project/plan/) and
[Conn](https://areed145.github.io/conn/project/plan/).
