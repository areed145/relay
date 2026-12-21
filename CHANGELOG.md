# Changelog

All notable changes to Relay. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and
versions follow [Semantic Versioning](https://semver.org/).

## Unreleased

### Added

- The field stack (`stack/field/`): a gas lift field's asset register loaded into Lattice, its alarms and limits,
  all seven pieces on the home ports + 100, and a drill that replays Sigint's gas lift demo, a compressor trip that
  cascades to 24 wells, through Sigint, Dispatch, the pager, Conn, Seer and Helm.
- Console mockups: Textual mock consoles for all seven pieces, telling one gas lift compressor starvation story, in
  `tools/console_mockups/`, with screenshots on the new [Consoles](docs/ops-os/consoles.md) page. Reference only.
- Last values: `RELAY_STATE` (NATS KV) keeps each entity's live state as components, each with its source, the
  source's time, a quality and an expiry, fed from `state.routes`. Read with `relay state`, `GET /api/state`,
  `Relay.state()` and the `get_state` MCP tool (#45, #87).
- Liveness: bridges report their source online and offline, with a heartbeat, in `RELAY_SOURCES`, and say so live on
  `relay.<site>.source.online` and `.offline`. Read with `relay sources`, `GET /api/sources` and the `sources` MCP
  tool (#44).
- Quality: Home Assistant states carry `component` and `quality`; values turn `uncertain` when older than their
  expected interval or when their source is offline (#44).
- Kind schemas: `GET /api/kinds/<kind>/schema` and the `get_schema` MCP tool serve a plain JSON Schema with `$id`;
  `relay kinds --load PATH --push URL` and `relay.registry.push_kinds()` let each producer register its own kinds (#11).
- The `influxdb` bridge writes readings to the home historian (#38).
- The `notify` bridge pages phones through Home Assistant's phone app, with a link into Conn (#62).
- The Lattice resolver takes `ref: "lake/{ref}"` for namespaces that qualify names by house.
- Causation: the envelope's `causation` names the message that directly caused this one (`Relay-Causation` header,
  `relaycausation` in CloudEvents), set by `reply()` and accepted by the client, `POST /api/publish`, MCP and
  `relay pub`. The envelope page states the rule and what each piece sets.
- `GET /api/messages?correlation=` returns one chain: an alert, its case, its page and its commands (#12).
- The home stack in `stack/`: Lattice's home ontology, the Home Assistant registry loader (#46), Sigint's alarm
  records and assets, a compose file for the NUC, and `drill.py`, the end-to-end warm-freezer test (#13, #15).
- Copies of Sigint's v2 alert kinds, Lattice's kinds and `work.case.triaged` in `examples/kinds`, for the hub's strict
  registry.

### Changed

- The envelope page states the correlation rule, and which pieces follow it (#12).
- Conventions: a piece a person reaches from a phone may serve a phone page at `/m/`.
- The home deploy configs carry the `control` and `agents` domains, last values, the historian and the pager.

### Fixed

- The notify bridge's example route for Helm approvals matches `state: pending`, the field Helm sends.
