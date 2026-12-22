#!/usr/bin/env bash
# Work on the seven Ops OS repos side by side: clone them, keep them current, install them, and run a Make target or
# a drill across all seven. The VS Code workspace's tasks (ops-os.code-workspace, beside the seven) call this.
#
#   tools/ops-os.sh setup            # clone what's missing, pull, install every venv, write the workspace
#   tools/ops-os.sh status           # branch, local changes, and how far behind origin each repo is
#   tools/ops-os.sh each test        # make test in all seven (any Make target: lint, types, docs, check ...)
#   tools/ops-os.sh drill tower      # one drill; `drill all` for the five, `drill tower --keep` to leave it up
#   tools/ops-os.sh onboard DIR      # send a site's folder to every piece; --check to only ask them
#
# On a machine with none of them yet, from the folder that should hold the seven:
#
#   curl -fsSL https://raw.githubusercontent.com/areed145/relay/main/tools/ops-os.sh | bash -s -- setup
#
# The folder is the one that holds this repo when the script runs from a checkout, else OPS_OS_ROOT, else the
# current folder. Written for the bash 3.2 that macOS ships. See https://areed145.github.io/relay/how-to/workspace/.
set -o pipefail

PIECES="lattice relay sigint dispatch helm seer conn"
OWNER="${OPS_OS_OWNER:-areed145}"

here="${BASH_SOURCE[0]:-}"
if [ -z "${OPS_OS_ROOT:-}" ] && [ -n "$here" ] && [ -f "$here" ] && [ "$(basename "$(cd "$(dirname "$here")/.." && pwd)")" = relay ]; then
  OPS_OS_ROOT="$(cd "$(dirname "$here")/../.." && pwd)"
fi
FROM="$PWD" # where a folder named on the command line is
ROOT="${OPS_OS_ROOT:-$PWD}"
cd "$ROOT" || exit 1

say() { printf '\033[1m== %s\033[0m\n' "$*"; }
warn() { printf '\033[33m! %s\033[0m\n' "$*" >&2; }

usage() {
  sed -n '2,16p' "${BASH_SOURCE[0]:-/dev/null}" 2>/dev/null | sed 's/^# \{0,1\}//'
  cat <<EOF

Commands:
  setup               clone, pull, install, write the workspace, then sync --check
  workspace [--check] write ops-os.code-workspace beside the seven, from relay/tools/sync_devkit.py
  clone               clone any of the seven missing from $ROOT, then pull
  pull                fetch every repo; fast-forward the ones on a clean main
  status              one line per repo
  install [--missing] make install in each (creates .venv), and relay into Sigint's venv (the drills run there);
                      --missing: only the repos with no venv yet
  sync [--check]      write the dev kit from relay/tools/devkit into all seven, and the workspace
                      (--check: report drift only)
  each TARGET...      make TARGET... in each repo; keeps going and lists the ones that failed
  drill NAME|all ...  run relay/drill/NAME/drill.py with Sigint's venv; extra arguments go to the drill
  onboard DIR [--check]
                      send a site's folder to every piece, at the addresses in RELAY_URL, LATTICE_URL and so on
  open                open the workspace in VS Code
EOF
}

default_branch() {
  git -C "$1" symbolic-ref --quiet --short refs/remotes/origin/HEAD 2>/dev/null | sed 's|^origin/||' || true
}

clone() {
  for r in $PIECES; do
    if [ -d "$r/.git" ]; then
      continue
    elif [ -e "$r" ]; then
      warn "$r exists but isn't a git checkout; left alone"
    elif command -v gh >/dev/null && gh auth status >/dev/null 2>&1; then
      say "clone $r" && gh repo clone "$OWNER/$r" "$r"
    else
      say "clone $r" && git clone "https://github.com/$OWNER/$r.git" "$r"
    fi
  done
  pull
}

pull() {
  for r in $PIECES; do
    [ -d "$r/.git" ] || { warn "$r: not cloned (run clone)"; continue; }
    git -C "$r" fetch --quiet --prune origin || { warn "$r: fetch failed"; continue; }
    main="$(default_branch "$r")"
    main="${main:-main}"
    branch="$(git -C "$r" branch --show-current)"
    if [ "$branch" != "$main" ]; then
      echo "$r: on $branch, left alone (origin/$main fetched)"
    elif [ -n "$(git -C "$r" status --porcelain)" ]; then
      echo "$r: local changes on $main, left alone"
    elif git -C "$r" merge --quiet --ff-only "origin/$main" >/dev/null 2>&1; then
      echo "$r: $main at $(git -C "$r" log -1 --format='%h %s')"
    else
      warn "$r: $main has commits origin/$main doesn't; left alone"
    fi
  done
  return 0
}

status() {
  for r in $PIECES; do
    [ -d "$r/.git" ] || { printf '%-9s not cloned\n' "$r"; continue; }
    branch="$(git -C "$r" branch --show-current)"
    main="$(default_branch "$r")"
    behind="$(git -C "$r" rev-list --count "HEAD..origin/${main:-main}" 2>/dev/null || echo '?')"
    changes="$(git -C "$r" status --porcelain | wc -l | tr -d ' ')"
    venv="no venv"
    [ -x "$r/.venv/bin/python" ] && venv="venv"
    printf '%-9s %-40s %3s behind origin/%s  %3s changed  %s\n' "$r" "$branch" "$behind" "${main:-main}" "$changes" "$venv"
  done
}

