# 36. A camera's picture stays with whoever has the camera

Accepted January 2027. Issue: [#746](https://github.com/areed145/relay/issues/746).

## Context

Many alarms are about something that a camera can see, such as a door left open. The case had no picture, so a person left Conn to find out whether anything was wrong.
A picture can also show somebody in their home, and Conn owns no data.

## Decision

- **Nothing in Ops OS keeps a picture.** Conn asks for one when somebody looks at a case, passes it on, and tells the browser not to keep it. No message on Relay and no
  event has one.
- **A picture from when the alarm went off comes from a recorder**, such as Frigate, which Conn asks for the one from that time. How long there is one is the recorder's
  setting. Where nothing records, there is only one from now.
- **Only the cameras that Conn's config lists can show.** None does by default, and nothing looks for cameras.
- **Lattice says which camera is nearest.** What a camera sees is a relation there, `sees`. Without one, a camera shows what is in the same place as it. A whole house or
  field isn't a place in this sense.
- **A camera can be looked at only through an open case near it.** Afterwards only the picture from when the alarm went off is left.
- **No agent and no model gets a picture.** Conn's MCP server has none, and nothing sends one to Seer.

## Consequences

- Whoever Conn lets in and can open the case can see the picture. Where people sign in, somebody has to have. Badge ([#723](https://github.com/areed145/relay/issues/723))
  can narrow it later.
- Conn holds a key to the cameras, so it should be one that can do little else.
- A case that is older than what the recorder keeps has no picture, and says so.

## Alternatives

- **Saving a picture with each case.** It is there for good, which is useful for looking back. It also puts pictures of a home in one more place, with limits and access of its own.
- **Sending it on Relay with the alert.** Every reader of the alert would have it, and so would the stream, for as long as that keeps messages.
- **Naming what each camera sees in Conn's config.** Simpler, but it is how things connect, which Lattice owns, and the map and Dispatch couldn't use it.
