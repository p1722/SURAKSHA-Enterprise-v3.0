#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."

BACKUP_DIR="${1:-data/backups}"
mkdir -p "$BACKUP_DIR"
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"

if [ -n "${DATABASE_URL:-}" ] && [[ "${DATABASE_URL}" == postgresql* ]]; then
  OUT="${BACKUP_DIR}/suraksha_pg_${STAMP}.sql"
  pg_dump "${DATABASE_URL/postgresql+psycopg:/postgresql:}" > "$OUT"
  shasum -a 256 "$OUT" > "${OUT}.sha256"
  echo "PostgreSQL backup created: $OUT"
else
  DB_FILE="${SURAKSHA_DB:-data/suraksha_v3.db}"
  OUT="${BACKUP_DIR}/suraksha_sqlite_${STAMP}.db"
  python3 -c "import sqlite3; src=sqlite3.connect('$DB_FILE'); dst=sqlite3.connect('$OUT'); src.backup(dst); dst.close(); src.close()"
  shasum -a 256 "$OUT" > "${OUT}.sha256"
  echo "SQLite online backup created: $OUT"
fi
