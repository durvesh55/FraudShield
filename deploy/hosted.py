"""Prepares the Neon database for the free hosted demo on Render. Run on the Windows development computer.

    backend\\.venv\\Scripts\\python.exe deploy\\hosted.py load              build the demo data and copy it to Neon
    ... hosted.py load --replace                                          the same again, with fresh dates; erases visitors
    ... hosted.py add-user EMAIL "FULL NAME" viewer                        a visitor's own sign-in
    ... hosted.py password                                                the password for admin@meridian.example

`load` asks for the Neon connection string, uses it once and does not save it. The data is built in a throwaway local
database first, because scoring thousands of events over the internet would take hours. Secrets stay in
.devtools/hosted; render.env there holds the two values Render needs. Simulated data only.
"""

from __future__ import annotations

import argparse
import getpass
import os
import re
import shutil
import subprocess
import sys
from urllib.parse import unquote, urlsplit

import certifi
import share

share.HOME = share.ROOT / ".devtools" / "hosted"
share.PGDATA, share.SETTINGS, share.PG_PORT = share.HOME / "pgdata", share.HOME / "settings.json", 5442
HOST_FILE, RENDER_ENV, DUMP = share.HOME / "neon-host.txt", share.HOME / "render.env", share.HOME / "demo.dump"
CA = os.environ.get("PGSSLROOTCERT") or certifi.where()

# Runs as the Neon project's own admin. Passwords arrive through the environment, not the command line.
ROLES = r"""
\getenv owner_pw FS_OWNER_PW
\getenv app_pw FS_APP_PW
SELECT 'CREATE ROLE fraudshield_owner LOGIN' WHERE NOT EXISTS
  (SELECT 1 FROM pg_roles WHERE rolname = 'fraudshield_owner') \gexec
SELECT 'CREATE ROLE fraudshield_app LOGIN' WHERE NOT EXISTS
  (SELECT 1 FROM pg_roles WHERE rolname = 'fraudshield_app') \gexec
ALTER ROLE fraudshield_owner PASSWORD :'owner_pw';
ALTER ROLE fraudshield_app PASSWORD :'app_pw';
GRANT fraudshield_owner TO CURRENT_USER;
DROP DATABASE IF EXISTS fraudshield WITH (FORCE);
CREATE DATABASE fraudshield OWNER fraudshield_owner;
REVOKE ALL ON DATABASE fraudshield FROM PUBLIC;
GRANT CONNECT ON DATABASE fraudshield TO fraudshield_app;
"""
COUNTS = ("SELECT (SELECT count(*) FROM transactions), (SELECT count(*) FROM alerts), (SELECT count(*) FROM audit_logs), "
          "(SELECT count(*) FROM stored_files), (SELECT count(*) FROM users)")


def pg(program: str, env: dict[str, str], *args: str, script: str | None = None) -> str:
    r = subprocess.run([str(share.PG_BIN / f"{program}.exe"), *args], env=os.environ | env, input=script,
                       capture_output=True, text=True, encoding="utf-8")
    if r.returncode:
        raise SystemExit(f"{program} failed:\n{r.stderr.strip()}")
    return r.stdout.strip()


def query(env: dict[str, str], sql: str) -> str:
    return pg("psql", env, "-w", "-X", "-At", "-v", "ON_ERROR_STOP=1", "-c", sql)


def neon_admin() -> dict[str, str]:
    text = os.environ.get("FS_NEON_URL") or getpass.getpass("Neon connection string (it stays hidden): ")
    # Neon's page offers it as a whole psql command, so take the address out of that.
    found = re.search(r"postgres(?:ql)?://[^\s'\"]+", text)
    u = urlsplit(found[0]) if found else None
    if not u or not (u.hostname and u.username and u.password):
        raise SystemExit("That is not a connection string. It starts with postgresql:// and includes the password")
    # The pooled address does not support what the app and pg_restore need. The direct one only lacks this suffix.
    host = re.sub(r"^([^.]+)-pooler\.", r"\1.", u.hostname)
    return remote(host, unquote(u.username), unquote(u.password), u.path.strip("/") or "postgres", u.port)


def remote(host: str, user: str, password: str, database: str = "fraudshield", port: int | None = None) -> dict[str, str]:
    return {"PGHOST": host, "PGPORT": str(port or 5432), "PGUSER": user, "PGPASSWORD": password, "PGDATABASE": database,
            "PGSSLMODE": "verify-full", "PGSSLROOTCERT": CA, "PGCONNECT_TIMEOUT": "30"}


def url(role: str, s: dict[str, str]) -> str:
    return f"postgresql+asyncpg://fraudshield_{role}:{s[role]}@{HOST_FILE.read_text().strip()}/fraudshield?ssl=verify-full"


