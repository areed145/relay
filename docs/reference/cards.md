# Cards about a thing

A card is what one piece has to show about one thing, such as its open cases or where each of its details comes from. Every piece offers its cards in this one
shape, and whoever shows them draws them all in one way. So a new card, or a new piece, shows up on the page of every thing with no change to Conn
([decision 39](../explanation/decisions/0039-a-piece-offers-cards.md)).

## The question

`GET /api/cards?entity=<id>&inside=<id>&inside=<id>` on the piece, with the token it takes for its other routes.

| Parameter | What it is |
|---|---|
| `entity` | The thing, by its Lattice id |
| `inside` | The things in it, all the way down, the nearest first: 1,000 at most. A piece that has something on those can say so without asking Lattice. One that has no use for them leaves them alone |
| `namespace` | The namespace in Lattice that the thing is in, when whoever asks knows it. Only a piece that reads Lattice by it needs it |

The answer is `{"cards": [...]}`, in the order that the piece would show them. It is an empty list for a thing that the piece has nothing on or doesn't know. A `404` means
that the piece has no cards at all, which is no fault.

## A card

| Field | | What it is |
|---|---|---|
| `id` | required | What the card is, the same for every thing: `open`, `details` |
| `title` | required | Its heading, in words for a person: "Open cases" |
| `rank` | `know` | How soon a person needs it, which is its place on the page: `act` when somebody has to do something now, `know` for what helps to decide, `reference` for what is looked up now and then |
| `rows` | required | At least one and at most 200. A card with nothing to say is left out |
| `total` | | How many there are, when that is more than `rows` has |
| `again` | | The seconds, 1 to 60, after which to ask once more, when the piece is still reading what belongs on it. `rows` then says so. The piece goes on reading, and whoever shows the cards asks again by itself, a few times at most |

## A row

| Field | | What it is |
|---|---|---|
| `text` | required | What it says: a case's title, a value with its unit, the name of a thing |
| `label` | | What `text` is, over it: "Serial number", "Feeds" |
| `note` | | More about it, under it: where a value is from, who has a case |
| `at` | | When, with its time zone. Whoever shows it puts it in the reader's own time |
| `tone` | | `bad`, `warning` or `good`, only when the piece has judged it so. Without one it has no color: that nothing is known to be wrong isn't good news |
| `to` | | What a tap opens: `{"kind": "entity", "id": "..."}`, `case`, `command`, or the `page` of a document as `<version>/<page>` in Dossier. A kind that a screen has no page for is shown without a link |

All of it is plain text: no HTML and no Markdown. A new field may come, and one that a screen doesn't know is ignored.

```json
{"cards": [
  {"id": "open", "title": "Open cases", "rank": "act", "total": 1, "rows": [
    {"text": "GL-07 casing pressure is low", "note": "high, kim has it", "at": "2027-01-02T00:33:53Z", "tone": "bad",
     "to": {"kind": "case", "id": "case_01MB9X2DH6T4PFKDAQHEF57MVR"}}]},
  {"id": "details", "title": "Details", "rank": "reference", "total": 1, "rows": [
    {"label": "Install date", "text": "2019-04-12", "note": "sap; maximo says 2019-05-02", "tone": "warning"}]}
]}
```

## Who has which

| Piece | Cards |
|---|---|
| Lattice | Where it is, what is in it, what it is connected to, and its details with the source of each |
| Dispatch | Open cases, open cases about what is in it, and past cases with how each ended |
| Sigint | Open alerts about it and what is in it, its readings with what watches each, and past alerts with how a person judged them. The readings get two of the three seconds. When Lattice or the historian takes longer, they are those of the last ten minutes, each with its own time, or a card `no-readings` has `again`. The alerts are there either way |
| Helm | Commands that wait for approval and what is on hold, for it and what is in it, and its past commands with whether each was seen to work |
| Seer | What is known about it, with why a statement is in doubt, and the lessons about it |
| Dossier | What a site's setup makes of its tables, such as open work orders, spare parts and downtime ([`cards` of a table](https://areed145.github.io/dossier/reference/configuration/#the-cards-of-a-thing)), and the documents that name it |

Conn asks every piece in its config and serves them all at `GET /api/cards?entity=<id>`. A card on which a person does something, such as asking for a command or lifting a hold, Conn still draws itself, and leaves out the piece's card that says the same.

## Adding one

1. Write `cards.py` in the piece: a function that takes the thing and gives its cards, from what the piece has already. No card asks another piece.
2. Keep it quick. A person waits for the page during an alarm, and Conn gives each piece three seconds. What takes longer goes on without the question, and its card says `again`.
3. Add the card to the table above, and a test that says what is on it.
