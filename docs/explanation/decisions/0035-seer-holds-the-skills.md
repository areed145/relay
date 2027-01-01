# 35. Seer holds the skills

Accepted January 2027. Issue: [#507](https://github.com/areed145/relay/issues/507).

## Context

Seer asks a model one general question about every case. Fuzer has 34 skills: each says what to check for one kind of trouble, in what order, and what it can't
tell. Methods went to Seer in [decision 25](0025-seer-holds-the-methods.md). Adam agreed on January 1, 2027 that skills go there too.

## Decision

- **Seer owns the skills.** It picks one by the kind of thing and of case, runs it, keeps its versions and scores it.
- **A skill is written guidance, and configuration.** It names the questions to ask, the tools to read with and how to weigh what comes back. It holds no
  code and no sums: each sum is a method.
- **Packs bring them.** Seer has the general ones, and oil and gas ones come from the pack, offered only to the projects that name it.
- **A change is tested before it counts.** Seer runs the skill's test questions, and one that scores lower can't be published. Seer may draft a change from cases
  where its advice wasn't followed, and a person publishes it.
- **A skill gives Seer no more rights.** Seer still only suggests. What people do, step by step, is a process in Dispatch.

## Consequences

- Scores need test questions with known answers ([#30](https://github.com/areed145/relay/issues/30)), so those come first
  ([#533](https://github.com/areed145/relay/issues/533)). Fuzer has answer keys on Ocant for nine of its skills.
- A score needs a real model to be run, which costs money, and none runs at the homes yet ([#31](https://github.com/areed145/relay/issues/31)).

## Alternatives

- **One long prompt.** Simple, but a change for compressors can spoil the advice on wells, and nobody can tell.
- **Skills as Dispatch processes.** A process says who does what. A skill says how to think about it, and nobody is assigned a step of one.
- **Skills in each pack, run by the pack.** Every pack would need its own way to pick, version and score them.
