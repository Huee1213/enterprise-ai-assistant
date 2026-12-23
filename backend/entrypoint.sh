#!/usr/bin/env bash
set -euo pipefail

if [[ "${RUN_MIGRATIONS:-true}" == "true" && "${DATABASE_URL:-}" == postgresql* ]]; then
  echo "[entrypoint] Running Alembic database migrations..."
  uv run --no-sync alembic upgrade head
fi

exec "$@"
