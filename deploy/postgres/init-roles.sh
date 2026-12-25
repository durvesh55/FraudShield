#!/bin/sh
# Runs once, on the first start of an empty database volume (docker-entrypoint-initdb.d).
# Creates two roles:
#   fraudshield_owner - owns the schema, runs Alembic migrations
#   fraudshield_app   - used by the API at runtime; NOT owner, NO BYPASSRLS,
#                       so PostgreSQL Row-Level Security is always enforced.
set -eu
: "${FS_OWNER_PASSWORD:?}" "${FS_APP_PASSWORD:?}"

# Passwords go in as psql variables: :'name' quotes them, so no character in a password can become SQL.
psql -v ON_ERROR_STOP=1 -v owner_pw="$FS_OWNER_PASSWORD" -v app_pw="$FS_APP_PASSWORD" \
  --username "$POSTGRES_USER" --dbname postgres <<'EOSQL'
CREATE ROLE fraudshield_owner LOGIN NOSUPERUSER NOBYPASSRLS PASSWORD :'owner_pw';
CREATE ROLE fraudshield_app LOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE PASSWORD :'app_pw';
CREATE DATABASE fraudshield OWNER fraudshield_owner;
REVOKE ALL ON DATABASE fraudshield FROM PUBLIC;
GRANT CONNECT ON DATABASE fraudshield TO fraudshield_app;
\c fraudshield
CREATE EXTENSION IF NOT EXISTS citext;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
ALTER SCHEMA public OWNER TO fraudshield_owner;
GRANT USAGE ON SCHEMA public TO fraudshield_app;
EOSQL
