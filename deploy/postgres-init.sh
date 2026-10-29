#!/usr/bin/env bash
set -euo pipefail
# psql reads this private value from its environment, never a command-line argument.
APP_DB_PASSWORD="$(cat "$APP_DB_PASSWORD_FILE")"
export APP_DB_PASSWORD
psql --username "$POSTGRES_USER" --dbname postgres --set ON_ERROR_STOP=1 <<'SQL'
\getenv app_password APP_DB_PASSWORD
CREATE ROLE kalshi LOGIN PASSWORD :'app_password' NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT;
ALTER ROLE kalshi SET lock_timeout = '5s';
ALTER ROLE kalshi SET statement_timeout = '30s';
ALTER ROLE kalshi SET idle_in_transaction_session_timeout = '60s';
CREATE DATABASE kalshi OWNER kalshi;
SQL
unset APP_DB_PASSWORD
