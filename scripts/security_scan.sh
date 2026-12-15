#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."

echo "=== 1. Hardcoded Secret Pattern Check ==="
if grep -rnE "(AKIA[0-9A-Z]{16}|-----BEGIN (RSA|EC|OPENSSH) PRIVATE KEY-----|password_hash\s*=\s*['\"][^'\"]+['\"])" backend frontend/src; then
  echo "ERROR: Potential hardcoded secret found!"
  exit 1
fi
echo "OK: No hardcoded cloud keys or private keys detected in backend/frontend source."

echo "=== 2. Frontend Dependency Audit (npm audit) ==="
(cd frontend && npm audit --omit=dev --audit-level=high)

echo "=== 3. Python Package Check ==="
if [ -x ".venv/bin/pip" ]; then
  .venv/bin/pip check
else
  python3 -m pip check
fi
