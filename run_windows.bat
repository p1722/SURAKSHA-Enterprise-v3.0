@echo off
setlocal enabledelayedexpansion
cd /d "%~dp0"

if not exist ".venv" (
  python -m venv .venv
)
call .venv\Scripts\activate.bat
python -m pip install --upgrade pip
pip install -r requirements.txt

if not exist "frontend\dist" (
  where npm >nul 2>nul && (
    pushd frontend
    call npm ci
    call npm run build
    popd
  )
)

alembic upgrade head
echo Starting SURAKSHA Enterprise v3.0 at http://127.0.0.1:8000
python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000
