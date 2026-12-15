#!/bin/sh
# Run once in the official image, only when the data directory is empty.
set -eu
psql --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" --set ON_ERROR_STOP=1 <<'SQL'
\getenv client_password SVERKA_PASSWORD
CREATE ROLE sverka LOGIN PASSWORD :'client_password' NOSUPERUSER NOCREATEDB NOCREATEROLE;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT USAGE, CREATE ON SCHEMA public TO sverka;
ALTER ROLE postgres PASSWORD NULL;
SQL
