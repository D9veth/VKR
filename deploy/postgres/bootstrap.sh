#!/bin/sh
# Persist a single, local application password outside the image and source tree.
set -eu
file=/run/sverka/password
if [ ! -s "$file" ]; then
    if [ -s "$PGDATA/PG_VERSION" ]; then
        echo "The PostgreSQL volume exists but its credential volume is missing." >&2
        exit 1
    fi
    umask 077
    head -c 36 /dev/urandom | base64 > "$file.tmp"
    chown 10001:10001 "$file.tmp"
    chmod 0400 "$file.tmp"
    mv "$file.tmp" "$file"
fi
SVERKA_PASSWORD="$(cat "$file")"
POSTGRES_PASSWORD="$(head -c 36 /dev/urandom | base64)"
export SVERKA_PASSWORD POSTGRES_PASSWORD
exec docker-entrypoint.sh postgres