def build_locally(s: dict[str, str]) -> str:
    """Creates fresh demo data on this computer and writes it to DUMP. Returns the row counts."""
    local = {"PGHOST": "127.0.0.1", "PGPORT": str(share.PG_PORT), "PGUSER": "postgres", "PGPASSWORD": s["root"],
             "PGDATABASE": "fraudshield"}
    clear_local()
    try:
        share.start_database(s)
        env = share.environment(s) | {"FS_FILE_STORE": "database"}
        share.backend(env, "-m", "alembic", "upgrade", "head")
        share.backend(env, "scripts/seed_demo.py")
        counts = query(local, COUNTS)
        pg("pg_dump", local, "-w", "-Fc", "-f", str(DUMP))
        return counts
    finally:
        clear_local()


def clear_local() -> None:
    if (share.PGDATA / "PG_VERSION").exists():
        share.pg_ctl("-m", "fast", "-w", "stop", check=False)
    for path in (share.PGDATA, share.HOME / "data"):
        if path.exists():
            shutil.rmtree(path)


def load(replace: bool) -> None:
    admin = neon_admin()
    if int(query(admin, "SHOW server_version_num")) < 170000:
        raise SystemExit("Create the Neon project with PostgreSQL 17 or newer")
    if query(admin, "SELECT 1 FROM pg_database WHERE datname = 'fraudshield'") and not replace:
        raise SystemExit("This Neon project already has a fraudshield database. To erase it and start afresh, "
                         "run: hosted.py load --replace")
    s = share.settings()
    expected = build_locally(s)
    print("Copying to Neon ...")
    try:
        pg("psql", admin | {"FS_OWNER_PW": s["owner"], "FS_APP_PW": s["app"]}, "-w", "-X", "-q", "-v", "ON_ERROR_STOP=1",
           script=ROLES)
        owner = remote(admin["PGHOST"], "fraudshield_owner", s["owner"], port=int(admin["PGPORT"]))
        # The tables belong to the role that restores them. Their policies start to apply after the data is in.
        pg("pg_restore", owner, "-w", "-d", "fraudshield", "--no-owner", "--no-comments", "--exit-on-error",
           "--single-transaction", str(DUMP))
    finally:
        DUMP.unlink(missing_ok=True)
    check(admin | {"PGDATABASE": "fraudshield"}, owner, owner | {"PGUSER": "fraudshield_app", "PGPASSWORD": s["app"]}, expected)
    HOST_FILE.write_text(admin["PGHOST"] + (f":{admin['PGPORT']}" if admin["PGPORT"] != "5432" else ""))
    RENDER_ENV.write_text(f"FS_DATABASE_URL={url('app', s)}\nFS_ENCRYPTION_KEY={s['encryption']}\n", encoding="utf-8")
    print(f"Done. The two values for Render are in {RENDER_ENV}\nKeep that file private.")


def check(admin: dict[str, str], owner: dict[str, str], app: dict[str, str], expected: str) -> None:
    """The copy must be complete, and as closed to the app as the original."""
    got = query(admin, COUNTS)
    unsafe = query(owner, "SELECT count(*) FROM pg_roles WHERE rolname IN ('fraudshield_owner', 'fraudshield_app') "
                          "AND (rolsuper OR rolbypassrls OR rolcreaterole OR rolcreatedb)")
    open_tables = query(owner, "SELECT count(*) FROM pg_class c WHERE relkind = 'r' AND relnamespace = 'public'::regnamespace "
                               "AND EXISTS (SELECT 1 FROM pg_attribute WHERE attrelid = c.oid AND attname = "
                               "'organization_id') AND relname <> 'refresh_tokens' AND NOT (relrowsecurity AND relforcerowsecurity)")
    visible = query(app, "SELECT count(*) FROM transactions")
    if (got, unsafe, open_tables, visible) != (expected, "0", "0", "0"):
        raise SystemExit(f"The copy on Neon is not right, so do not use it. Expected {expected}, found {got}; "
                         f"roles {unsafe}, tables {open_tables}, visible {visible}")
    size = query(owner, "SELECT pg_size_pretty(pg_database_size(current_database()))")
    print(f"Checked: all rows arrived and each organization's data is closed off. Size: {size}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Prepare the free hosted demo on Render and Neon")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("load").add_argument("--replace", action="store_true", help="erase the demo on Neon first")
    person = sub.add_parser("add-user")
    for name in ("email", "full_name", "role"):
        person.add_argument(name)
    sub.add_parser("password")
    args = parser.parse_args()
    if sys.platform != "win32":
        raise SystemExit("This script is for the Windows development computer")
    if args.command == "load":
        load(args.replace)
    elif not HOST_FILE.exists():
        raise SystemExit("Run hosted.py load first")
    elif args.command == "password":
        print(share.settings()["demo"])
    else:
        s = share.settings()
        env = share.environment(s) | {"FS_DATABASE_URL": url("app", s), "FS_DATABASE_ADMIN_URL": url("owner", s),
                                      "PGSSLROOTCERT": CA}
        share.add_user(env, args.email, args.full_name, args.role)


if __name__ == "__main__":
    main()
