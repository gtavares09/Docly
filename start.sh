#!/usr/bin/env bash
# Sobe backend (FastAPI :8000) e frontend (Angular :4200). Ctrl+C encerra os dois.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"

if ! command -v node >/dev/null 2>&1 && [ -s "$HOME/.nvm/nvm.sh" ]; then
  # shellcheck disable=SC1091
  . "$HOME/.nvm/nvm.sh"
fi
command -v uv >/dev/null || { echo "Instale o uv: https://docs.astral.sh/uv/"; exit 1; }
command -v node >/dev/null || { echo "Instale o Node.js 22+ (ex.: nvm install 22)"; exit 1; }

(cd "$ROOT/backend" && uv sync --quiet)
[ -d "$ROOT/frontend/node_modules" ] || (cd "$ROOT/frontend" && npm install)

trap 'kill 0' EXIT INT TERM
(cd "$ROOT/backend" && uv run uvicorn app.main:app --port 8000 --reload) &
(cd "$ROOT/frontend" && npx ng serve --port 4200) &

echo ""
echo "  Docly rodando:"
echo "    Painel:        http://localhost:4200  (demo@docly.dev / docly123)"
echo "    Documentação:  http://localhost:4200/docs/nimbus-crm"
echo "    API (Swagger): http://localhost:8000/api/docs"
echo ""
wait
