# SyncQueue

**One room. One queue. Everyone in sync.** SyncQueue turns any group into a live listening room:
everyone hears the same second on their own device, searches by vibe ("songs for a 3:00 a.m.
drive"), votes the queue into shape, skips by quorum, and an Auto-DJ keeps the music going. When
the room ends, a Session Vibe Recap tells the story and gives every listener a badge.

- [Implementation plan](docs/IMPLEMENTATION_PLAN.md) — scope, architecture, data model, API contract
- [Build plan](docs/BUILD_PLAN.md) — phases, steps and checkpoints
- [Provider spikes](docs/spikes.md) — what is verified, enabled or disabled, and why
- [Hand-off guide](docs/HANDOFF.md) — set up another machine and finish to release
- [v1.1 plan](docs/V1_1_PLAN.md) — remaining feature work (moderation, take-it-home, party mode)
- [Performance](docs/perf.md) · [Acceptance](docs/ACCEPTANCE.md) · [Demo script](docs/DEMO_SCRIPT.md)

## Features

| | Feature | What it does |
|---|---|---|
| F1 | Smart search | Live suggest (< 20 ms) and a four-layer pipeline: MySQL cache → local parse + catalog → optional LLM scene translator → parallel provider hydration with a 5 s deadline. Every search returns a titled, ranked playlist. |
| F2 | Preview & shared crates | Preview any track locally while the room ducks to 15 %; every in-room search becomes a crate everyone can browse and queue from. |
| F3 | Synchronized playback | Server-authoritative clock; clients correct drift by playback-rate nudges and seeks to stay within ±0.4 s. Late joiners start at the right second. |
| F4 | Democratic queue | Up/down votes re-rank live, per-listener caps stop hogging, quorum skip (`ceil(active × pct)`), pins and moderation for Co-DJs. |
| F5 | Auto-DJ | A taste vector learned from the room's plays, votes and skips picks the next track so the room is never silent. |
| F6 | Session Vibe Recap | Energy-arc chart, stats, a narrative and deterministic Crowd-DJ badges for every participant; shareable as an image. |
| F7 | Roles | Host, Co-DJ and Listener permissions enforced server-side for every endpoint. |

### v1.1 additions

| | Feature | What it does |
|---|---|---|
| X1 | Live reactions | Tap 🔥 ❤️ 💃 😌 🤯 on the playing track; everyone sees the emoji float up. Reactions boost the Auto-DJ taste vector and feed the recap's *Crowd favourite* and *The Spark* badge. |
| X2 | Room chat & "@dj" requests | A Chat tab with unread badge and moderator delete. Messages addressed to the DJ (`@dj more punjabi party`, `@dj slow it down`) steer Auto-DJ for 15 minutes, replace the waiting AI pick and pull matching tracks in the background. Badges *The DJ Whisperer* and *The Voice*. |

## Architecture

```
Browser (ES modules, no build step)                         Django 5.2 + DRF (Gunicorn gthread)
┌───────────────────────────────┐   poll /state/?v=&e=   ┌──────────────────────────────────────┐
│ roomSync  clock  store        │ ─────────────────────► │ rooms: lifecycle, state delta, skip  │
│ syncPlayer (drift engine)     │ ◄──── delta JSON ───── │ queue_eng: enqueue, votes, crates     │
│ html5 / YouTube adapters      │                        │ catalog: suggest, 4-layer search,     │
│ search · queue · crates · ... │ ── REST mutations ───► │          providers, hydrator          │
└───────────────┬───────────────┘                        │ ai_dj: recommender, recap, badges     │
                │ audio (Audius stream redirects)        └───────────────┬──────────────────────┘
                ▼                                                        │
        api.audius.co → creatornode → R2 storage           MySQL 8.0 (utf8mb4, FULLTEXT, row locks,
                                                            token buckets, DB cache)
```

Key decisions: versioned delta polling instead of WebSockets (cheap unchanged polls: two DB
round-trips), a single lock order (Room → QueueItem → votes) with compare-and-swap `advance()` so
transitions happen exactly once, and MySQL-backed token buckets so rate limits hold across workers.

## Quick start (development)

Requirements: Python 3.12, Docker (for MySQL 8.0), Node 20+ (only for JS unit tests).

```powershell
Copy-Item .env.example .env    # then set DJANGO_SECRET_KEY, DATABASE_URL, MYSQL_* (see below)
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements\dev.txt
docker compose -f docker-compose.dev.yml up -d --build db
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py createcachetable
.\.venv\Scripts\python.exe manage.py seed_catalog --limit 10   # optional: baseline catalog from Audius
.\.venv\Scripts\python.exe manage.py runserver
```

Open <http://127.0.0.1:8000>, register, create a room and share its code. Add `?debug=1` to a room
URL to see the clock offset, RTT and drift readouts. API docs: `/api/docs/` (Swagger) and
`/api/schema/`. Health: `/healthz/`.

### Environment

| Variable | Default | Purpose |
|---|---|---|
| `DJANGO_SECRET_KEY` | — (required) | Django secret |
| `DATABASE_URL` | — (required) | e.g. `mysql://syncqueue:devpass@127.0.0.1:3306/syncqueue` |
| `DJANGO_ALLOWED_HOSTS` / `CSRF_TRUSTED_ORIGINS` | `localhost,127.0.0.1` / empty | Host and origin allow-lists |
| `LLM_ENABLED`, `LLM_BASE_URL`, `LLM_API_KEY`, `LLM_MODEL` | off | Optional OpenAI-compatible scene translator; search works fully without it |
| `LLM_RPM`, `LLM_RPD`, `LLM_TIMEOUT_S` | 12 / 900 / 4 | LLM rate guard and timeout |
| `ITUNES_ENABLED` | `0` | iTunes previews — **off** until Apple's terms are cleared ([spikes](docs/spikes.md)) |
| `PROVIDER_ARTWORK_ENABLED` | `0` | Provider artwork — **off**; placeholder covers are generated locally |
| `YOUTUBE_ENABLED`, `YOUTUBE_API_KEY`, `YOUTUBE_DAILY_UNITS` | off | Optional full-length YouTube fallback behind a quota guard |
| `AUDIUS_APP_NAME`, `AUDIUS_API_KEY` | `SyncQueue` / empty | Audius read access |
| `CSP_MEDIA_HOSTS`, `CSP_ARTWORK_HOSTS` | verified Audius hosts / empty | Exact CSP host lists (no wildcards) |
| `SEARCH_CACHE_TTL_H`, `ACTIVE_WINDOW_S`, `HEARTBEAT_WRITE_S` | 24 / 30 / 10 | Product tuning |

## Testing

```powershell
.\.venv\Scripts\python.exe -m pytest -m "not bench"           # full suite (MySQL required)
.\.venv\Scripts\python.exe -m pytest -m concurrency           # multi-threaded locking tests
.\.venv\Scripts\python.exe -m pytest -m bench -s              # latency budgets (docs/perf.md)
node --test tests_js/                                         # clock, drift, ranking, sync
.\.venv\Scripts\python.exe -m ruff check . ; .\.venv\Scripts\python.exe -m ruff format --check .
.\.venv\Scripts\python.exe manage.py spectacular --validate --fail-on-warn --file schema.yml
```

CI runs lint, migration drift, schema validation, the test suite with an 85 % coverage gate on core
logic, and the Node tests; on `main` it also publishes the container image to GHCR. Tests never
reach the network: outbound HTTP and background threads are blocked in `conftest.py`. A two-browser
end-to-end check against a running server lives in `tests_e2e/`.

## Deployment

Production is one Compose stack — `db` (MySQL 8.0), `web` (Gunicorn), `scheduler` (sweeps, cache
purge, final recaps every 5 min) and `nginx` (TLS, hashed static files, gzip). Only nginx publishes
ports.

```sh
# on the server, in /opt/syncqueue with docker-compose.yml, deploy/ and a real .env
SERVER_NAME=syncqueue.example.com TAG=sha-abc1234 docker compose up -d
docker compose exec web python manage.py createsuperuser
docker compose exec web python manage.py seed_catalog
```

The `deploy` GitHub workflow (manual, with an image tag) pulls and restarts the stack over SSH using
the `DEPLOY_HOST`, `DEPLOY_USER` and `DEPLOY_KEY` secrets. To try the production stack locally over
plain HTTP on port 8080:

```powershell
docker compose -f docker-compose.yml -f docker-compose.local.yml up -d --build
```

TLS (certbot webroot via the nginx ACME location), nightly `mysqldump` backups and uptime monitoring
on `/healthz/` are described in [Build plan Step 10.6](docs/BUILD_PLAN.md).

## Music sources and licensing

SyncQueue never downloads, caches or re-hosts audio. In V1 it plays **Audius** full streams via the
Audius API (stream chain and CORS verified in [docs/spikes.md](docs/spikes.md)); iTunes previews and
provider artwork are disabled, and YouTube is off by default. Before any public deployment the
Audius API terms must be reviewed and recorded (release gate in the build plan).
