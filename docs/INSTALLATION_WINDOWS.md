# Windows 11 Installation Guide

## Prerequisites
- Python 3.11 or 3.12 (`python --version`)
- Node.js 20+ (optional if rebuilding frontend assets)

## Steps
1. Open PowerShell or Command Prompt inside `SURAKSHA-Enterprise`.
2. Copy `.env.example` to `.env` and set `JWT_SECRET_KEY`.
3. Execute:
   ```cmd
   run_windows.bat
   ```
4. Open **http://127.0.0.1:8000**.
