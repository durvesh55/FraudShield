#!/bin/sh
# Runs once on first container start (docker-entrypoint-initdb.d).
# Creates two roles:
#   fraudshield_owner - owns the schema, runs Alembic migrations
#   fraudshield_app   - used by the API at runtime; NOT owner, NO BYPASSRLS,
#                       so PostgreSQL Row-Level Security is always enforced.
set -eu

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname postgres <<-EOSQL
  CREATE ROLE fraudshield_owner LOGIN PASSWORD '${FS_OWNER_PASSWORD}';
  CREATE ROLE fraudshield_app LOGIN PASSWORD '${FS_APP_PASSWORD}' NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE;
  CREATE DATABASE fraudshield OWNER fraudshield_owner;
  REVOKE ALL ON DATABASE fraudshield FROM PUBLIC;
  GRANT CONNECT ON DATABASE fraudshield TO fraudshield_app;
EOSQL

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname fraudshield <<-EOSQL
  CREATE EXTENSION IF NOT EXISTS citext;
  REVOKE CREATE ON SCHEMA public FROM PUBLIC;
  ALTER SCHEMA public OWNER TO fraudshield_owner;
  GRANT USAGE ON SCHEMA public TO fraudshield_app;
EOSQL
