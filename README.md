# SyncQueue

SyncQueue is a browser-based platform for friends to listen together, discover music by mood or scene, and democratically curate a shared queue.

## Project plans

- [Implementation plan](docs/IMPLEMENTATION_PLAN.md) — product scope, architecture, and requirements.
- [Step-by-step build plan](docs/BUILD_PLAN.md) — phases, implementation steps, verification, and release checklist.

## Quick start

Phase 1 is in progress. The Django foundation, MySQL setup, health endpoint, OpenAPI docs, and
session-auth API are implemented; room, catalog, queue, and playback features belong to later
phases.

1. Copy `.env.example` to `.env`. Set `DJANGO_SECRET_KEY` and
   `DATABASE_URL=mysql://syncqueue:devpass@127.0.0.1:3306/syncqueue`.
   The Compose defaults are `MYSQL_ROOT_PASSWORD=rootpass` and `MYSQL_PASSWORD=devpass`.
2. Create and install the development environment:

   ```powershell
   python -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r requirements\dev.txt
   ```

3. Start MySQL and initialize Django:

   ```powershell
   docker compose -f docker-compose.dev.yml up -d --build db
   .\.venv\Scripts\python.exe manage.py migrate
   .\.venv\Scripts\python.exe manage.py createcachetable
   .\.venv\Scripts\python.exe manage.py runserver
   ```

   `createcachetable` is a one-time command for a new database. Visit `/api/docs/` for the
   API schema and `/healthz/` for the database-backed health check.
