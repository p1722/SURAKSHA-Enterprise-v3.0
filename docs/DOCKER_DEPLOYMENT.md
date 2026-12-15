# Docker Deployment Guide

SURAKSHA Enterprise v3.0 includes a multi-stage `Dockerfile` (Node 22 frontend builder + Python 3.12 non-root runtime) and a `docker-compose.yml` stack with **PostgreSQL 16** and **Redis 7**.

## Launch Full Stack

```bash
export JWT_SECRET_KEY="$(openssl rand -hex 32)"
export POSTGRES_PASSWORD="strong_db_password"
docker compose up --build
```

Services started:
- `postgres`: PostgreSQL 16 Alpine with persistent `suraksha_pg` volume and `pg_isready` healthcheck
- `redis`: Redis 7 Alpine for distributed rate limiting
- `suraksha`: Runs `alembic upgrade head` then `uvicorn backend.main:app` on `127.0.0.1:8000`

## Backup & Restore Scripts

```bash
./scripts/backup_db.sh
./scripts/restore_db.sh data/backups/<backup_file>
```
