#!/bin/sh
# Run the suite against a disposable Compose project, independent of the user's journal.
set -eu
cd "$(dirname "$0")/.."
case "${1:-}" in
  ""|--browser) ;;
  *) echo "Usage: tools/check.sh [--browser]" >&2; exit 2 ;;
esac

project="sverka-test-$(date +%s)-$$"
export SVERKA_HTTP_PORT=0
compose() { docker compose -p "$project" -f compose.yaml "$@"; }
cleanup() { compose down --volumes; }
trap cleanup EXIT
trap 'exit 130' INT TERM

compose build web
compose up --wait --wait-timeout 120 db
compose exec -T db createdb -U postgres -O sverka test_journal
compose run --rm --no-deps -T --entrypoint sh \
  -v "$PWD/tests:/app/tests:ro" \
  -v "$PWD/tools:/app/tools:ro" \
  -v "$PWD/docs:/app/docs:ro" \
  -e SVERKA_TEST_DATABASE_URL=dbname=test_journal web -ec '
    PGPASSWORD=$(cat "$SVERKA_PASSWORD_FILE")
    export PGPASSWORD
    python -m unittest discover -s tests -q
    python -m tests.contracts
    python -m sverka.verify
  '

if [ "${1:-}" = "--browser" ]; then
  compose up --no-build --wait --wait-timeout 120
  address=$(compose port web 8765)
  port=${address##*:}
  export NODE_PATH="$PWD/var/browser/node_modules${NODE_PATH:+:$NODE_PATH}"
  node tests/browser.cjs "$port"
  node tests/platform.cjs "$port"
fi
