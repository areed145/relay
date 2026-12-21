#!/usr/bin/env bash
# Run the Release 1 loop on one machine, for the drill (stack/drill.py) and for trying it out: NATS, Lattice, Relay,
# Dispatch and Conn, each from its sibling checkout's .venv (run `make install` in each first). Sigint runs inside the
# drill. Logs and data go to $STACK_DIR (default /tmp/ops-os-stack); `run-local.sh stop` stops what it started.
#
#   ~/src/relay/stack/run-local.sh            # with relay, lattice, dispatch and conn cloned side by side
#   ~/src/sigint/.venv/bin/python ~/src/relay/stack/drill.py
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
RELAY_DIR="$(cd "$HERE/.." && pwd)"
SRC="$(cd "$RELAY_DIR/.." && pwd)"
STACK_DIR="${STACK_DIR:-/tmp/ops-os-stack}"
mkdir -p "$STACK_DIR"

if [[ "${1:-}" == "stop" ]]; then
  for pid in "$STACK_DIR"/*.pid; do [[ -e "$pid" ]] && kill "$(cat "$pid")" 2>/dev/null || true; rm -f "$pid"; done
  exit 0
fi

render() { sed -e "s#\${STACK_DIR}#$STACK_DIR#g" -e "s#\${RELAY_DIR}#$RELAY_DIR#g" "$HERE/local/$1" > "$STACK_DIR/$1"; }
start() {  # name, command...
  local name=$1; shift
  ( "$@" > "$STACK_DIR/$name.log" 2>&1 & echo $! > "$STACK_DIR/$name.pid" )
}
wait_for() {  # url
  for _ in $(seq 1 60); do curl -fs "$1" > /dev/null 2>&1 && return 0; sleep 0.5; done
  echo "gave up waiting for $1" >&2; return 1
}

render relay.yaml; render dispatch.yaml; cp "$HERE/local/conn.yaml" "$STACK_DIR/conn.yaml"

start nats nats-server -js -p 4222 -sd "$STACK_DIR/nats"
sleep 1
start lattice "$SRC/lattice/.venv/bin/lattice" serve --config /dev/null --port 8095 --data-dir "$STACK_DIR/lattice"
wait_for http://127.0.0.1:8095/healthz || wait_for http://127.0.0.1:8095/api/health
DRILL_HA_TOKEN=drill start relay "$RELAY_DIR/.venv/bin/relay" -c "$STACK_DIR/relay.yaml" serve
wait_for http://127.0.0.1:8096/healthz
start dispatch "$SRC/dispatch/.venv/bin/dispatch" -c "$STACK_DIR/dispatch.yaml" serve
wait_for http://127.0.0.1:8100/healthz
start conn "$SRC/conn/.venv/bin/conn" -c "$STACK_DIR/conn.yaml" serve
wait_for http://127.0.0.1:8110/healthz

# Home Assistant's registry (the sample one) into Lattice, and every producer's kinds into Relay's registry.
"$RELAY_DIR/.venv/bin/python" "$HERE/ha_registry.py" --house lake --from "$HERE/sample/ha-lake" \
  --lattice http://127.0.0.1:8095 --ontology "$HERE/lattice/home.yaml" > "$STACK_DIR/ha_registry.log"
echo "up: Lattice :8095, Relay :8096, Dispatch :8100, Conn :8110 (phone page http://127.0.0.1:8110/m/). Logs in $STACK_DIR"
