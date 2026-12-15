#!/bin/zsh
set -eu
cd "$(dirname "$0")"
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"

if [[ "${1:-}" != "--mistral" ]]; then
    docker compose up --build --wait
    open "http://127.0.0.1:${SVERKA_HTTP_PORT:-8765}/#agents"
    exit 0
fi

MODEL_FILE="${SVERKA_GGUF:-$HOME/.lmstudio/models/lmstudio-community/Mistral-7B-Instruct-v0.3-GGUF/Mistral-7B-Instruct-v0.3-Q4_K_M.gguf}"
if [[ ! -r "$MODEL_FILE" || ! -x .venv-llm/bin/python ]]; then
    echo "Для локальной модели нужны веса GGUF и окружение .venv-llm. См. README.md."
    exit 1
fi
if [[ -z "${SVERKA_DATABASE_URL:-}" && -z "${PGDATABASE:-}" ]]; then
    compose=(docker compose -p sverka-model -f compose.yaml -f deploy/postgres/loopback.yaml)
    "${compose[@]}" up -d --wait db
    export PGHOST=127.0.0.1 PGPORT="${SVERKA_PG_PORT:-55432}" PGDATABASE=sverka PGUSER=sverka
    PGPASSWORD=$("${compose[@]}" exec -T db cat /run/sverka/password)
    export PGPASSWORD
fi
exec .venv-llm/bin/python -B run.py --open --port 8865 --model "$MODEL_FILE" --gpu -1
