# 38. A backup is one moment of every piece

Accepted January 2027. Issue: [#744](https://github.com/areed145/relay/issues/744).

## Context

Each piece has a store of its own, and they point at each other: a case in Dispatch names an alert in Sigint, an entity in Lattice and a command in Helm. Copies from different
times don't agree. And a hub that is put back thinks that it is still the time of the backup: it would page people about what they have answered, and could run a command twice.

## Decision

- **The pieces stand still together, for one copy of all of them.** Docker pauses the containers and the volumes are copied, which needs nothing from any piece. The readings go last,
  on their own, since there are the most of them and NATS keeps what arrives meanwhile.
- **The machine that makes a backup can't read it.** The key has two halves, and the one that reads is the person's. The machine signs each backup, so that nobody can put another
  in its place.
- **It goes back only on a machine without any of it, at the images it was made with.** An upgrade is a step of its own, afterwards. An image that no registry has is kept beside the backup.
- **The owner of each thing makes itself safe, before it starts.** Helm puts one hold on every command (`helm hold-all`). Dispatch keeps back pages about what began before the
  old machine stopped, for an hour (`dispatch rebuilt`). A piece that can't do this isn't started.
- **A backup that would lack something isn't made.** A missing container, a volume that nobody uses, or settings that differ from what runs stop it, and a person says what may be left out.
- **A person says when the old machine stopped.** Nothing else knows it.

## Consequences

- All pieces stop for as long as the copy takes, each night. After five minutes they go on by themselves, even if the tool was killed, and that copy is thrown away. So a store that outgrows that needs a disk that can take snapshots, or a copy of its own.
- What people did between the backup and the failure is lost, and the command says so. Messages from other sites come again.
- Losing the person's half of the key loses every backup.
- The tool knows two pieces' commands, `helm hold-all` and `dispatch rebuilt`. A new piece that could do harm when it wakes up in the past needs one too.

## Alternatives

- **Each piece backs itself up.** Eight kinds of backup, from eight moments, and eight pages to follow on a bad day.
- **Copying the stores while they are written to.** Nothing stops, but SQLite's and NATS's files aren't whole unless each is copied its own way, and the pieces still don't agree.
- **A tool such as restic.** It keeps many versions in little space, and can take these files further. It doesn't stop the pieces, put them back in order, or make them safe.
- **A second hub that takes over.** It loses less and is back sooner. It is a second machine at each site, and a mistake is copied to it at once, so it needs a backup as well.
