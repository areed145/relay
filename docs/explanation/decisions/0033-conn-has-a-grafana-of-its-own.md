# 33. Conn has a Grafana of its own for charts

Accepted January 2027. Issue: [#729](https://github.com/areed145/relay/issues/729).

## Context

Conn lists what the pieces know and charts a few readings, but has no place for views that a site makes for itself. The homes have such views in a Grafana of their own,
called Trends, apart from Ops OS. Adam asked for Conn to start its own Grafana, and for the homes' views to move there when it is ready.

## Decision

- **Grafana draws the views, and it is adopted.** It runs unchanged beside Conn, as the historian runs beside Sigint. It is optional, and isn't a piece of Ops OS: no events, no
  ids, no alarms.
- **It is at `/charts/` of Conn's own address.** Only Conn reaches it. Conn lets in whoever it would let in anyway, to look, and passes the request on without the person's
  sign-in. So there is no second sign-in, no second address, and a chart in a frame on Conn's page works.
- **Its views ask Conn's API, from the browser.** A small data source of Ops OS's own does that, with the sign-in of whoever is looking. Each person sees what Conn would show
  them, and Grafana holds no key.
- **Views are files of the site.** Nothing is kept in Grafana, so Conn still owns no data.
- **A number that an alarm or a case uses isn't worked out there.** Sigint does that, or a method in Seer.

## Consequences

- One more container at a site that wants charts, at about 300 MB.
- A view reaches what Conn's API gives: for readings the last 31 days, from Sigint ([#674](https://github.com/areed145/relay/issues/674)).
- A site can add another data source, such as its historian. Whoever Conn lets in can then ask that for anything it has.
- Conn passes web requests on for the first time. It does so for this one address, and to nothing else.
- Grafana's live updates are off, because Conn doesn't pass WebSockets on to it. Views ask again every minute.

## Alternatives

- **Grafana at an address of its own, beside Conn.** It needs its own route, its own sign-in and leave to be framed, and a widget is blank when that sign-in has run out.
- **Reading Sigint with a key that Grafana holds.** Anyone who can open Grafana could ask for any project's readings.
- **Charts drawn by Conn itself.** It would mean building again what Grafana does, and the homes' views couldn't move.