install() {
  missing_only=""
  [ "${1:-}" = --missing ] && missing_only=1
  if ! command -v uv >/dev/null && ! python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))' 2>/dev/null; then
    warn "needs uv (brew install uv) or a python3 of 3.11 or later; macOS's own python3 is older"
    return 1
  fi
  failed=""
  for r in $PIECES; do
    [ -d "$r" ] || { warn "$r: not cloned"; failed="$failed $r"; continue; }
    if [ -n "$missing_only" ] && [ -x "$r/.venv/bin/$r" ]; then
      echo "$r: venv in place"
      continue
    fi
    say "$r: make install"
    make -C "$r" install || failed="$failed $r"
  done
  if [ -x sigint/.venv/bin/python ] && [ -d relay ] \
    && { [ -z "$missing_only" ] || ! sigint/.venv/bin/python -c 'import relay' 2>/dev/null; }; then
    say "relay into Sigint's venv (the drills run there)"
    uv pip install -q -p sigint/.venv/bin/python -e relay 2>/dev/null \
      || sigint/.venv/bin/python -m pip install -q -e relay || failed="$failed sigint+relay"
  fi
  command -v nats-server >/dev/null || warn "nats-server isn't on the PATH: Relay's tests and the drills need it (brew install nats-server)"
  [ -z "$failed" ] || { warn "install failed in:$failed"; return 1; }
}

python_for_tools() {
  if [ -x relay/.venv/bin/python ]; then echo relay/.venv/bin/python; else echo python3; fi
}

sync() {
  [ -d relay ] || { warn "relay isn't cloned"; return 1; }
  "$(python_for_tools)" relay/tools/sync_devkit.py --siblings "$@"
}

workspace() {
  [ -d relay ] || { warn "relay isn't cloned"; return 1; }
  "$(python_for_tools)" relay/tools/sync_devkit.py --workspace "$@"
}

each() {
  [ $# -gt 0 ] || { warn "each needs a Make target, such as test"; return 2; }
  failed=""
  for r in $PIECES; do
    [ -d "$r" ] || { warn "$r: not cloned"; failed="$failed $r"; continue; }
    say "$r: make $*"
    make -C "$r" "$@" || failed="$failed $r"
  done
  if [ -n "$failed" ]; then
    warn "make $* failed in:$failed"
    return 1
  fi
  say "make $* passed in all seven"
}

drills() {
  for d in relay/drill/*/drill.py; do
    [ -f "$d" ] && basename "$(dirname "$d")"
  done
}

drill() {
  name="${1:-}"
  [ -n "$name" ] || { warn "drill needs a name: all $(drills | tr '\n' ' ')"; return 2; }
  shift
  if [ "$name" != all ] && [ ! -f "relay/drill/$name/drill.py" ]; then
    warn "no drill named $name: all $(drills | tr '\n' ' ')"
    return 2
  fi
  [ -x sigint/.venv/bin/python ] || { warn "Sigint's venv is missing: run install first"; return 1; }
  command -v nats-server >/dev/null || { warn "nats-server isn't on the PATH"; return 1; }
  if [ "$name" != all ]; then
    sigint/.venv/bin/python "relay/drill/$name/drill.py" "$@"
    return
  fi
  failed=""
  for d in $(drills); do
    say "drill $d"
    sigint/.venv/bin/python "relay/drill/$d/drill.py" "$@" || failed="$failed $d"
  done
  [ -z "$failed" ] || { warn "drills failed:$failed"; return 1; }
  say "every drill passed"
}

onboard() {
  [ $# -gt 0 ] || { warn "onboard needs the site's folder"; return 2; }
  [ -x relay/.venv/bin/python ] || { warn "Relay's venv is missing: run install first"; return 1; }
  (cd "$FROM" && "$ROOT/relay/.venv/bin/python" "$ROOT/relay/tools/onboard.py" "$@")
}

open_workspace() {
  if command -v code >/dev/null; then
    code ops-os.code-workspace
  else
    echo "Open $ROOT/ops-os.code-workspace in VS Code (File > Open Workspace from File)."
  fi
}

cmd="${1:-help}"
[ $# -gt 0 ] && shift
case "$cmd" in
  setup)
    clone && install && workspace && sync --check
    rc=$?
    echo
    echo "Open the workspace: code $ROOT/ops-os.code-workspace"
    exit $rc
    ;;
  clone) clone ;;
  pull) pull ;;
  status) status ;;
  install) install "$@" ;;
  sync) sync "$@" && { [ "${1:-}" = --check ] || workspace; } ;;
  workspace) workspace "$@" ;;
  each) each "$@" ;;
  drill) drill "$@" ;;
  drills) drills ;;
  onboard) onboard "$@" ;;
  open) open_workspace ;;
  help | -h | --help) usage ;;
  *)
    usage
    exit 2
    ;;
esac
