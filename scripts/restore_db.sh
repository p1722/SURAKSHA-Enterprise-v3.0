#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."

if [ $# -lt 1 ]; then
  echo "Usage: $0 <backup_file>"
  exit 1
fi

BACKUP_FILE="$1"
if [ ! -f "$BACKUP_FILE" ]; then
  echo "Backup file not found: $BACKUP_FILE"
  exit 1
fi

if [ -f "${BACKUP_FILE}.sha256" ]; then
  shasum -a 256 -c "${BACKUP_FILE}.sha256"
fi

if [ -n "${DATABASE_URL:-}" ] && [[ "${DATABASE_URL}" == postgresql* ]]; then
  psql "${DATABASE_URL/postgresql+psycopg:/postgresql:}" < "$BACKUP_FILE"
  echo "PostgreSQL restore complete from $BACKUP_FILE"
else
  DB_FILE="${SURAKSHA_DB:-data/suraksha_v3.db}"
  cp "$BACKUP_FILE" "$DB_FILE"
  echo "SQLite restore complete to $DB_FILE"
fi
