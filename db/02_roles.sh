#!/bin/sh
# Creates the read-only role that the MCP Postgres server uses.
# Runs automatically in the Postgres container after 01_schema.sql.
set -e

MCP_DB_USER="${MCP_DB_USER:-mcp_readonly}"
MCP_DB_PASSWORD="${MCP_DB_PASSWORD:-mcp_readonly}"

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
  -v mcp_user="$MCP_DB_USER" -v mcp_password="$MCP_DB_PASSWORD" <<'SQL'
SELECT format('CREATE ROLE %I LOGIN PASSWORD %L', :'mcp_user', :'mcp_password')
WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname = :'mcp_user') \gexec

SELECT format('GRANT CONNECT ON DATABASE %I TO %I', current_database(), :'mcp_user') \gexec

GRANT USAGE ON SCHEMA public TO :"mcp_user";
GRANT SELECT ON ALL TABLES IN SCHEMA public TO :"mcp_user";
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO :"mcp_user";
SQL
