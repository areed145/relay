#!/usr/bin/env bash
# Run the field stack on one machine, for its drill (stack/field/drill.py): NATS, Lattice, Relay, Dispatch, Helm,
# Seer and Conn, each from its sibling checkout's .venv (run `make install` in each first). Sigint runs inside the
# drill. Every port is the home stack's plus 100 (NATS 4223), so both stacks can run side by side. Logs and data go
# to $STACK_DIR (default /tmp/ops-os-field); `run-local.sh stop` stops what it started.
#
#   ~/src/relay/stack/field/run-local.sh
#   ~/src/sigint/.venv/bin/python ~/src/relay/stack/field/drill.py
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
RELAY_DIR="$(cd "$HERE/../.." && pwd)"
SRC="$(cd "$RELAY_DIR/.." && pwd)"
STACK_DIR="${STACK_DIR:-/tmp/ops-os-field}"
mkdir -p "$STACK_DIR"

if [[ "${1:-}" == "stop" ]]; then
  for pid in "$STACK_DIR"/*.pid; do [[ -e "$pid" ]] && kill "$(cat "$pid")" 2>/dev/null || true; rm -f "$pid"; done
  exit 0
fi

render() {
  sed -e "s#\${STACK_DIR}#$STACK_DIR#g" -e "s#\${RELAY_DIR}#$RELAY_DIR#g" -e "s#\${SRC}#$SRC#g" "$HERE/local/$1" \
    > "$STACK_DIR/$1"
}
start() {  # name, command...
  local name=$1; shift
  ( "$@" > "$STACK_DIR/$name.log" 2>&1 & echo $! > "$STACK_DIR/$name.pid" )
}
wait_for() {  # url
  for _ in $(seq 1 60); do curl -fs "$1" > /dev/null 2>&1 && return 0; sleep 0.5; done
  echo "gave up waiting for $1" >&2; return 1
}

for f in relay dispatch helm seer conn; do render "$f.yaml"; done

start nats nats-server -js -p 4223 -sd "$STACK_DIR/nats"
sleep 1
start lattice "$SRC/lattice/.venv/bin/lattice" serve --config /dev/null --port 8195 --data-dir "$STACK_DIR/lattice"
wait_for http://127.0.0.1:8195/healthz || wait_for http://127.0.0.1:8195/api/health
DRILL_PAGER_TOKEN=drill start relay "$RELAY_DIR/.venv/bin/relay" -c "$STACK_DIR/relay.yaml" serve
wait_for http://127.0.0.1:8196/healthz
start dispatch "$SRC/dispatch/.venv/bin/dispatch" -c "$STACK_DIR/dispatch.yaml" serve
wait_for http://127.0.0.1:8200/healthz
start helm "$SRC/helm/.venv/bin/helm" -c "$STACK_DIR/helm.yaml" serve
wait_for http://127.0.0.1:8202/healthz
start seer "$SRC/seer/.venv/bin/seer" -c "$STACK_DIR/seer.yaml" serve
wait_for http://127.0.0.1:8204/healthz
start conn "$SRC/conn/.venv/bin/conn" -c "$STACK_DIR/conn.yaml" serve
wait_for http://127.0.0.1:8210/healthz

# The field's asset register (the sample one) into Lattice.
"$RELAY_DIR/.venv/bin/python" "$HERE/af_register.py" --site northfield --from "$HERE/sample/af-northfield" \
  --lattice http://127.0.0.1:8195 --ontology "$HERE/lattice/field.yaml" > "$STACK_DIR/af_register.log"
echo "up: Lattice :8195, Relay :8196, Dispatch :8200, Helm :8202, Seer :8204, Conn :8210" \
  "(phone page http://127.0.0.1:8210/m/). Logs in $STACK_DIR"
