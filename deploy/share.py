"""Share the demo from this Windows computer for free, through a temporary public https link.

    backend\\.venv\\Scripts\\python.exe deploy\\share.py start            press Ctrl+C to stop sharing
    ... share.py start --local                                         the same, without the public link
    ... share.py add-user EMAIL "FULL NAME" viewer                      a visitor's own sign-in (while it runs)
    ... share.py password                                              the password for admin@meridian.example
    ... share.py reset --yes                                           erase the shared demo; next start is fresh

The shared demo has its own database, files and random secrets in .devtools/share. Nothing from backend/.env or
the development database is used, so visitors never reach your working copy. Simulated data only.
"""

from __future__ import annotations

import argparse
import contextlib
import ctypes
import getpass
import hashlib
import io
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HOME = ROOT / ".devtools" / "share"
PG_BIN = ROOT / ".devtools" / "pg" / "Library" / "bin"
PGDATA, SETTINGS = HOME / "pgdata", HOME / "settings.json"
PG_PORT, API_PORT, WEB_PORT = 5441, 8021, 8090
# Pinned releases, checked against the SHA-256 that GitHub publishes for each file.
CADDY = ("https://github.com/caddyserver/caddy/releases/download/v2.11.9/caddy_2.11.9_windows_amd64.zip",
         "ad93112d335ee687100c4c9f11bced16ca590377976b7fe7883882b9e797e472")
CLOUDFLARED = ("https://github.com/cloudflare/cloudflared/releases/download/2026.12.2/cloudflared-windows-amd64.exe",
               "6957105acaf646bd45a85f651057bde93738a7124dc41d6324f8abfe530a7264")


def tool(name: str, source: tuple[str, str]) -> str:
    path = HOME / name
    if not path.exists():
        url, digest = source
        print(f"Downloading {name} ...")
        with urllib.request.urlopen(url, timeout=300) as r:
            data = r.read()
        if hashlib.sha256(data).hexdigest() != digest:
            raise SystemExit(f"{name} does not match its published checksum. Nothing was installed")
        if url.endswith(".zip"):
            data = zipfile.ZipFile(io.BytesIO(data)).read(name)
        path.write_bytes(data)
    return str(path)


def settings() -> dict[str, str]:
    if not SETTINGS.exists():
        HOME.mkdir(parents=True, exist_ok=True)
        names = ("root", "owner", "app", "jwt", "encryption")
        SETTINGS.write_text(json.dumps({n: secrets.token_hex(32) for n in names} |
                                       {"demo": f"Demo-{secrets.token_hex(10)}"}), encoding="utf-8")
    return json.loads(SETTINGS.read_text(encoding="utf-8"))


def environment(s: dict[str, str]) -> dict[str, str]:
    """Every FS_ setting is given here, because the API would fill gaps from backend/.env."""
    def db(role: str) -> str:
        return f"postgresql+asyncpg://fraudshield_{role}:{s[role]}@127.0.0.1:{PG_PORT}/fraudshield"

    clean = {k: v for k, v in os.environ.items() if not k.upper().startswith("FS_")}
    return clean | {
        "FS_ENV": "demo", "FS_DATABASE_URL": db("app"), "FS_DATABASE_ADMIN_URL": db("owner"),
        "FS_REDIS_URL": "memory://", "FS_JWT_SECRET": s["jwt"], "FS_ENCRYPTION_KEY": s["encryption"],
        "FS_COOKIE_SECURE": "true", "FS_ALLOW_REGISTRATION": "false", "FS_SMTP_HOST": "", "FS_CORS_ORIGINS": "[]",
        "FS_DATA_DIR": str(HOME / "data"), "FS_SEED_DEMO_PASSWORD": s["demo"]}


