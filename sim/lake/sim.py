"""Run the lake house's setup off the lake, on a clock that runs faster.

    python3 sim/lake/sim.py                 # build, start, run door.py inside, stop
    python3 sim/lake/sim.py --day           # a day of trouble (day.py) in its place: over an hour, or 36 min at --rate 40
    python3 sim/lake/sim.py --day outages   # the same with pieces, Home Assistant and the whole server going down
    python3 sim/lake/sim.py --rate 10       # ten times as fast as real time (default 20)
    python3 sim/lake/sim.py --keep          # leave it running afterwards
    python3 sim/lake/sim.py --no-build      # with the images of the last run

It needs Docker and the seven repos side by side, and only the standard library. See README.md.
"""

from __future__ import annotations

import argparse
import os
import secrets
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
RUN = HERE / ".run"  # not in Git: made-up tokens, the compiled clock, the logs
# The name is given here too: COMPOSE_PROJECT_NAME would win over the file's, and `down --volumes` would empty that project.
COMPOSE = ["docker", "compose", "-p", "ops-os-sim", "-f", str(HERE / "compose.yaml")]
DAY = 86400
TOKENS = [
    *("RELAY_NATS_PASSWORD", "LAKE_NATS_PASSWORD", "LEAF_NATS_PASSWORD", "SYS_NATS_PASSWORD"),
    *("RELAY_TOKEN", "LATTICE_TOKEN", "DISPATCH_TOKEN", "CONN_TOKEN", "LAKE_HA_TOKEN", "INFLUX_TOKEN", "INFLUX_PASSWORD"),
]


def run(*cmd: str, env: dict[str, str] | None = None) -> None:
    subprocess.run(cmd, check=True, env=env)


def environment(rate: float, start: int) -> dict[str, str]:
    """What the lake's env files hold, made up for this run. A password starts with a letter, as NATS needs."""
    env = {name: f"sim{secrets.token_hex(16)}" for name in TOKENS}
    env["DISPATCH_NATS_PASSWORD"] = env["LAKE_NATS_PASSWORD"]
    # It starts a day ago and must not reach the present: NATS stamps messages with real time, and a piece that asks it
    # for what came since a simulated time gets all of it only while that time is behind the real one.
    env["LAKE_PIECES_AFTER"] = "10m"  # a piece starts in real time, and at 60 times two minutes are two seconds
    ports = {"lattice": 8095, "sigint": 8000, "dispatch": 8100, "conn": 8110}  # one network, and no port on this machine
    env |= {f"LAKE_{name.upper()}_URL": f"http://{name}:{port}" for name, port in ports.items()}
    env |= {"FASTCLOCK_RATE": f"{rate:g}", "FASTCLOCK_REAL": str(start), "FASTCLOCK_SIM": str(start - DAY)}
    return env


def build(rebuild: bool) -> None:
    if rebuild:
        run(*COMPOSE, "build", "relay", "lattice", "sigint", "dispatch", "conn")
    flags = ["-O2", "-Wall", "-Wextra", "-Werror", "-shared", "-fPIC", "-o", "/run-dir/fastclock.so", "/src/fastclock.c", "-ldl"]
    mounts = ["-v", f"{HERE}:/src:ro", "-v", f"{RUN}:/run-dir"]
    run("docker", "run", "--rm", "--network", "none", *mounts, "buildpack-deps:bookworm", "cc", *flags)


def live(script: list[str]) -> int:
    """Run the script inside. It can't reach Docker, so it asks for a piece to be stopped or started with a line of its own:
    ``@kill nats relay`` or ``@start nats relay``. A kill is what a power cut is: nothing gets to finish."""
    inside = [*COMPOSE, "run", "--rm", "--no-deps", "-T", "person", "python", *script]
    with subprocess.Popen(inside, stdout=subprocess.PIPE, text=True) as person:
        assert person.stdout
        for line in person.stdout:
            if line.startswith("@"):
                action, *pieces = line[1:].split()
                assert action in ("kill", "start"), line
                r = subprocess.run([*COMPOSE, action, *pieces], capture_output=True, text=True)
                if r.returncode:
                    person.kill()
                    raise SystemExit(f"couldn't {action} {' '.join(pieces)}: {r.stderr}")
            else:
                print(line, end="", flush=True)
    return person.returncode


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--rate", type=float, default=20, help="simulated seconds in a real one (default 20)")
    p.add_argument("--day", nargs="?", const="trouble", choices=["trouble", "outages"], help="live through one of day.py's days")
    p.add_argument("--keep", action="store_true", help="leave it running afterwards")
    p.add_argument("--no-build", action="store_true", help="use the images of the last run")
    a = p.parse_args()
    if a.rate <= 0:
        p.error("--rate must be more than 0")
    # compose reads the same file, and a token in this shell would win over it
    for name in [*TOKENS, *(n for n in os.environ if n.startswith(("LAKE_", "FASTCLOCK_", "ENTITY_SERVICE")))]:
        os.environ.pop(name, None)
    RUN.mkdir(exist_ok=True)
    settings = RUN / "sim.env"
    settings.write_text("".join(f"{k}={v}\n" for k, v in environment(a.rate, int(time.time())).items()))
    run(*COMPOSE, "--profile", "*", "down", "--volumes", "--remove-orphans")
    build(not a.no_build)
    settings.write_text("".join(f"{k}={v}\n" for k, v in environment(a.rate, int(time.time())).items()))
    code = 1
    try:
        run(*COMPOSE, "up", "-d", "--no-build", "nats", "influxdb", "homeassistant", "host", "lattice", "relay")
        # as at the lake: Lattice has the house before Sigint looks for its sensors
        for tries in range(20, -1, -1):
            if subprocess.run([*COMPOSE, "run", "--rm", "--no-deps", "ha-registry"], capture_output=tries > 0).returncode == 0:
                break
            if not tries:
                raise SystemExit("the house's registries didn't reach Lattice")
            time.sleep(1)
        run(*COMPOSE, "up", "-d", "--no-build", "sigint", "dispatch", "conn")
        code = live(["/sim/day.py", a.day] if a.day else ["/sim/door.py"])
    finally:
        with (RUN / "log.txt").open("w") as f:
            subprocess.run([*COMPOSE, "logs", "--no-color", "--timestamps"], stdout=f, stderr=subprocess.STDOUT)
        print(f"every piece's log is in {RUN / 'log.txt'}")
        if a.keep:
            print("left running. Stop it with:", " ".join(COMPOSE), "--profile '*' down --volumes")
        else:
            run(*COMPOSE, "--profile", "*", "down", "--volumes")
    return code


if __name__ == "__main__":
    sys.exit(main())
