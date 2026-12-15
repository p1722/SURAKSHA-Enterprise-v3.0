# macOS (Apple Silicon) Installation Guide

Optimized for 16 GB Apple Silicon Macs (`arm64`) using native Python + SQLite WAL mode (zero mandatory heavyweight containers required for local development), or Docker Compose when testing PostgreSQL + Redis.

## Prerequisites
- Python 3.11+ (`python3 --version`)
- Node.js 20+ & npm (`node -v`) — pre-built `frontend/dist` is included in release packages

## Steps

1. Open Terminal in the `SURAKSHA-Enterprise` directory.
2. Copy the sample environment file:
   ```bash
   cp .env.example .env
   ```
   Set a strong `JWT_SECRET_KEY` (`openssl rand -hex 32`) in `.env`.
3. Run the automated Mac launcher:
   ```bash
   chmod +x run_mac.sh
   ./run_mac.sh
   ```
4. Open **http://127.0.0.1:8000** in your browser.
5. Click **Create Organization** to register your workspace admin user.
6. API OpenAPI docs are available at **http://127.0.0.1:8000/docs**.

## Frontend Hot-Reload Development Mode (Optional)
Run backend on port `8000` (`./run_mac.sh`) and in a second terminal:
```bash
cd frontend
npm run dev
```
Open **http://localhost:5173** (Vite proxies `/api/*` to `127.0.0.1:8000`).
