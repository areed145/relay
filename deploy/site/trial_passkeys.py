"""Install a hub where people sign in with the Pocket ID that comes with Badge, stop each of the two, and then have it use another
Pocket ID that was there before.

    python deploy/site/trial_passkeys.py --relay relay:trial --sigint sigint:trial --dispatch dispatch:trial \\
        --lattice lattice:trial --helm helm:trial --seer seer:trial --conn conn:trial --badge badge:trial

It is for a throwaway machine, like ``trial_hub.py``: it needs Docker, a hub's ports with 1411, openssl, curl and about
4 GB of memory. What it makes goes when it is done. People get in with the link that ``invite`` gives. Making the passkey itself
takes a browser, and isn't tried here.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

import passkeys
import yaml
from trial import TOOL, must, run, until
from trial_alone import ROOT, Phone

PIECES = ("relay", "sigint", "dispatch", "lattice", "helm", "seer", "conn", "badge")
NAMES = ("conn.mesa.test", "id.mesa.test", "id.before.test")
NGINX = """
events {{}}
http {{
  ssl_certificate /tls/cert.pem; ssl_certificate_key /tls/key.pem;
  client_max_body_size 20m; proxy_buffer_size 32k; proxy_buffers 8 32k;
  proxy_set_header Host $host; proxy_set_header X-Forwarded-Proto https;
  server {{ listen 443 ssl; server_name conn.mesa.test; location / {{ proxy_pass http://{host}:8110; }} }}
  server {{ listen 443 ssl; server_name id.mesa.test id.before.test; location / {{ proxy_pass http://{host}:1411; }} }}
}}
"""


class Browser:
    """One person's browser, as far as this needs one: cookies, and the way from Conn to the sign-in and back."""

    https = ""  # the address of the container that answers for NAMES. It takes no port of the machine, which may be in use (#881)

    def __init__(self, top: Path, name: str) -> None:
        self.jar, self.ca = top / f"{name}.cookies", top / "tls/ca.pem"

    def __call__(self, url: str, body: Any = None) -> tuple[int, str]:
        at = [x for n in NAMES for x in ("--resolve", f"{n}:443:{self.https}")]
        send = ["-H", "Content-Type: application/json", "-H", "Origin: " + "/".join(url.split("/")[:3]), "-d", json.dumps(body)]
        got = run("curl", "-sSL", "--noproxy", "*", "--cacert", str(self.ca), "-b", str(self.jar), "-c", str(self.jar),
                  *at, "-w", "\n%{http_code}", *(send if body is not None else []), url)  # fmt: skip
        said, _, code = got.stdout.rpartition("\n")
        return int(code or 0), said or got.stderr

    def opens(self, link: str) -> None:
        """What the page behind an invitation does."""
        host, code = re.match(r"(https://[^/]+)/lc/([^?]+)", link).groups()  # type: ignore[union-attr]
        status, said = self(f"{host}/api/one-time-access-token", {"token": code})
        must(status == 200, "the link lets them in once", said)

    def who(self) -> str | None:
        self("https://conn.mesa.test/login?next=/healthz")
        status, said = self("https://conn.mesa.test/api/session")
        return json.loads(said).get("name") if status == 200 else None


def main() -> int:
    p = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    for piece in PIECES:
        p.add_argument(f"--{piece}", required=True, help=f"the image of {piece.capitalize()} to try")
    p.add_argument("--nats", default="nats:2.14.11-alpine")
    p.add_argument("--influxdb", default="influxdb:2.7.12")
    p.add_argument("--pocket-id", default="pocketid/pocket-id:v3.5.0")
    p.add_argument("--nginx", default="nginx:1.29-alpine")
    a = p.parse_args()
    top = Path(tempfile.mkdtemp(prefix="ops-os-trial-"))
    mesa, home, tls = top / "sites/mesa", top / "machine", top / "tls"
    (mesa / "setup").mkdir(parents=True)
    tls.mkdir()
    env, tool, phone = {"OPS_OS_HOME": str(home)}, [sys.executable, str(TOOL)], Phone()
    at_hub = ["docker", "compose", "-f", str(home / "mesa/compose.yaml"), "--env-file", str(home / "mesa/secrets.env")]
    proxy, before = "ops-os-trial-https", "ops-os-trial-pocket-id"

    def words() -> dict[str, str]:
        return dict(re.findall(r"(?m)^(\w+)='(.+)'$", (home / "mesa/secrets.env").read_text()))

    def invited(person: str) -> Browser:
        got = run(*tool, "invite", str(mesa), person, env=env)
        must(got.returncode == 0, f"invite gives a link for {person}", got.stderr)
        b = Browser(top, f"{person}-{time.monotonic_ns()}")
        b.opens(got.stdout.split()[0])
        return b

    def case(title: str) -> None:
        """A case that whoever is on call is paged for."""
        api = passkeys.Api("http://127.0.0.1:8100", Authorization=f"Bearer {words()['DISPATCH_TOKEN']}")
        api("POST", "/cases", {"process": "quiet-site", "title": title, "priority": "high"})

    def rang(who: str, title: str) -> Any:
        return [x for x in phone.pages if x.get("topic") == f"{who}-phone" and title in json.dumps(x)]

    try:
        gateway = json.loads(run("docker", "network", "inspect", "bridge").stdout)[0]["IPAM"]["Config"][0]["Gateway"]
        ssl = ["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "2"]
        run(*ssl, "-subj", "/CN=A trial", "-addext", "keyUsage=critical,keyCertSign,cRLSign",
            "-keyout", str(tls / "ca-key.pem"), "-out", str(tls / "ca.pem"))  # fmt: skip
        run(*ssl, "-subj", "/CN=mesa.test", "-keyout", str(tls / "key.pem"), "-out", str(tls / "cert.pem"),
            "-CA", str(tls / "ca.pem"), "-CAkey", str(tls / "ca-key.pem"),
            "-addext", "subjectAltName=" + ",".join(f"DNS:{n}" for n in NAMES),
            "-addext", "basicConstraints=critical,CA:FALSE")  # fmt: skip
        (top / "nginx.conf").write_text(NGINX.format(host=gateway))
        # Conn has to believe the certificate of this trial. A real one is believed already
        (tls / "Dockerfile").write_text(f"FROM {a.conn}\nUSER root\nCOPY ca.pem /ca.pem\nUSER conn\nENV SSL_CERT_FILE=/ca.pem\n")
        got = run("docker", "build", "-q", "-t", "ops-os-trial-conn", str(tls))
        must(got.returncode == 0, "Conn believes the trial's certificate", got.stderr)
        images = {k: str(getattr(a, k.replace("-", "_"))) for k in (*PIECES, "nats", "influxdb", "pocket-id")}
        images["conn"] = "ops-os-trial-conn"
        shutil.copy(ROOT / "drill/pad/hub/dispatch.yaml", mesa / "setup/dispatch.yaml")
        (mesa / "site.yaml").write_text(yaml.safe_dump({"site": "mesa", "dispatch": "setup/dispatch.yaml"}))
        (mesa / "bundle.yaml").write_text(yaml.safe_dump({"images": images}))

        answers = ["3", "mesa", "field", "5", "own", "2", f"http://{gateway}:{phone.port}", "jo,sam", "jo-phone", "sam-phone", "",
                   "https://conn.mesa.test", "", "2", "https://id.mesa.test", "", "none", "yes", ""]  # fmt: skip
        got = run(*tool, "setup", str(mesa), said="\n".join(answers), env=env)
        must(got.returncode == 0, "the hub runs, with Badge and Pocket ID", got.stdout + got.stderr)
        must("Made an account for jo, sam" in got.stdout, "with an account for each person", got.stdout)
        must("Nobody can sign in yet" in got.stdout, "and says that nothing leads to the sign-in yet", got.stdout)
        must(not any(v in got.stdout for v in words().values()), "without showing a secret")
        alias = [x for n in NAMES for x in ("--network-alias", n)]
        got = run("docker", "run", "-d", "--name", proxy, "--network", "ops-os-mesa_default", *alias,
                  "-v", f"{top}/nginx.conf:/etc/nginx/nginx.conf:ro", "-v", f"{tls}:/tls:ro", a.nginx)  # fmt: skip
        must(got.returncode == 0, "HTTPS is put in front", got.stderr)
        [net] = json.loads(run("docker", "inspect", proxy).stdout)[0]["NetworkSettings"]["Networks"].values()
        Browser.https = net["IPAddress"]
        until("then check finds nothing wrong", lambda: run(*tool, "check", str(mesa), env=env).returncode == 0, 30)
        got = run(*tool, "up", str(mesa), env=env)
        must(got.returncode == 0 and "Made an account" not in got.stdout, "a second up makes nobody again", got.stderr)

        jo = invited("jo")
        must(jo.who() == "jo", "Jo is in Conn by signing in")
        status, said = jo("https://conn.mesa.test/api/panels/health")
        must(status == 200, "and sees it", said)
        must(Browser(top, "nobody").who() is None, "nobody else gets in")
        badge = passkeys.Api("http://127.0.0.1:8112", Authorization=f"Bearer {words()['BADGE_TOKEN']}")
        listed = {x["name"]: x["made_up"] for x in badge("GET", "/api/actors")["items"]}
        must(listed == {"jo": False, "sam": False}, "Badge has both, as real people", json.dumps(listed))

        run(*at_hub, "stop", "badge", "pocket-id")
        case("While both are stopped")
        until("with Badge and Pocket ID stopped, Jo's phone rings", lambda: rang("jo", "While both are stopped"), 60)
        status, said = jo("https://conn.mesa.test/api/session")
        must(status == 200 and json.loads(said)["name"] == "jo", "and whoever is signed in stays in", said)
        run(*at_hub, "start", "pocket-id")
        until("with only Badge stopped, people sign in", lambda: not run(*tool, "invite", str(mesa), "sam", env=env).returncode)
        must(invited("sam").who() == "sam", "as themselves")
        run(*at_hub, "start", "badge")
        until("Badge is back", lambda: run("curl", "-sf", "--noproxy", "*", "http://127.0.0.1:8112/healthz").returncode == 0, 60)

        badge("POST", "/api/actors/jo/switch-off", {"by": "sam"})
        time.sleep(35)  # Dispatch asks every 30 s
        case("While Jo is off")
        until("with Jo switched off in Badge, Sam's phone rings", lambda: rang("sam", "While Jo is off"), 60)
        must(not rang("jo", "While Jo is off"), "and Jo's doesn't")
        badge("POST", "/api/actors/jo/switch-on", {"by": "sam"})

        said_now = yaml.safe_load((mesa / "bundle.yaml").read_text())
        plain = {k: v for k, v in said_now.items() if k != "sign_in"}
        plain["images"] = {k: v for k, v in images.items() if k not in passkeys.PIECES}
        (mesa / "bundle.yaml").write_text(yaml.safe_dump(plain))
        got = run(*tool, "up", str(mesa), env=env)
        must(got.returncode == 0 and "CONN_TOKEN_JO" in got.stdout, "without sign_in everybody has a word again", got.stderr)
        conn = passkeys.Api("http://127.0.0.1:8110", Authorization=f"Bearer {words()['CONN_TOKEN_JO']}")
        must(conn("GET", "/api/info")["person"] == "jo", "and gets in with it")

        # a Pocket ID that was there before, with a person and a client that somebody made by hand
        got = run("docker", "run", "-d", "--name", before, "-p", "1411:1411", "-e", "APP_URL=https://id.before.test",
                  "-e", "ENCRYPTION_KEY=a-key-for-a-trial-0123456789",
                  "-e", "STATIC_API_KEY=a-key-for-a-trial", a.pocket_id)  # fmt: skip
        theirs = passkeys.Api("http://127.0.0.1:1411/api", **{"X-API-Key": "a-key-for-a-trial"})
        well = ["docker", "exec", before, "/app/pocket-id", "healthcheck"]
        until("another Pocket ID was there before", lambda: not run(*well).returncode)
        client = theirs("POST", "/admin/clients", {
            "name": "Conn", "callbackURLs": ["https://conn.mesa.test/login/callback"], "logoutCallbackURLs": [],
            "isPublic": False, "pkceEnabled": True, "skipConsent": True})["id"]  # fmt: skip
        secret = theirs("POST", f"/admin/clients/{client}/secrets", {})["secret"]
        ids = {n: theirs("POST", "/admin/users", {"username": n, "displayName": n, "email": f"{n}@example.com"})["id"]
               for n in ("jo", "sam")}  # fmt: skip
        answers[-6:] = ["3", "https://id.before.test", client, "yes", "", "none", "yes", secret, ""]
        plain["images"] = {k: v for k, v in images.items() if k != "pocket-id"}
        (mesa / "bundle.yaml").write_text(yaml.safe_dump(plain))
        got = run(*tool, "setup", str(mesa), said="\n".join(answers), env=env)
        told = got.returncode == 0 and "Badge doesn't know jo, sam yet" in got.stdout
        must(told, "the hub uses it, and says what is left to do", got.stdout + got.stderr)  # fmt: skip
        must("pocket-id" not in run(*at_hub, "ps", "--services").stdout, "with none of its own")
        code = theirs("POST", f"/admin/users/{ids['jo']}/one-time-access-token", {"ttl": "5m"})["token"]
        b = Browser(top, "before")
        b.opens(f"https://id.before.test/lc/{code}")
        must(b.who() == "jo", "Jo is in Conn with the sign-in that was there")
        token = next(v for k, v in words().items() if k.startswith("BADGE_PEOPLE_TOKEN_"))
        sends = theirs("POST", "/admin/scim/service-provider", {"endpoint": f"http://{gateway}:8112/scim/v2", "clientId": client,
                                                               "token": token})  # fmt: skip
        theirs("POST", f"/admin/scim/service-provider/{sends['id']}/sync")
        got = run(*tool, "up", str(mesa), env=env)
        must(got.returncode == 0 and "doesn't know" not in got.stdout, "it told Badge who there is", got.stdout + got.stderr)
        must("badge" in yaml.safe_load((home / "mesa/dispatch.yaml").read_text()), "so Dispatch goes by Badge's list")
        case("With the other one")
        until("and Jo's phone rings", lambda: rang("jo", "With the other one"), 60)
        print("everything passed")
    except (SystemExit, AssertionError, OSError):
        print(run(*at_hub, "logs", "--tail", "15").stdout[-16000:], file=sys.stderr)
        raise
    finally:
        phone.srv.shutdown()
        if not os.environ.get("KEEP"):
            run("docker", "rm", "-f", "-v", proxy, before)
            run(*at_hub, "down", "-v", "--timeout", "3")
            run("docker", "volume", "rm", "ops-os-mesa_pocket-id-data", "ops-os-mesa_badge-data")
            run("docker", "image", "rm", "ops-os-trial-conn")
            shutil.rmtree(top, ignore_errors=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
