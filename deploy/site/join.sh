#!/bin/sh
# Has this machine join an Ops OS hub, as a new site. ops_os.py new-site at the hub gives the line to run:
#
#   curl -fsSL https://github.com/areed145/relay/releases/download/ops-os-<release>/join.sh | sh -s -- <hub> <code>
#
# It gets the installer of the hub's release, and what that needs, and goes on with deploy/site/ops_os.py join. Until you
# say yes there, no site is installed. https://areed145.github.io/relay/how-to/add-a-site/
set -eu
release='@RELEASE@'

yes_to() {
  printf '%s Type yes: ' "$1" > /dev/tty
  read -r said < /dev/tty
  [ "$said" = yes ]
}

main() {
  if ! (: < /dev/tty) 2> /dev/null; then
    echo 'This asks some questions, so run it at a terminal. Over SSH, use: ssh -t' >&2
    exit 1
  fi
  if [ "$(uname -s)" != Linux ]; then
    echo 'This works on Linux. Elsewhere, install the site by hand: https://areed145.github.io/relay/how-to/install-a-site/' >&2
    exit 1
  fi
  if ! command -v docker > /dev/null; then
    yes_to "Docker isn't here, and the site runs on it. Install it from get.docker.com?" || exit 1
    curl -fsSL https://get.docker.com | sh
  fi
  if ! docker info > /dev/null 2>&1; then
    echo "This user may not use Docker, or it isn't running. Run: sudo usermod -aG docker $(id -un)" >&2
    echo 'Then sign out and in again, and run the same line once more. Its code is still good.' >&2
    exit 1
  fi
  PATH="$HOME/.local/bin:$PATH"
  if ! command -v uv > /dev/null; then
    yes_to "uv isn't here, and the installer runs on it. Install it from astral.sh, for this user only?" || exit 1
    curl -LsSf https://astral.sh/uv/install.sh | sh
  fi
  at="${OPS_OS_FOLDER:-$HOME/ops-os}"
  own="$at/.installer"  # nobody works in it, so an older one can go
  rm -rf "$own.new"
  mkdir -p "$own.new"
  curl -fsSL "${OPS_OS_SOURCE:-https://github.com/areed145/relay/archive/refs/tags/ops-os-$release.tar.gz}" -o "$own.tar.gz"
  tar -xzf "$own.tar.gz" -C "$own.new" --strip-components 1
  rm -rf "$own" "$own.tar.gz"
  mv "$own.new" "$own"
  cd "$at"
  exec uv run .installer/deploy/site/ops_os.py join "$@" < /dev/tty
}

main "$@"  # at the end, so that half a file does nothing
