-- Local (non-Docker) database bootstrap. Run as a PostgreSQL superuser:
--   psql -h localhost -p 5440 -U postgres -v owner_pw=... -v app_pw=... -f backend/scripts/init_local_db.sql
-- Mirrors deploy/postgres/init-roles.sh. Creates the main DB and a test DB.

SELECT 'CREATE ROLE fraudshield_owner LOGIN PASSWORD ' || quote_literal(:'owner_pw')
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'fraudshield_owner') \gexec
SELECT 'CREATE ROLE fraudshield_app LOGIN NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE PASSWORD ' || quote_literal(:'app_pw')
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'fraudshield_app') \gexec

SELECT 'CREATE DATABASE fraudshield OWNER fraudshield_owner'
WHERE NOT EXISTS (SELECT 1 FROM pg_database WHERE datname = 'fraudshield') \gexec
SELECT 'CREATE DATABASE fraudshield_test OWNER fraudshield_owner'
WHERE NOT EXISTS (SELECT 1 FROM pg_database WHERE datname = 'fraudshield_test') \gexec

\c fraudshield
CREATE EXTENSION IF NOT EXISTS citext;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
ALTER SCHEMA public OWNER TO fraudshield_owner;
GRANT USAGE ON SCHEMA public TO fraudshield_app;

\c fraudshield_test
CREATE EXTENSION IF NOT EXISTS citext;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
ALTER SCHEMA public OWNER TO fraudshield_owner;
GRANT USAGE ON SCHEMA public TO fraudshield_app;
