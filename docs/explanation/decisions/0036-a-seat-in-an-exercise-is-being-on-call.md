# 36. A seat in an exercise is being on call for it

Accepted January 2027. Issue: [#745](https://github.com/areed145/relay/issues/745).

## Context

The made-up sites have an upset about once a week, which a made-up crew answers. Adam wants to practice on one too: start it from Conn, have his own phone ring, and see how he did.
So three things need an owner: who may be rung for something that isn't real, who keeps the upset and its answer key, and what starts it.

## Decision

- **Whoever takes a seat goes on call for its role**, with an override in Dispatch that they made themselves (`by` is the `person`). That alone is what makes an exercise's page ring a
  real phone. Nobody, a made-up person or another real one included, can turn it on for them.
- **The site's simulator keeps the practice**: the upset, its seed, the answer key and the score. It is asked at its own door with a key that only Conn has, and tells the answer only once
  it is over. No event of a practice goes over Relay, so no piece can learn of it there.
- **The upset doesn't begin before the person is on call.** Conn has the simulator hold it, makes the override with the person's own sign-in, and then says so. A step that fails is undone.
- **Conn starts one only at a site that the pieces say is an exercise's**, and gives only a role that no real project has.
- **The crew takes the seat back**, by ending the override through Conn as they do everything else, and goes on with what is open.

## Consequences

- Conn reads something that isn't a piece. It is optional, by configuration, and a Conn without it works as before.
- A practice works with the rota, the escalation and the approvals that the site has on any day, so it tries those too.
- It isn't in the site's weekly report, which is about the crew. Only the person is shown how it went.
- One at a time at each site, and none that could run into the weekly upset.

## Alternatives

- **A list of who practices, kept by Dispatch.** It would be a second way to be on call, with its own start, end and rules.
- **`real: true` in `crew.yaml`**, as for somebody who takes a place for good. It needs a file changed and a restart, and then every week's page rings them.
- **Asking over Relay.** Every piece and agent that reads the site's events would know that an upset is coming, and which.