def pg_ctl(*args: str, check: bool = True) -> int:
    return subprocess.run([str(PG_BIN / "pg_ctl.exe"), "-D", str(PGDATA), *args], check=check,
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode


def backend(env: dict[str, str], *args: str) -> None:
    subprocess.run([sys.executable, *args], cwd=ROOT / "backend", env=env, check=True)


def start_database(s: dict[str, str]) -> None:
    if not (PGDATA / "PG_VERSION").exists():
        print("Creating a separate database for sharing ...")
        pwfile = HOME / "pw.tmp"
        pwfile.write_text(s["root"], encoding="ascii")
        try:
            subprocess.run([str(PG_BIN / "initdb.exe"), "-D", str(PGDATA), "-U", "postgres", "-A", "scram-sha-256",
                            "-E", "UTF8", "--locale=C", f"--pwfile={pwfile}"], check=True, stdout=subprocess.DEVNULL)
        finally:
            pwfile.unlink()
    if pg_ctl("status", check=False):
        pg_ctl("-l", str(HOME / "pg.log"), "-o", f"-p {PG_PORT} -c listen_addresses=127.0.0.1", "-w", "start")
    subprocess.run([str(PG_BIN / "psql.exe"), "-q", "-v", "ON_ERROR_STOP=1", "-h", "127.0.0.1", "-p", str(PG_PORT),
                    "-U", "postgres", "-v", f"owner_pw={s['owner']}", "-v", f"app_pw={s['app']}", "-f",
                    str(ROOT / "backend/scripts/init_local_db.sql")], check=True, stdout=subprocess.DEVNULL,
                   env=os.environ | {"PGPASSWORD": s["root"], "PGOPTIONS": "-c client_min_messages=warning"})


def wait_for(url: str, process: subprocess.Popen) -> None:
    for _ in range(60):
        if process.poll() is not None:
            break
        with contextlib.suppress(OSError):
            urllib.request.urlopen(url, timeout=3).close()
            return
        time.sleep(1)
    raise SystemExit(f"{url} did not start. See the messages above and the logs in {HOME}")


def web_config() -> str:
    """The normal web server settings, reachable from this computer only and behind the tunnel.

    The tunnel is the only client, so the visitor's address comes from the header Cloudflare sets. Sign-in limits
    and the audit log need it. Never do this where visitors connect directly: they could send the header themselves.
    """
    text = (ROOT / "frontend/Caddyfile").read_text(encoding="utf-8")
    for old, new in (
            ("\tadmin off\n", "\tadmin off\n\tservers {\n\t\ttrusted_proxies static 127.0.0.1/32\n"
                              "\t\tclient_ip_headers Cf-Connecting-Ip\n\t}\n"),
            ("{$FS_SITE_ADDRESS:localhost} {\n", "{$FS_SITE_ADDRESS:localhost} {\n\tbind 127.0.0.1\n"),
            ("http://127.0.0.1:8081 {\n", "http://127.0.0.1:8081 {\n\tbind 127.0.0.1\n"),
            ("reverse_proxy {$FS_API_UPSTREAM:api:8000}\n", "reverse_proxy {$FS_API_UPSTREAM:api:8000} {\n"
             "\t\t\theader_up X-Forwarded-For {client_ip}\n\t\t}\n")):
        if text.count(old) != 1:
            raise SystemExit("frontend/Caddyfile has changed. Update web_config in deploy/share.py to match")
        text = text.replace(old, new)
    path = HOME / "Caddyfile"
    path.write_text(text, encoding="utf-8", newline="\n")
    return str(path)


def announce(tunnel: subprocess.Popen) -> None:
    """Prints the public address, then keeps reading so that the tunnel never blocks on a full pipe."""
    with (HOME / "tunnel.log").open("w", encoding="utf-8") as log:
        shown = False
        for line in tunnel.stdout:
            log.write(line)
            log.flush()
            if not shown and (m := re.search(r"https://(?!api\.)[a-z0-9-]+\.trycloudflare\.com", line)):
                shown = True
                print(f"\nPublic link: {m[0]}\nIt can take a minute to work, and changes each time you start sharing."
                      "\nKeep this window open. Press Ctrl+C to stop sharing.\n", flush=True)


def start(local: bool) -> None:
    s = settings()
    env = environment(s)
    caddy = tool("caddy.exe", CADDY)
    cloudflared = None if local else tool("cloudflared.exe", CLOUDFLARED)
    running: list[subprocess.Popen] = []
    try:
        start_database(s)
        backend(env, "-m", "alembic", "upgrade", "head")
        backend(env, "scripts/seed_demo.py")
        print("Building the web app ...")
        subprocess.run([shutil.which("npm") or "npm", "run", "build"], cwd=ROOT / "frontend", check=True,
                       stdout=subprocess.DEVNULL)
        api_log, web_log = (HOME / "api.log").open("w"), (HOME / "web.log").open("w")
        running.append(subprocess.Popen(
            [sys.executable, "-m", "uvicorn", "app.main:app", "--port", str(API_PORT), "--no-access-log"],
            cwd=ROOT / "backend", env=env, stdout=api_log, stderr=subprocess.STDOUT))
        wait_for(f"http://127.0.0.1:{API_PORT}/api/v1/health/ready", running[-1])
        web = f"http://127.0.0.1:{WEB_PORT}"
        running.append(subprocess.Popen(
            [caddy, "run", "--config", web_config(), "--adapter", "caddyfile"],
            env=os.environ | {"FS_SITE_ADDRESS": web, "FS_API_UPSTREAM": f"127.0.0.1:{API_PORT}",
                              "FS_WEB_ROOT": (ROOT / "frontend/dist").as_posix()},
            stdout=web_log, stderr=subprocess.STDOUT))
        wait_for(web, running[-1])
        print(f"The shared demo runs at {web} on this computer")
        print("Sign in as admin@meridian.example. For its password, run share.py password in another window")
        if cloudflared:
            running.append(subprocess.Popen(
                [cloudflared, "tunnel", "--no-autoupdate", "--url", web, "--http-host-header",
                 f"127.0.0.1:{WEB_PORT}"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                encoding="utf-8", errors="replace"))
            threading.Thread(target=announce, args=(running[-1],), daemon=True).start()
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000001)  # no automatic sleep while sharing
        while all(p.poll() is None for p in running):
            time.sleep(1)
        print(f"One of the programs stopped, so sharing has ended. See the logs in {HOME}")
    except KeyboardInterrupt:
        print("Stopping ...")
    finally:
        for p in reversed(running):  # the public link goes first
            p.terminate()
            p.wait(20)
        if (PGDATA / "PG_VERSION").exists():
            pg_ctl("-m", "fast", "-w", "stop", check=False)
        print("Sharing is off")


def reset() -> None:
    if (PGDATA / "PG_VERSION").exists() and pg_ctl("status", check=False) == 0:
        raise SystemExit("Stop sharing first, with Ctrl+C in its window")
    for path in (PGDATA, HOME / "data"):
        if path.exists():
            shutil.rmtree(path)
    SETTINGS.unlink(missing_ok=True)
    print("The shared demo is erased. The next start creates fresh data and a new password")


def main() -> None:
    parser = argparse.ArgumentParser(description="Share the FraudShield demo from this computer")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("start").add_argument("--local", action="store_true", help="do not open the public link")
    person = sub.add_parser("add-user")
    for name in ("email", "full_name", "role"):
        person.add_argument(name)
    sub.add_parser("password")
    sub.add_parser("reset").add_argument("--yes", action="store_true", required=True)
    args = parser.parse_args()
    if sys.platform != "win32":
        raise SystemExit("This script is for Windows. On a Linux server use deploy/demo.sh")
    if args.command == "start":
        start(args.local)
    elif args.command == "reset":
        reset()
    elif not SETTINGS.exists():
        raise SystemExit("Start sharing first")
    elif args.command == "password":
        print(settings()["demo"])
    else:
        password = os.environ.get("FS_ADMIN_PASSWORD") or getpass.getpass("First password for this person: ")
        result = subprocess.run(
            [sys.executable, "scripts/manage.py", "add-user", "--slug", "meridian", "--admin-email",
             "admin@meridian.example", "--email", args.email, "--full-name", args.full_name, "--role", args.role],
            cwd=ROOT / "backend", env=environment(settings()) | {"FS_ADMIN_PASSWORD": password})
        raise SystemExit(result.returncode)


if __name__ == "__main__":
    main()
