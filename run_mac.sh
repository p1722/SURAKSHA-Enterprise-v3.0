#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"

command -v python3 >/dev/null || { echo "Install Python 3.11+: brew install python"; exit 1; }

if [ ! -d ".venv" ]; then
  python3 -m venv .venv
fi
source .venv/bin/activate
python -m pip install --upgrade pip
pip install -r requirements.txt

if [ ! -d "frontend/dist" ] && command -v npm >/dev/null 2>&1; then
  (cd frontend && npm ci && npm run build)
fi

alembic upgrade head
echo "Starting SURAKSHA Enterprise v3.0 at http://127.0.0.1:8000"
python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
