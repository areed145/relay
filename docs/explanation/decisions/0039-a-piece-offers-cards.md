# 39. A piece offers cards, as data

Accepted January 2027. Issue: [#32](https://github.com/areed145/relay/issues/32).

## Context

A person who opens one thing wants to see all that is known about it: what is open, where it is, what it feeds, what was done to it before. That is spread over every piece.
Conn had a part of its page for each piece, written in Conn, so each new kind of fact needed a change there, and Conn had to know what it meant. Adam asked for
cards, like widgets, that come from the other services.

## Decision

- **Each piece offers cards about a thing,** at `GET /api/cards?entity=<id>`, in [one shape](../../reference/cards.md).
- **A card is data and not a drawing.** It has rows of plain text, and each can have a label, a note, a time, a color and something to open.
- **The piece says how soon a person needs a card,** by one of three ranks. Whoever shows the cards puts them in that order, and knows nothing else about them.
- **The asker sends the things that are in the thing.** It reads them from Lattice once, so no other piece has to, and each can say what is going on in a room or at a
  station.
- **What a person does stays apart.** Cards are to read. Asking for a command or writing a note is a form that Conn draws, and the owner decides.

## Consequences

- A new piece is on the page of every thing once it is in Conn's config.
- The cards look alike, on a phone and on a wide screen, in the dark and in the light, and the terminal and a case's page can show the same ones.
- A card can't have a picture, a chart or a layout of its own. Charts stay with Conn's Grafana ([decision 33](0033-conn-has-a-grafana-of-its-own.md)). If several pieces need more, the
  shape gets a new optional field.
- Conn keeps no card. A piece that is down takes only its own away, and the page says so.

## Alternatives

- **Each piece draws its card, and Conn shows it in a frame.** A card could have anything on it. Each would need its own sign-in, size and look, a page would load as many
  frames as there are cards, and the terminal could show none.
- **Each piece sends HTML.** What one piece sends would then run in Conn's page, with the rights of whoever is signed in there.
- **Conn goes on writing a part for each piece.** It is the least work for the next one, and Conn ends up knowing what every piece means.
