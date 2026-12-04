# SyncQueue — First Implementation Plan (v1)

> Zero-install, browser-based synchronized listening rooms with democratic crowd-DJ governance and an applied-AI layer.
> Stack (fixed by brief): **Django + Django REST Framework + MySQL 8.0 + Vanilla JS (ES6+ modules)**, monolithic.

---

## 0. How to read this document

| Part | Status | Content |
|---|---|---|
| §1 Locked scope | **Fixed** (from brief: problem, solution, 7 features) | Restated as numbered requirements (FR / NFR) so every task and test can trace back to them |
| §2 Architecture decisions | **Redesigned** | Where this plan deliberately refines or deviates from the original architecture, and why |
| §3–§16 | **Redesigned / new** | Architecture, schema, algorithms, API, frontend, security, testing, DevOps, roadmap, risks, acceptance |

Conventions: `FR-x.y` = functional requirement, `NFR-x` = non-functional requirement, `ADR-x` = architecture decision. All times are **UTC**; all timestamps are `DATETIME(6)`; all durations are **milliseconds** unless stated.

---

## 1. Locked Scope (from brief)

### 1.1 Problems addressed
1. **Ecosystem lock-in** – group listening requires everyone on the same paid platform.
2. **Aux monopoly vs. queue chaos** – one person controls everything, or anyone can wreck the queue.
3. **Keyword-only discovery & blind queueing** – no scene/mood search, no private audition, no sharing of discovered playlists.
4. **Mood clashes & dead air** – queues stall into silence; sessions leave no memory.

### 1.2 Functional requirements

**F1 – Semantic Scene-to-Playlist Translator (Universal Search)**
- FR-1.1 Live autocomplete with 250 ms client debounce; server answers in < 20 ms (p95, server time).
- FR-1.2 Accepts exact titles, regional/year requests, bulk requests ("50 songs"), free-text scenes.
- FR-1.3 Layer 1: normalized MySQL read-through cache (`SearchCache`, 24 h TTL), repeat queries < 10 ms, zero external calls.
- FR-1.4 Layer 2: deterministic NLP + fuzzy spell-fix (`difflib`) extracting count, year, language, moods; < 2 ms.
- FR-1.5 Layer 3: rate-guarded LLM (strict JSON) for scene prompts → playlist title + 4–5 queries + BPM/mood targets; token-bucket limiter; graceful fallback to Layer 2.
- FR-1.6 Layer 4: parallel hydration from Audius (`/v1/tracks/search`) and, only when `ITUNES_ENABLED=1`, the iTunes Search API (`country=IN`); dedupe, bulk-insert, return a traversable playlist drawer. V1 ships with iTunes disabled (see `docs/spikes.md`).

**F2 – Private Preview & Room Shared Crates**
- FR-2.1 ▶ Preview plays a 30 s sample only locally; room audio ducks to 15 % and restores afterwards.
- FR-2.2 + Add to Queue (single) and + Queue All (atomic bulk).
- FR-2.3 Every playlist search made in a room is auto-published to the room's Shared Crates tab; others can browse, preview, queue.

**F3 – Server-Authoritative Synchronized Playback**
- FR-3.1 Room stores `track_started_at` (UTC µs) and `paused_offset_ms`.
- FR-3.2 Late joiners seek to `server_now − track_started_at`.
- FR-3.3 Drift > ±400 ms corrected by subtle rate change (1.03× / 0.97×) or a clean seek.
- FR-3.4 Dual-source player adapter (HTML5 `<audio>` + Web Audio analyser visualizer; YouTube IFrame) behind one interface: `play / pause / seekTo / setVolume`.

**F4 – Democratic Queue & Quorum Vote-Skip**
- FR-4.1 Up/down votes re-rank Up Next; ties keep first-added order.
- FR-4.2 Votes are concurrency-safe (`transaction.atomic()` + `select_for_update()`).
- FR-4.3 Per-room cap on active queued tracks per user (default 5).
- FR-4.4 Skip progress bar (votes / needed / %) against active listeners (`last_seen_at` ≤ 30 s); when reached, atomically mark SKIPPED, promote #1, broadcast new `track_started_at`.

**F5 – Zero-Silence AI Auto-DJ**
- FR-5.1 When the user queue is empty while PLAYING, a matching track (badged *AI Auto-DJ Pick*) plays seamlessly.
- FR-5.2 Local Python only: room taste vector (net-upvoted ×2.0, neutral played ×1.0, vote-skipped ×−1.5) + cosine similarity vs. unplayed catalog with recent-artist penalty; < 15 ms.

**F6 – Session Vibe Recap & Crowd-DJ Badges**
- FR-6.1 Available anytime and on room close.
- FR-6.2 BPM/energy arc (start / peak / end), tracks played, skip survival rate, per-user upvote efficiency.
- FR-6.3 Deterministic badges: Vibe Architect, Gatekeeper, Explorer, Night Owl (+ narrative recap).

**F7 – Contextual RBAC**
- FR-7.1 Single `User` model; per-room roles in `RoomMembership`: HOST, CO_DJ, LISTENER (powers as listed in brief).

### 1.3 Non-functional requirements
| ID | Requirement | Target |
|---|---|---|
| NFR-1 | Zero install, any modern browser (Chrome/Edge/Firefox/Safari, desktop + mobile) | ✔ |
| NFR-2 | Suggest latency (server) | p95 < 20 ms |
| NFR-3 | Cached search latency | p95 < 10 ms (server) |
| NFR-4 | Cold smart search (hydration) | p95 < 5 s, partial results allowed |
| NFR-5 | Cross-client playback alignment | ≤ ±400 ms steady state |
| NFR-6 | Exactly-once track transitions under concurrent skip votes | 100 % |
| NFR-7 | Auto-DJ pick computation | < 15 ms for ≤ 2 000 candidates |
| NFR-8 | Never surface a 429 from LLM/provider limits to the user | ✔ |
| NFR-9 | RBAC enforced server-side | ✔ |
| NFR-10 | Room size | designed for 2–20 listeners, tested to 50 |

---

## 2. Architecture Decisions (refinements to the original design)

| ADR | Decision | Why |
|---|---|---|
| **ADR-01** | Keep a single Django monolith with 5 apps (`accounts`, `rooms`, `catalog`, `queue_eng`, `ai_dj`) + a thin `core` app for shared utilities. Business logic lives in **service modules**, views stay thin. | Testability; concurrency logic in one place. |
| **ADR-02** | Real-time = **versioned delta polling** (not WebSockets) in v1. `Room.state_version` is bumped in the same transaction as every mutation; clients poll `GET /state/?v=<n>&e=<last_event_id>`; unchanged → tiny payload. Adaptive interval: 2 s visible, 1 s while a skip vote is in progress or within 5 s of a track end, 6 s when tab hidden. | No Redis/ASGI needed; trivial for 2–20 listeners (~10 req/s per 20-person room). Upgrade path: SSE/Channels behind the same payload contract. |
| **ADR-03** | **Lazy, server-authoritative track advancement.** No scheduler: any request that reads state checks `now ≥ track_started_at + playback_duration_ms + 750 ms` and performs an idempotent, locked advance (compare-and-swap on `current_queue_item_id`). | Works with zero background workers; exactly-once by design. |
| **ADR-04** | **Playable-source resolution** per queue item at promotion time, snapshotted on `QueueItem` (`playback_source`, `playback_duration_ms`). Priority: Audius full stream → YouTube (if resolved & feature flag on) → iTunes 30 s preview (only if `ITUNES_ENABLED`; off in V1). | iTunes provides only previews; the room must know the *actual* playback length to advance correctly. |
| **ADR-05** | Cross-process state (LLM/provider token buckets, DRF throttles) stored in **MySQL**, not process memory: `api_rate_buckets` table with `SELECT … FOR UPDATE`, and Django `DatabaseCache` for DRF throttling. | Gunicorn runs multiple workers; an in-memory bucket would multiply the real quota. |
| **ADR-06** | Gunicorn **`gthread`** worker class: 3 workers × 8 threads. | Hydration and LLM calls are I/O-bound (up to ~5 s); sync workers would starve the 2 s polling traffic. |
| **ADR-07** | Add **`room_events`** (activity feed) table. | "Every listener sees what others searched and queued" + recap telemetry + delta sync of activity. |
| **ADR-08** | **Global lock order: Room → QueueItem → votes.** Every mutating service locks the `Room` row first. | Prevents deadlocks between vote, skip, enqueue and advance paths. Also makes the anti-hogging cap race-free. |
| **ADR-09** | **Auto-DJ lookahead:** when no user-added tracks are queued, the system keeps exactly one AI pick queued *before* the current track ends. AI picks always rank below user tracks. | True zero-silence; heavy work never happens inside the advance lock. |
| **ADR-10** | **Track features** (`bpm`, `energy_score`, `mood_tags`, `genre`, `language`) come from provider metadata when present, otherwise a deterministic heuristic estimator; optional batched LLM enrichment. Precomputed `feature_vec` JSON per track. | iTunes has no BPM/energy; Auto-DJ and recap need numbers for every track. |
| **ADR-11** | LLM behind a **provider-agnostic interface** (OpenAI-compatible chat endpoint: Gemini Flash / Groq / OpenAI). Output validated with Pydantic; disabled cleanly if no key. | Free-tier flexibility; deterministic tests with a fake provider. |
| **ADR-12** | **YouTube resolution is lazy and optional** (feature flag `YOUTUBE_ENABLED`). Resolve only for tracks promoted to *Now Playing* or position #1, cache on `Track`. | Current YouTube docs list `search.list` at 1 unit/call with a separate default 100-calls/day limit; other API methods use the default 10,000-unit daily quota. |
| **ADR-13** | Room codes: 3 letters + 3 digits from an unambiguous alphabet (no I, O, 0, 1), stored normalized as `NWC842`, displayed `NWC-842`, input accepted case/hyphen-insensitive. | Matches the brief's "6-character code" while staying readable. |
| **ADR-14** | `UPLOAD` source is **schema-reserved but not implemented** in v1. | Avoids hosting copyrighted audio; only provider-sanctioned playback (previews, Audius streams, YouTube embeds). |

---

## 3. System Architecture

### 3.1 Component diagram

```
┌──────────────────────────────────────────────────────────────────────────────┐
│ BROWSER (Vanilla JS ES modules, no build step)                               │
│  core/api.js        fetch wrapper, CSRF, error envelope, AbortController     │
│  core/clock.js      NTP-style server clock offset (min-RTT sampling)         │
│  core/store.js      tiny observable store (room snapshot + derived state)    │
│  room/roomSync.js   adaptive versioned polling, event feed merge             │
│  player/syncPlayer.js   drift engine + source switching + ducking            │
│  player/adapters/html5Adapter.js  <audio> + GainNode + AnalyserNode          │
│  player/adapters/youtubeAdapter.js  YouTube IFrame Player API                │
│  player/visualizer.js  <canvas> bars (real FFT or bpm-driven fallback)       │
│  player/previewPlayer.js  local 30 s preview, ducks room to 15 %             │
│  search/searchController.js  suggest combobox + smart search + drawer        │
│  room/queueView.js, cratesView.js, membersView.js, skipBar.js, recapView.js  │
└───────────────────────────────┬──────────────────────────────────────────────┘
                                │ HTTPS, JSON, session cookie + X-CSRFToken
┌───────────────────────────────▼──────────────────────────────────────────────┐
│ NGINX  /static/ /media/ served directly · gzip · security headers · TLS      │
└───────────────────────────────┬──────────────────────────────────────────────┘
                                │ proxy_pass (keepalive)
┌───────────────────────────────▼──────────────────────────────────────────────┐
│ GUNICORN gthread (3 × 8)  →  DJANGO 5.2 LTS + DRF                            │
│  core/      middleware (request-id, Server-Timing), error handler, ratelimit │
│  accounts/  User, auth APIs, profile, session history                        │
│  rooms/     Room, Membership, RBAC permissions, playback clock, advance,     │
│             quorum skip, presence, room events, state snapshot               │
│  catalog/   Track, SearchCache, suggest, NLP parser, LLM translator,         │
│             providers (itunes, audius, youtube), hydrator, feature estimator │
│  queue_eng/ QueueItem, votes, ranking, anti-hogging, crates                  │
│  ai_dj/     taste vector, cosine recommender, lookahead, recap + badges      │
└──────────┬───────────────────────────────────────────┬───────────────────────┘
           │ Django ORM (READ COMMITTED)               │ outbound HTTPS (timeouts)
┌──────────▼───────────────┐              ┌────────────▼──────────────────────────┐
│ MySQL 8.0 (utf8mb4)      │              │ iTunes Search · Audius · YouTube Data  │
│ 13 app tables + Django   │              │ LLM (OpenAI-compatible endpoint)       │
└──────────────────────────┘              └───────────────────────────────────────┘
          ▲
┌─────────┴──────────┐
│ scheduler container│  every 5 min: sweep_rooms, purge_search_cache, finalize_recaps
└────────────────────┘
```

### 3.2 Key request flows

**Join late & sync**
1. `POST /api/rooms/NWC842/join/` → membership (LISTENER) + `JOINED` event.
2. Client loads `/r/NWC842`, shows **"Tap to join audio"** overlay (autoplay policy), runs 3 rapid `GET /state/` calls to seed the clock offset.
3. Snapshot gives `playback.started_at_ms`, `server_now_ms`, source; adapter loads source, seeks to `serverNow() − started_at`, plays.
4. Drift engine corrects continuously (§7.3).

**Smart search inside a room**
1. Typing → `GET /api/catalog/suggest/?q=malay` (debounced, aborted on next keystroke).
2. Enter → `POST /api/catalog/search/ {q, room_code}` → L1 cache hit? return; else L2 parse → (L3 LLM if SCENE) → L4 hydrate → persist cache → publish crate → `SEARCHED` event.
3. Drawer renders playlist; ▶ previews locally; **Queue All** → `POST /queue/ {search_cache_id}`.

**Quorum skip**
1. `POST /skip-vote/ {queue_item_id}` → lock Room → verify item is still current (else `409 STALE_TRACK`) → insert SkipVote (unique) → recount → if `votes ≥ needed` → advance (SKIPPED, promote, new `track_started_at`) → bump version → commit.
2. All clients see the new version on next poll (≤ 1 s during an active vote).

---

## 4. Repository Layout

```
SyncQueue/
├── manage.py
├── pyproject.toml                # ruff, pytest config
├── requirements/
│   ├── base.txt                  # Django, DRF, mysqlclient, requests, pydantic, numpy, drf-spectacular, django-environ
│   ├── dev.txt                   # pytest, pytest-django, factory-boy, responses, ruff, freezegun, pytest-cov
│   └── prod.txt                  # gunicorn
├── .env.example
├── syncqueue/                    # project package
│   ├── settings/{base.py, dev.py, test.py, prod.py}
│   ├── urls.py  wsgi.py
├── apps/
│   ├── core/          middleware.py exceptions.py ratelimit.py timeutils.py text.py pagination.py
│   ├── accounts/      models.py serializers.py views.py urls.py services.py admin.py tests/
│   ├── rooms/         models.py permissions.py serializers.py views.py urls.py
│   │                  services/{codes.py, membership.py, playback.py, advance.py, skip.py, snapshot.py, events.py}
│   │                  management/commands/sweep_rooms.py   tests/
│   ├── catalog/       models.py views.py urls.py serializers.py
│   │                  search/{normalize.py, lexicon.py, parser.py, intent.py, llm.py, pipeline.py, ranking.py}
│   │                  providers/{base.py, itunes.py, audius.py, youtube.py}
│   │                  hydrator.py features.py suggest.py
│   │                  management/commands/{seed_catalog.py, purge_search_cache.py, recompute_features.py}  tests/
│   ├── queue_eng/     models.py views.py urls.py serializers.py services/{enqueue.py, voting.py, ranking.py, crates.py, moderation.py} tests/
│   └── ai_dj/         models.py vectors.py recommender.py lookahead.py recap.py badges.py narrative.py views.py tests/
├── templates/         base.html landing.html auth/*.html lobby.html room.html recap.html history.html
├── static/
│   ├── css/           tokens.css base.css layout.css components.css room.css
│   ├── js/            core/ room/ player/ player/adapters/ search/ pages/ (one entry module per page)
│   └── img/
├── tests_js/          clock.test.mjs drift.test.mjs ranking.test.mjs   (node --test, no deps)
├── deploy/
│   ├── Dockerfile  entrypoint.sh  gunicorn.conf.py
│   ├── nginx/nginx.conf
│   ├── mysql/my.cnf
│   └── scheduler/run.sh
├── docker-compose.yml   docker-compose.dev.yml
└── .github/workflows/ci.yml  deploy.yml
```

---

## 5. Technology & Configuration

### 5.1 Versions
| Component | Version |
|---|---|
| Python | 3.12 |
| Django | 5.2 LTS |
| DRF | 3.16 |
| drf-spectacular | latest 0.2x |
| mysqlclient | 2.2.x |
| MySQL | 8.0 (8.0.36+) |
| pydantic | 2.x (LLM output validation) |
| numpy | 2.x (vector math) |
| requests | 2.32 (with `HTTPAdapter` pooling + retries=0) |
| gunicorn | 23.x |
| Nginx | 1.27-alpine |

### 5.2 Django settings highlights
- `AUTH_USER_MODEL = "accounts.User"`, `USE_TZ = True`, `TIME_ZONE = "UTC"`.
- `DATABASES`: `ENGINE=mysql`, `OPTIONS={"charset": "utf8mb4", "isolation_level": "read committed", "init_command": "SET sql_mode='STRICT_TRANS_TABLES', time_zone='+00:00'"}`, `CONN_MAX_AGE=60`, `CONN_HEALTH_CHECKS=True`.
- `CACHES`: `DatabaseCache` (`django_cache` table) for DRF throttles.
- DRF: `SessionAuthentication` only, `IsAuthenticated` default, custom `EXCEPTION_HANDLER`, `DEFAULT_SCHEMA_CLASS=drf_spectacular.openapi.AutoSchema`, scoped throttles (§10).
- Cookies: `SESSION_COOKIE_HTTPONLY=True`, `SESSION_COOKIE_SECURE`/`CSRF_COOKIE_SECURE` in prod, `SAMESITE="Lax"`, `CSRF_COOKIE_HTTPONLY=False` (JS reads it), `SESSION_COOKIE_AGE=14 days`.
- Logging: JSON formatter, request-id in every line.

### 5.3 MySQL server config (`deploy/mysql/my.cnf`)
```
[mysqld]
character-set-server = utf8mb4
collation-server     = utf8mb4_0900_ai_ci
default-time-zone    = '+00:00'
innodb_ft_min_token_size = 2        # "lo", "bgm", short regional words
innodb_ft_enable_stopword = OFF     # "the", "a" matter in song titles
transaction_isolation = READ-COMMITTED
max_connections = 200
innodb_buffer_pool_size = 256M
```

### 5.4 Environment variables (`.env.example`)
```
DJANGO_SECRET_KEY=          DJANGO_DEBUG=0          DJANGO_ALLOWED_HOSTS=syncqueue.example.com
DATABASE_URL=mysql://syncqueue:***@db:3306/syncqueue
MYSQL_ROOT_PASSWORD=        MYSQL_PASSWORD=
LLM_ENABLED=1  LLM_BASE_URL=https://.../v1  LLM_API_KEY=  LLM_MODEL=  LLM_RPM=12  LLM_RPD=900  LLM_TIMEOUT_S=4
ITUNES_ENABLED=0  ITUNES_RPM=18  ITUNES_COUNTRY=IN   (iTunes off until Apple terms are cleared)
AUDIUS_APP_NAME=SyncQueue  AUDIUS_API_KEY=   (only if Audius requires it)
PROVIDER_ARTWORK_ENABLED=0   (local placeholder covers; provider artwork hosts are not allow-listable)
YOUTUBE_ENABLED=0  YOUTUBE_API_KEY=  YOUTUBE_DAILY_UNITS=9000
SEARCH_CACHE_TTL_H=24  ACTIVE_WINDOW_S=30  HEARTBEAT_WRITE_S=10
```

---

## 6. Data Model (13 application tables)

All PKs `BIGINT AUTO_INCREMENT`. All tables `InnoDB`, `utf8mb4_0900_ai_ci`.

### 6.1 `accounts_user` (extends `AbstractUser`)
| Column | Type | Notes |
|---|---|---|
| username | VARCHAR(150) UNIQUE | |
| email | VARCHAR(254) UNIQUE | override to `unique=True` |
| display_name | VARCHAR(40) | defaults to username |
| avatar_color | CHAR(7) | random pleasant hex at signup |
| date_joined, last_login, password… | | from AbstractUser |

### 6.2 `rooms_room`
| Column | Type | Notes |
|---|---|---|
| code | VARCHAR(8) UNIQUE | normalized `NWC842` |
| name | VARCHAR(80) | |
| host_id | FK user (PROTECT) | mirrors HOST membership |
| is_public | BOOL default TRUE | listed in lobby |
| state | ENUM-like VARCHAR(8) | `IDLE` / `PLAYING` / `PAUSED` / `ENDED` |
| current_queue_item_id | FK queue_item NULL, `SET_NULL`, `related_name="+"` | circular FK, created in a second migration |
| track_started_at | DATETIME(6) NULL | virtual start: `now − position` |
| paused_offset_ms | INT UNSIGNED default 0 | |
| skip_threshold_pct | TINYINT UNSIGNED default 60 | 1–100 |
| max_tracks_per_user | TINYINT UNSIGNED default 5 | 1–50 |
| auto_dj_enabled | BOOL default TRUE | |
| timezone | VARCHAR(64) default `Asia/Kolkata` | from host's `Intl` API; used by Night Owl badge |
| state_version | BIGINT UNSIGNED default 0 | bumped on every mutation |
| last_activity_at | DATETIME(6) | |
| created_at / ended_at | DATETIME(6) / NULL | |

Indexes: `UNIQUE(code)`, `INDEX(code, state)`, `INDEX(is_public, state, last_activity_at)`.

**Playback invariants**
- `PLAYING` ⇒ `current_queue_item_id` and `track_started_at` NOT NULL; `position = now − track_started_at`.
- `PAUSED` ⇒ `position = paused_offset_ms`; resume sets `track_started_at = now − paused_offset_ms`.
- `IDLE` ⇒ `current_queue_item_id` NULL.
- `ENDED` is terminal; all mutations return `409 ROOM_ENDED`.

### 6.3 `rooms_roommembership`
| Column | Type | Notes |
|---|---|---|
| room_id, user_id | FK | `UNIQUE(room_id, user_id)` |
| role | VARCHAR(8) | `HOST` / `CO_DJ` / `LISTENER` |
| joined_at | DATETIME(6) | |
| last_seen_at | DATETIME(6) | heartbeat; written at most every 10 s |
| left_at | DATETIME(6) NULL | explicit leave; rejoin clears it |
| total_present_ms | BIGINT default 0 | accumulated presence (for "Loyal Listener" badge) |

Index: `INDEX(room_id, last_seen_at)` → active listener count:
`SELECT COUNT(*) WHERE room_id=? AND left_at IS NULL AND last_seen_at >= now() - INTERVAL 30 SECOND`.

### 6.4 `catalog_track`
| Column | Type | Notes |
|---|---|---|
| source | VARCHAR(8) | `ITUNES` / `AUDIUS` / `UPLOAD`(reserved) |
| external_id | VARCHAR(128) | `UNIQUE(source, external_id)` |
| title, artist, album | VARCHAR(255) | |
| genre | VARCHAR(64) | provider genre, normalized |
| language | VARCHAR(32) NULL | detected from query context / metadata |
| release_year | SMALLINT NULL | |
| explicit | BOOL | |
| artwork_url | VARCHAR(500) | upscale iTunes `100x100` → `600x600` |
| preview_url | VARCHAR(500) NULL | iTunes 30 s / Audius stream |
| stream_url | VARCHAR(500) NULL | Audius full stream |
| youtube_video_id | VARCHAR(16) NULL | lazily resolved |
| youtube_checked_at | DATETIME(6) NULL | avoid re-spending quota on misses |
| duration_ms | INT | full track length |
| bpm | SMALLINT NULL | |
| energy_score | FLOAT | 0–1 |
| mood_tags | VARCHAR(255) | comma list from fixed mood vocabulary |
| feature_source | VARCHAR(10) | `PROVIDER` / `HEURISTIC` / `LLM` |
| feature_vec | JSON | precomputed vector (§7.8) |
| popularity | INT default 0 | Audius play count / iTunes rank proxy |
| search_key | VARCHAR(255) | ascii-folded lowercase `title artist` |
| dedupe_key | VARCHAR(255) | normalized title (feat./remaster stripped) + primary artist |
| created_at | DATETIME(6) | |

Indexes: `UNIQUE(source, external_id)`, `FULLTEXT ft_tracks(title, artist, album, mood_tags)` (RunSQL migration), `INDEX(search_key)`, `INDEX(artist)`, `INDEX(dedupe_key)`, `INDEX(language, energy_score)` (Auto-DJ prefilter).

### 6.5 `catalog_searchcache`
| Column | Type | Notes |
|---|---|---|
| normalized_key | VARCHAR(255) UNIQUE | canonical key (§7.5) |
| sample_query | VARCHAR(255) | first raw query that produced it |
| display_title | VARCHAR(120) | e.g., "3 AM Highway Drive" |
| intent_type | VARCHAR(8) | `EXACT` / `ENTITY` / `SCENE` |
| parsed_json | JSON | limit, year, languages, moods, genres, llm queries, bpm range, fallbacks used |
| layer_used | VARCHAR(8) | `L2` / `L3` |
| hit_count | INT default 0 | |
| created_at / expires_at | DATETIME(6) | `INDEX(expires_at)` for purge |

### 6.6 `catalog_searchcachetrack`
`search_cache_id` FK CASCADE, `track_id` FK CASCADE, `position` SMALLINT; `UNIQUE(search_cache_id, track_id)`, `INDEX(search_cache_id, position)`.

### 6.7 `queue_eng_roomsharedcrate`
`room_id`, `shared_by_id`, `search_cache_id`, `title`, `track_count`, `created_at`, `last_shared_at`; `UNIQUE(room_id, search_cache_id)` (re-searching bumps `last_shared_at` instead of duplicating); `INDEX(room_id, last_shared_at)`.

> Crates reference the cache entry; when a `SearchCache` expires, purge **does not delete** entries referenced by crates of non-ended rooms (only refreshes on next use).

### 6.8 `queue_eng_queueitem`
| Column | Type | Notes |
|---|---|---|
| room_id, track_id | FK | |
| added_by_id | FK user NULL | NULL for AI picks |
| status | VARCHAR(8) | `QUEUED` / `PLAYING` / `PLAYED` / `SKIPPED` / `REMOVED` |
| vote_score | INT default 0 | denormalized Σ votes |
| is_pinned | BOOL | CO_DJ/HOST priority |
| is_ai_pick | BOOL | |
| playback_source | VARCHAR(16) NULL | `AUDIUS_STREAM` / `YOUTUBE` / `ITUNES_PREVIEW` (set at promotion) |
| playback_duration_ms | INT NULL | |
| started_at (= brief's `played_at`) | DATETIME(6) NULL | |
| ended_at | DATETIME(6) NULL | |
| end_reason | VARCHAR(12) NULL | `COMPLETED` / `VOTE_SKIP` / `HOST_SKIP` / `REMOVED` |
| created_at | DATETIME(6) | |

Indexes:
- `idx_queue_rank (room_id, status, is_pinned DESC, is_ai_pick ASC, vote_score DESC, created_at ASC)` — Django `Index(fields=["room", "status", "-is_pinned", "is_ai_pick", "-vote_score", "created_at"])`.
- `INDEX(room_id, status, added_by_id)` — anti-hogging count.
- `INDEX(room_id, started_at)` — history / recap.

### 6.9 `queue_eng_queuevote`
`queue_item_id`, `user_id`, `vote_value` SMALLINT (±1), `updated_at`; `UNIQUE(queue_item_id, user_id)`.

### 6.10 `queue_eng_skipvote`
`queue_item_id`, `user_id`, `created_at`; `UNIQUE(queue_item_id, user_id)`.

### 6.11 `ai_dj_sessionrecap`
`room_id` (OneToOne), `summary_text` TEXT, `stats_json` JSON, `badges_json` JSON, `generated_at`, `is_final` BOOL, `source_version` BIGINT (room.state_version at generation; used for cache validity).

### 6.12 `rooms_roomevent` (new, ADR-07)
`room_id`, `actor_id` NULL, `type` VARCHAR(16), `payload` JSON, `created_at`; `INDEX(room_id, id)`.
Types: `JOINED, LEFT, SEARCHED, QUEUED, BULK_QUEUED, REMOVED, PINNED, SKIP_VOTED, SKIPPED, TRACK_STARTED, AUTO_DJ_PICK, ROLE_CHANGED, SETTINGS_CHANGED, PLAYBACK, ROOM_ENDED`. (Individual up/down votes are **not** logged as events — too noisy; they're visible through scores.)

### 6.13 `core_apiratebucket` (new, ADR-05)
`key` VARCHAR(64) UNIQUE (`llm`, `itunes`, `youtube_units`, `hydrate:room:<id>`), `tokens` DOUBLE, `capacity` DOUBLE, `refill_per_s` DOUBLE, `updated_at` DATETIME(6), `day` DATE, `day_count` INT, `day_limit` INT NULL.

### 6.14 Migration order
1. `accounts.0001` → 2. `catalog.0001` (+ `RunSQL` FULLTEXT) → 3. `rooms.0001` (Room without current item, Membership, RoomEvent) → 4. `queue_eng.0001` → 5. `rooms.0002` (add `current_queue_item` FK) → 6. `ai_dj.0001` → 7. `core.0001` → `createcachetable`.

---

## 7. Domain Logic Specifications

### 7.1 Room lifecycle state machine
```
           create
             │
             ▼
   ┌────── IDLE ◄───────────────── queue empty & Auto-DJ off/failed
   │         │ play (host) / first enqueue when autoplay_on_first_add
   │         ▼
   │      PLAYING ◄────── resume ─────┐
   │         │  │ pause               │
   │         │  └──────────────► PAUSED
   │         │ track end / skip → advance()  (stays PLAYING or → IDLE)
   ▼         ▼
 ENDED ◄── end (host) / sweep: no active member for 30 min
```
- First track added to an `IDLE` room auto-starts playback (room setting, default ON) so a new room "just works".
- Host leaving does **not** end the room; if the host is inactive > 10 min, the HOST role transfers to the longest-tenured active CO_DJ, else the longest-present active listener (`sweep_rooms`, also checked lazily on state read).

### 7.2 Server clock & playback payload
Every state response contains `server_now_ms` (epoch ms, µs-precision source). Playback block:
```json
"playback": {
  "state": "PLAYING",
  "queue_item_id": 812,
  "source": "AUDIUS_STREAM",
  "url": "https://.../v1/tracks/Xy12/stream?app_name=SyncQueue",
  "youtube_video_id": null,
  "started_at_ms": 1795417123456,
  "paused_offset_ms": 0,
  "duration_ms": 214000
}
```

### 7.3 Client clock & drift algorithm
**Clock offset (clock.js)**
- For each poll: `t0 = performance.now()` before send, `t1` after receive; `rtt = t1 − t0`; `offset = server_now_ms − (Date.now() − rtt/2)`.
- Keep last 8 samples; use the offset from the **minimum-RTT** sample; ignore samples with rtt > 1 500 ms. `serverNow() = Date.now() + offset`.
- On join, take 3 back-to-back samples before starting audio.

**Drift engine (syncPlayer.js, tick every 500 ms while PLAYING)**
```
expected = (serverNow() − started_at_ms) / 1000
actual   = adapter.getCurrentTime()
drift    = actual − expected                        # +: ahead, −: behind
if |drift| > 2.0 s                → adapter.seekTo(expected + seekLatencyComp)
elif |drift| > 0.4 s (HTML5)     → playbackRate = drift > 0 ? 0.97 : 1.03 (preservesPitch = true)
elif |drift| < 0.1 s             → playbackRate = 1.0
YouTube: rates are quantized → seek-only, threshold 1.0 s, max one seek per 5 s
```
- `seekLatencyComp` learned as EWMA of (time between seek call and `playing`/`seeked` event), default 150 ms.
- Backgrounded tabs: on `visibilitychange → visible`, force an immediate poll + hard resync.
- Track change detection: `queue_item_id` differs → crossfade 300 ms to the preloaded next element.
- Preload: when `remaining < 15 s`, load the #1 queued track into a second hidden `<audio>` element.

### 7.4 Advancement (`rooms/services/advance.py`)
```
def advance(room_id, expected_item_id, reason):
    with transaction.atomic():
        room = Room.objects.select_for_update().get(pk=room_id)          # lock #1
        if room.current_queue_item_id != expected_item_id: return NOOP   # CAS → exactly-once
        finish current: status = PLAYED|SKIPPED, ended_at=now, end_reason
        nxt = ranked QUEUED items .select_for_update(skip_locked=False).first()
        if nxt is None:
            room.state = IDLE; current = None
        else:
            source, duration = resolve_playback(nxt.track)               # pure DB, no network
            nxt.status = PLAYING; started_at = now; snapshot source/duration
            room.current_queue_item = nxt; room.track_started_at = now; paused_offset_ms = 0
        room.state_version += 1; emit TRACK_STARTED / SKIPPED events
    on_commit: schedule Auto-DJ lookahead check (same request, after commit)
```
Triggers: lazy check in `GET /state/`, quorum reached, host skip, track removal of the current item.

### 7.5 Search pipeline (`catalog/search/`)

**Normalization (`normalize.py`)**
1. NFKC, lowercase, ascii-fold diacritics (keep original for display), strip punctuation except digits/`:`.
2. Tokenize; spell-fix tokens with `len ≥ 4` against the **lexicon vocabulary** using `difflib.get_close_matches(tok, vocab, n=1, cutoff=0.82)` ("loofy" → "lofi", "malyalam" → "malayalam").
3. Extract:
   - count: `(\d{1,3})\s*(songs?|tracks?|hits?)` → `limit` clamped 5–50 (default 25)
   - year: `\b(19[5-9]\d|20[0-4]\d)\b`; decade: `90s` → 1990–1999
   - time cue: `3am`, `3:00 a.m.`, `midnight`, `sunrise` → scene tag (`late_night`, `morning`)
   - languages, moods, genres, scene words via lexicon
4. Remove filler stopwords (`song, songs, list, playlist, for, me, some, the, a, of, play, give, best, top`).
5. **Canonical key**: `lang:malayalam|mood:romantic|year:2026|n:25|tok:tovino` (each facet sorted) — "romantic malayalam 2026 tovino songs" and "tovino romantic songs 2026 malayalam" share one cache row.

**Lexicon (`lexicon.py`)** — static, versioned Python dicts:
- Languages (≈14): malayalam, tamil, telugu, kannada, hindi, punjabi, bengali, marathi, english, korean, japanese, spanish, arabic, instrumental.
- Moods (12, the Auto-DJ mood dimensions): chill, romantic, energetic, happy, sad, melancholic, focus, party, dreamy, nostalgic, devotional, aggressive.
- Genres (≈16 families): lofi, pop, rock, hiphop, edm, indie, classical, carnatic, ghazal, jazz, rnb, metal, folk, ambient, film (filmi), devotional.
- Scene → expansion map (Layer-2 fallback for scenes): e.g. `drive/driving/highway` → `["night drive synthwave", "road trip songs", "{lang} travel songs"]`, `rain` → `["rainy day acoustic", "monsoon {lang} melodies"]`, `greenery/nature/garden` → `["acoustic nature calm", "indie folk morning"]`, `coding/study/focus` → `["lofi beats focus", "ambient study"]`, `late_night` → `["late night chill", "slowed reverb"]`.

**Intent classification (`intent.py`)**
| Intent | Rule (evaluated in order) |
|---|---|
| EXACT | quoted text, or `" by "` pattern, or best local FULLTEXT match has `difflib.SequenceMatcher` ratio ≥ 0.85 against residual tokens |
| ENTITY | ≥ 1 of {language, year, genre, known artist in catalog} and ≤ 3 residual non-lexicon tokens |
| SCENE | ≥ 3 residual non-lexicon tokens, or scene cue words / time cues present, and no strong entity |

**Layer 3 – LLM Scene Translator (`llm.py`)**
- Only for `SCENE`. Acquire 1 token from bucket `llm` (`capacity = LLM_RPM`, refill `LLM_RPM/60`/s, plus `LLM_RPD` daily cap). No token → Layer-2 expansion (logged as `llm_fallback=rate_limited`).
- Request: system prompt + user scene + extracted facets; `response_format = json_object`, temperature 0.4, max tokens 300, timeout 4 s.
- Pydantic schema:
```python
class SceneTranslation(BaseModel):
    playlist_title: constr(max_length=60)
    queries: conlist(constr(min_length=2, max_length=60), min_length=4, max_length=5)
    mood_tags: list[Literal[*MOODS]]           # ≤ 3
    target_bpm: tuple[int, int]                # 50–200, min ≤ max
    energy: confloat(ge=0, le=1)
    languages: list[str] = []
```
- Invalid JSON / validation error / timeout / 4xx / 5xx → Layer-2 expansion. User never sees an error.
- Prompt-injection hygiene: scene text is passed as a quoted user field; output is data only (never executed or rendered as HTML).

**Layer 4 – Parallel hydration (`hydrator.py`)**
- Build provider tasks: up to 5 queries × 2 providers = ≤ 10 calls; `ThreadPoolExecutor(max_workers=10)`; per-call timeout 3.5 s; overall deadline 5 s; collect whatever finished.
- iTunes (only when `ITUNES_ENABLED=1`; skipped entirely in V1): `GET https://itunes.apple.com/search?term=<q>&country=IN&media=music&entity=song&limit=25` — guarded by bucket `itunes` (≈18/min/IP); when exhausted, iTunes is skipped for that search (Audius + local catalog still answer).
- Audius: discover host via `GET https://api.audius.co` (cache 10 min, rotate on failure); `GET {host}/v1/tracks/search?query=<q>&app_name=SyncQueue`; stream URL `{host}/v1/tracks/{id}/stream?app_name=SyncQueue`.
- Local catalog: FULLTEXT `MATCH … AGAINST(… IN BOOLEAN MODE)` for each query also contributes (so offline/limited mode still works).
- Map → `TrackDTO`, compute `dedupe_key`, estimate features (§7.8), dedupe (prefer entries with a full stream, then with artwork), filter explicit only if room setting asks (future).
- Persist: `Track.objects.bulk_create(dtos, ignore_conflicts=True, batch_size=200)` → re-select by `(source, external_id)` (MySQL doesn't return ids with `ignore_conflicts`) → create `SearchCache` + `SearchCacheTrack` rows in one transaction.

**Result ranking (`ranking.py`)**
`score = 0.45·text_relevance + 0.20·mood_fit + 0.15·bpm_fit + 0.10·facet_match(language, year) + 0.10·popularity_norm`; round-robin interleave across the LLM queries for variety; max 3 tracks per artist; cut to `limit`.

**Pipeline result**
```json
{ "search_cache_id": 391, "display_title": "3 AM Highway Drive", "intent": "SCENE",
  "layer": "L3", "cached": false, "limit": 25, "facets": {...},
  "tracks": [ {track}, ... ], "crate_id": 77, "timing_ms": {"parse": 1.2, "llm": 820, "hydrate": 2140, "db": 35} }
```

### 7.6 Suggest (`catalog/suggest.py`) — < 20 ms
Input `q` (≥ 2 chars, ≤ 64). Three cheap sources merged into ≤ 8 suggestions:
1. **Lexicon completions** (in-memory, µs): languages/moods/genres starting with the last token → "malayalam", "malayalam lofi".
2. **Recent playlists**: `SearchCache WHERE display_title LIKE 'q%' AND expires_at > now() ORDER BY hit_count DESC LIMIT 3`.
3. **Tracks**: single token → `search_key LIKE 'q%'` (index range scan); multi-token → `MATCH(title,artist,album,mood_tags) AGAINST('+tok1* +tok2*' IN BOOLEAN MODE) LIMIT 5`.
Response items `{type: "track"|"playlist"|"keyword", label, sublabel, track_id?, search_cache_id?}`. `Server-Timing: db;dur=…` header for verification. `Cache-Control: private, max-age=30`.

### 7.7 Queue engine (`queue_eng/services/`)

**Ranking (canonical, used by SQL and UI)**
`ORDER BY is_pinned DESC, is_ai_pick ASC, vote_score DESC, created_at ASC, id ASC`

**Enqueue (single & bulk)**
```
lock Room (ADR-08) → assert not ENDED → membership required
cap check: active = COUNT(QUEUED by user)  (PLAYING not counted)
LISTENER: allowed = max_tracks_per_user − active; bulk inserts the first `allowed` tracks (response lists accepted/rejected with reasons)
HOST / CO_DJ: exempt from the cap for bulk "Queue All" (curation role), still subject to a hard ceiling of 100 queued items per room
dedupe: reject tracks already QUEUED/PLAYING in this room (reason DUPLICATE)
bulk_create QueueItems → if room IDLE & autoplay_on_first_add → advance()
if an AI pick is QUEUED and user tracks were added → AI pick stays but ranks below (no deletion needed)
bump version; emit QUEUED / BULK_QUEUED event
```

**Voting** (`POST /queue-items/{id}/vote/ {value: 1 | -1 | 0}` — set semantics; client toggles by sending 0)
```
lock Room → lock QueueItem (select_for_update)
item must be QUEUED or PLAYING; voter ≠ added_by (no self-votes → 422 SELF_VOTE)
upsert/delete QueueVote; delta = new − old; item.vote_score += delta (F() not needed — row is locked)
bump version
```

**Quorum skip**
```
needed = max(1, ceil(active_listeners × skip_threshold_pct / 100))
active_listeners = members with last_seen_at ≥ now − 30 s and left_at IS NULL (voter's heartbeat refreshed first)
POST requires {queue_item_id}; mismatch with current → 409 STALE_TRACK
insert SkipVote (IntegrityError → already voted, idempotent 200)
recount; if votes ≥ needed → advance(reason=VOTE_SKIP)
DELETE retracts a vote (only while item still PLAYING)
Re-evaluation: on every state read, if votes ≥ needed (because listeners left), advance lazily.
```
Displayed text: `Skip votes: 3 / 4 needed • 60% quorum`.

**Moderation (CO_DJ/HOST)**: pin/unpin (max 3 pinned), remove (`REMOVED` + `end_reason`), removing the PLAYING item = force skip. Owners may remove their own QUEUED items.

**Shared crates**: created/updated by the search pipeline when `room_code` is supplied and the caller is a member. `GET /crates/` lists newest first (title, shared_by, count, created). `GET /crates/{id}/` returns tracks + per-track `in_queue` flag. CO_DJ/HOST may delete a crate (removes the crate row, not the cache).

### 7.8 Track features (`catalog/features.py`)
1. **Provider values first**: Audius `genre`, `mood`, (and `bpm` if present in the response) → `feature_source = PROVIDER`.
2. **Heuristic estimator** for missing values (`HEURISTIC`):
   - Genre priors table, e.g. lofi (bpm 80, energy 0.30, moods chill/focus/dreamy), edm (126, 0.85, party/energetic), hiphop (92, 0.65), rock (120, 0.75), pop (110, 0.62), classical (72, 0.20), ambient (70, 0.15), film (100, 0.55), devotional (85, 0.30, devotional), ghazal (75, 0.25, romantic/melancholic).
   - Keyword adjustments from title/album: `remix|club|mashup` energy +0.15, bpm ×1.08; `unplugged|acoustic|lullaby` energy −0.20; `slowed|reverb` bpm ×0.85 + dreamy/late-night; `love|pranayam|ishq|kadhal` +romantic; `sad|broken|pain` +sad; `party|dance` +party.
   - Search context: moods/language of the query that hydrated the track (when strong) are added with lower weight.
3. **Optional LLM enrichment** (`recompute_features --llm`): batches of 25 tracks per call, only when the `llm` bucket has spare tokens (never at user time).

**Feature vector** (`feature_vec`, length 1 + 1 + 12 + 16 + 14 = 44, weighted, L2-normalized):
| Block | Encoding | Weight |
|---|---|---|
| bpm | `(clamp(bpm, 60, 180) − 60) / 120` | 1.0 |
| energy | `energy_score` | 1.5 |
| moods (12) | multi-hot, divided by √k | 1.0 |
| genre families (16) | one-hot | 0.8 |
| language (14) | one-hot (zeros if unknown) | 1.2 |

### 7.9 AI Auto-DJ (`ai_dj/`)

**Lookahead trigger** (after any commit that changes queue/playback, and on lazy state reads, at most once per 5 s per room):
`room.auto_dj_enabled AND room.state == PLAYING AND no QUEUED items with is_ai_pick = false AND no QUEUED AI pick` → compute pick **outside any lock** → then `lock Room`, re-check condition, insert `QueueItem(is_ai_pick=True, added_by=None)`, emit `AUTO_DJ_PICK`.
Also: if the room went `IDLE` because the queue ran dry, the same routine immediately inserts and starts a pick (safety net).

**Taste vector**
```
history = last 50 PLAYED/SKIPPED items in room (newest first, k = 0…)
weight(item) = base × 0.93^k
  base = +2.0  if vote_score > 0 and end_reason == COMPLETED
         +1.0  if vote_score == 0 and COMPLETED
         +0.25 if vote_score < 0 and COMPLETED
         −1.5  if end_reason == VOTE_SKIP
         −0.5  if end_reason == HOST_SKIP
taste = Σ weight·vec / Σ|weight|
target = normalize(0.7·taste + 0.3·vec(current track))      # continuity for smooth transitions
```
Cold start (no history): seed from current track; else from the room's most recent crate's tracks; else global "chill" prior.

**Candidates** (SQL prefilter, ≤ 2 000 rows): tracks with a playable source, `id NOT IN` (played in this room or currently queued), and (`language` ∈ room's top-2 languages OR shares a mood tag OR `ABS(energy_score − target_energy) ≤ 0.25`). Vectors loaded from `feature_vec` into a numpy matrix → cosine = `M @ target`.

**Score** = `cos − 0.30·[artist == current artist] − 0.15·[artist in last 5 played] − 0.20·[track skipped earlier in room] + 0.05·popularity_norm + U(0, 0.01)`; pick argmax.

**Pool refill**: if < 30 candidates, enqueue a background-ish refill (runs in the request thread **after** response via `on_commit` + thread, guarded by bucket `hydrate:room:<id>` = 1 per 10 min) with seed queries derived from target (`"{top_lang} {top_mood} {top_genre}"`). `seed_catalog` (§13.4) guarantees a baseline pool from day one.

### 7.10 Session Vibe Recap & Badges (`ai_dj/recap.py`, `badges.py`)

**Stats** (`stats_json`)
- `tracks_played`, `tracks_skipped`, `ai_picks`, `total_listening_ms`, `unique_contributors`, `peak_listeners`.
- `skip_survival_rate = completed / (completed + vote_skipped)`.
- `energy_arc`: list of `{t_min, bpm, energy, title}` per played track; `start` = mean of first 3, `peak` = max rolling-3 mean, `end` = mean of last 3.
- `arc_shape` (deterministic): slope & variance of energy series, pattern shapes checked first (a slope over normalized time is dominated by where the session ends) →
  `PEAK_AND_LAND` (peak of rolling-3 mean in middle third, start and end < peak − 0.15), `ROLLERCOASTER` (std of the detrended series > 0.2), `SLOW_BURN` (slope > +0.1), `COOL_DOWN` (slope < −0.1), else `STEADY_CRUISE`.
- `top_moods`, `top_genres`, `top_languages`.
- Per user: `tracks_added`, `net_upvotes_received` (Σ vote_score of own items), `upvote_efficiency = net_upvotes_received / tracks_added`, `skip_votes_cast`, `skip_alignment = skip votes on items that ended VOTE_SKIP / skip votes cast`, `distinct_genres_added`, `night_adds` (added 00:00–04:59 in `room.timezone`), `upvotes_cast`, `crates_shared`, `present_ms`.

**Badges** (each awarded to exactly one user; ties → earlier `joined_at`)
| Badge | Criterion | Minimum |
|---|---|---|
| 🏛 The Vibe Architect | max `net_upvotes_received` | > 0 |
| 🛡 The Gatekeeper | max `skip_alignment` | ≥ 2 skip votes cast |
| 🧭 The Explorer | max `distinct_genres_added` | ≥ 3 |
| 🦉 Night Owl | max `night_adds` | ≥ 1 |
| Fallbacks (so **every** participant gets one): 🔥 The Hype Machine (most upvotes cast), 📦 The Curator (most crates shared), 🎧 The Loyal Listener (longest presence) — assigned in that order to users without a primary badge; everyone else: 🎵 The Crowd |

**Narrative**: deterministic template per `arc_shape` filled with stats ("You opened at a mellow 84 BPM, peaked at 128 during *Track X* added by Anu, and landed softly…"). If the `llm` bucket has spare capacity, an optional one-shot polish (≤ 120 words, JSON `{summary}`), else template. Never blocks: generation ≤ 50 ms without LLM.

**Caching**: `GET /recap/` returns stored recap if `source_version == room.state_version` or `is_final`; else regenerates (rate: once per 60 s per room). On `ENDED`, final recap generated and frozen.

### 7.11 RBAC matrix
| Action | HOST | CO_DJ | LISTENER |
|---|:-:|:-:|:-:|
| Search, suggest, preview, view crates | ✔ | ✔ | ✔ |
| Add track / Queue All (capped) | ✔ (cap-exempt bulk) | ✔ (cap-exempt bulk) | ✔ (capped) |
| Up/down vote, skip vote | ✔ | ✔ | ✔ |
| Remove own queued track | ✔ | ✔ | ✔ |
| Pin / unpin, remove any track, delete crate | ✔ | ✔ | ✗ |
| Play / pause / seek / force-skip | ✔ | ✗ | ✗ |
| Room settings (quorum %, cap, Auto-DJ, public) | ✔ | ✗ | ✗ |
| Promote/demote CO_DJ, transfer HOST | ✔ | ✗ | ✗ |
| End room | ✔ | ✗ | ✗ |

DRF permission classes (object-level, resolved from `code` URL kwarg, membership cached on `request`): `IsRoomMember`, `IsRoomHostOrCoDJ`, `IsRoomHost`, `IsQueueItemOwnerOrCoDJ`. UI hides buttons too, but the server is the authority.

---

## 8. REST API Contract

Base `/api/`, JSON, session auth. OpenAPI at `/api/schema/`, Swagger UI at `/api/docs/`.

**Error envelope** (custom exception handler):
```json
{ "error": { "code": "QUEUE_CAP_REACHED", "message": "You already have 5 tracks queued.", "details": {"cap": 5} } }
```
Codes: `VALIDATION_ERROR 400`, `NOT_AUTHENTICATED 401`, `FORBIDDEN_ROLE 403`, `NOT_A_MEMBER 403`, `NOT_FOUND 404`, `ROOM_ENDED 409`, `STALE_TRACK 409`, `DUPLICATE_IN_QUEUE 409`, `QUEUE_CAP_REACHED 422`, `SELF_VOTE 422`, `PIN_LIMIT 422`, `THROTTLED 429` (only for abusive client rates, never upstream limits), `UPSTREAM_DEGRADED` (warning flag in body, not an error status).

### 8.1 Auth & accounts
| Endpoint | Method | Auth | Notes |
|---|---|---|---|
| `/api/auth/csrf/` | GET | Public | sets `csrftoken` cookie |
| `/api/auth/register/` | POST | Public | `{username, email, password, display_name?}` → logs in |
| `/api/auth/login/` | POST | Public | `{username_or_email, password}`; throttle 10/min/IP |
| `/api/auth/logout/` | POST | Auth | |
| `/api/auth/me/` | GET, PATCH | Auth | profile (display_name, avatar_color) |
| `/api/auth/me/sessions/` | GET | Auth | session history: rooms joined, role, dates, badge, recap link (paginated) |

### 8.2 Rooms
| Endpoint | Method | RBAC | Notes |
|---|---|---|---|
| `/api/rooms/` | GET | Auth | `?scope=public|mine`; public = non-ended, active in last 2 h |
| `/api/rooms/` | POST | Auth | `{name, is_public, skip_threshold_pct?, max_tracks_per_user?, auto_dj_enabled?, timezone}` → HOST |
| `/api/rooms/{code}/` | GET | Auth | room meta (no queue) — used by join page preview |
| `/api/rooms/{code}/join/` | POST | Auth | idempotent; LISTENER; rejoin clears `left_at` |
| `/api/rooms/{code}/leave/` | POST | Member | |
| `/api/rooms/{code}/state/` | GET | Member | `?v=&e=` delta snapshot + heartbeat + lazy advance |
| `/api/rooms/{code}/settings/` | PATCH | HOST | quorum %, cap, Auto-DJ, public, name |
| `/api/rooms/{code}/playback/` | POST | HOST | `{action: play|pause|seek|skip, position_ms?, queue_item_id?}` |
| `/api/rooms/{code}/end/` | POST | HOST | final recap generated |
| `/api/rooms/{code}/members/` | GET | Member | role, presence, display |
| `/api/rooms/{code}/members/{user_id}/role/` | PATCH | HOST | `{role: CO_DJ|LISTENER|HOST}` (HOST = transfer) |
| `/api/rooms/{code}/events/` | GET | Member | `?after_id=` activity feed pagination |

### 8.3 Queue
| Endpoint | Method | RBAC | Notes |
|---|---|---|---|
| `/api/rooms/{code}/queue/` | POST | Member | `{track_id}` or `{search_cache_id, track_ids?}` or `{crate_id, track_ids?}` → `{accepted:[…], rejected:[{track_id, reason}]}` |
| `/api/queue-items/{id}/` | DELETE | owner (QUEUED) / CO_DJ+ | |
| `/api/queue-items/{id}/vote/` | POST | Member | `{value: 1|-1|0}` → `{vote_score, my_vote}` |
| `/api/queue-items/{id}/pin/` | POST, DELETE | CO_DJ+ | |
| `/api/rooms/{code}/skip-vote/` | POST, DELETE | Member | `{queue_item_id}` → `{votes, needed, active, advanced}` |
| `/api/rooms/{code}/crates/` | GET | Member | |
| `/api/rooms/{code}/crates/{id}/` | GET, DELETE | Member / CO_DJ+ | |

### 8.4 Catalog
| Endpoint | Method | RBAC | Notes |
|---|---|---|---|
| `/api/catalog/suggest/?q=` | GET | Auth | throttle 120/min/user |
| `/api/catalog/search/` | POST | Auth (+Member if `room_code`) | `{q, room_code?}`; throttle 20/min/user |
| `/api/catalog/playlists/{search_cache_id}/` | GET | Auth | re-open a drawer |
| `/api/catalog/tracks/{id}/` | GET | Auth | detail + preview URL |

### 8.5 AI
| Endpoint | Method | RBAC | Notes |
|---|---|---|---|
| `/api/rooms/{code}/recap/` | GET | Member (or past member if ENDED) | stats, badges, narrative |

### 8.6 Ops
`/healthz/` (DB ping, 200/503), `/api/schema/`, `/api/docs/`.

### 8.7 State response (full)
```json
{
  "changed": true, "version": 1842, "server_now_ms": 1795417200123, "last_event_id": 9311,
  "room": {"code": "NWC842", "display_code": "NWC-842", "name": "Hostel 4B", "state": "PLAYING",
           "settings": {"skip_threshold_pct": 60, "max_tracks_per_user": 5, "auto_dj_enabled": true, "is_public": true}},
  "me": {"user_id": 7, "role": "LISTENER", "my_active_count": 2, "can": {"playback": false, "moderate": false}},
  "playback": { ...§7.2 ..., "track": {"id": 55, "title": "...", "artist": "...", "artwork_url": "...", "bpm": 92, "energy": 0.61},
                "added_by": {"id": 3, "display_name": "Anu"}, "is_ai_pick": false },
  "skip": {"votes": 3, "needed": 4, "pct": 60, "active_listeners": 6, "i_voted": true},
  "queue": [ {"id": 813, "rank": 1, "track": {...}, "added_by": {...}, "vote_score": 4, "my_vote": 1,
              "is_pinned": false, "is_ai_pick": false, "created_at_ms": 1795417100000} ],
  "members": [ {"user_id": 3, "display_name": "Anu", "role": "HOST", "active": true, "avatar_color": "#7C5CFF"} ],
  "crates": [ {"id": 77, "title": "3 AM Highway Drive", "shared_by": "Rahul", "track_count": 25} ],
  "events": [ {"id": 9311, "type": "QUEUED", "actor": "Meera", "payload": {"title": "..."}, "at_ms": 1795417190000} ]
}
```
Unchanged: `{"changed": false, "version": 1842, "server_now_ms": …, "skip": {...}, "active_listeners": 6, "events": []}`.
Implementation: one `Room` read (+ CAS lazy-advance check), one membership heartbeat `UPDATE … WHERE last_seen_at < now−10s`, one active-count query; full snapshot only when version changed (≈ 5 queries with `select_related`, < 15 ms).

---

## 9. Frontend Plan

### 9.1 Pages (Django templates + one ES module entry each)
| Route | Template | Entry module |
|---|---|---|
| `/` | landing.html | pages/landing.js (join-by-code box, CTA) |
| `/login`, `/register` | auth/*.html | pages/auth.js |
| `/lobby` | lobby.html | pages/lobby.js (public rooms, my rooms, create dialog) |
| `/r/<code>` | room.html | pages/room.js (studio) |
| `/r/<code>/recap` | recap.html | pages/recap.js |
| `/me/history` | history.html | pages/history.js |

`/r/<code>` for a non-member shows a "Join NWC-842 — Hostel 4B (6 listening)" card before entering.

### 9.2 Room studio layout
```
Desktop (≥ 1100 px)  CSS Grid: 340px | 1fr | 380px
┌───────────────┬─────────────────────────────┬──────────────────┐
│ [Search][Crates][Activity] │  NOW PLAYING                │ UP NEXT (ranked) │
│ combobox      │  artwork / YouTube iframe   │  ▲ 4 ▼  title    │
│ suggest list  │  <canvas> visualizer        │  pinned / AI tag │
│ playlist      │  progress (server clock)    │  …               │
│ drawer        │  host controls              │──────────────────│
│  ▶ + per row  │  Skip bar 3/4 • 60%         │ LISTENERS (6●)   │
│  Queue All    │  added by · AI badge        │ roles, presence  │
└───────────────┴─────────────────────────────┴──────────────────┘
Tablet: 2 columns (search drawer becomes slide-over).  Mobile: Now Playing pinned top, bottom tab bar [Queue | Search | Crates | People].
```
Design tokens in `tokens.css` (dark theme default, accent violet/teal, 8 px spacing scale, `prefers-reduced-motion` honored).

### 9.3 Modules
| Module | Responsibilities |
|---|---|
| `core/api.js` | `api.get/post/patch/del`, reads `csrftoken` cookie → `X-CSRFToken`, JSON parse, maps error envelope → `ApiError(code, message, details)`, AbortController support, 401 → redirect to login |
| `core/clock.js` | pure functions `addSample`, `bestOffset`, `serverNow` (unit-tested with `node --test`) |
| `core/store.js` | `createStore(initial)` with `subscribe(selector, cb)`; holds snapshot, optimistic overlays |
| `room/roomSync.js` | polling loop with adaptive interval, `?v=&e=`, merges events, backoff on network errors (2→4→8 s, banner "Reconnecting…") |
| `player/syncPlayer.js` | owns active adapter, source switching, drift engine (§7.3), preload next, `duck(level, ms)` / `unduck()`, autoplay unlock overlay |
| `player/adapters/html5Adapter.js` | `<audio crossorigin="anonymous">` → `MediaElementSource → GainNode → AnalyserNode → destination`; if CORS fails (media error / tainted), rebuild without `crossorigin` and without analyser, flag `visualizerMode = "synthetic"` |
| `player/adapters/youtubeAdapter.js` | loads IFrame API once, player ≥ 200×200 visible (ToS), `getCurrentTime`, `seekTo(s, true)`, `setVolume(0–100)` |
| `player/visualizer.js` | 48 bars, DPR-aware canvas, `requestAnimationFrame` paused when hidden; synthetic mode = bpm-driven pulse |
| `player/previewPlayer.js` | single shared `<audio>`; on play → `syncPlayer.duck(0.15, 300ms)`; on end/stop/30 s/another preview → `unduck(400ms)`; preview state shown on the row |
| `search/searchController.js` | ARIA combobox (↑/↓/Enter/Esc), 250 ms debounce, abort stale requests, Enter = smart search, skeleton loader with "Translating your scene…" for SCENE, playlist drawer with Queue All (shows "5 of 25 will be added — cap" for listeners) |
| `room/queueView.js` | keyed list rendering, optimistic votes (rollback on error), **FLIP** animations on rank change, AI badge, pin icon, remove button by permission |
| `room/skipBar.js` | progress bar, "Vote skip" toggle, disabled when stale |
| `room/cratesView.js` | crate list → expandable tracks with preview / add / in-queue state |
| `room/membersView.js` | presence dots, role chips, host menu (promote/demote/transfer) |
| `room/activityView.js` | event feed ("Meera searched '3 AM drive' → 25 tracks") |
| `room/hostControls.js` | play/pause/skip/settings dialog |
| `pages/recap.js` | energy-arc SVG line chart (hand-rolled), stats cards, badge grid, share-as-image (canvas export) |

Rendering rules: never `innerHTML` with server data — build nodes with `textContent` (XSS). Template `<template>` elements cloned for rows.

### 9.4 Accessibility & UX
- Keyboard reachable everything; visible focus rings; `aria-live="polite"` for "Track skipped by vote", rank changes summarized.
- Color contrast ≥ 4.5:1; icons have labels.
- Toasts for errors mapped from error codes with human copy.
- "Tap to join audio" overlay explains autoplay; persists the unlock for the tab.

---

## 10. Security Plan
| Area | Measure |
|---|---|
| Auth | Django sessions, HttpOnly + Secure + SameSite=Lax cookies, password validators, login throttle 10/min/IP, session rotation on login |
| CSRF | `SessionAuthentication` enforces CSRF; `X-CSRFToken` on all mutating fetches; `CSRF_TRUSTED_ORIGINS` set |
| RBAC | object-level DRF permissions on every room-scoped view; tests per matrix cell |
| Input | DRF serializers with bounds (q ≤ 200 chars, pct 1–100, cap 1–50, bulk ≤ 50 ids); ORM only, no raw SQL except FULLTEXT with parameters |
| XSS | `textContent` rendering; Django autoescape in templates; CSP |
| CSP | V1: `default-src 'self'; script-src 'self'; img-src 'self' data:; media-src 'self' https://api.audius.co https://creatornode.audius.co https://validator.eeba4a6ca56a0d87af802270217c2a51.r2.cloudflarestorage.com blob:; connect-src 'self'`. Exact hosts from the Phase 1 spike (`docs/spikes.md`); re-probe in Step 9.2. Provider artwork is off (placeholder covers), iTunes is off, and YouTube hosts (`script-src`/`frame-src https://www.youtube.com https://s.ytimg.com`) are added only when `YOUTUBE_ENABLED=1`. Never use wildcard provider hosts. |
| Headers | HSTS, `X-Content-Type-Options`, `Referrer-Policy: same-origin`, `X-Frame-Options: DENY` (pages), `Permissions-Policy` |
| Abuse | DRF scoped throttles (DatabaseCache): suggest 120/min, search 20/min, vote 60/min, skip 20/min, state 120/min, join 10/min, create room 5/h |
| Room codes | ~6.2 M space + join throttle; private rooms not listed |
| Secrets | env only; `.env` git-ignored; GitHub Actions secrets for deploy |
| Upstream | all outbound calls with timeouts, no redirects to arbitrary hosts, response size limits (1 MB), URLs from providers validated (`https` + allow-listed hosts) before storing |
| LLM | scene text length-capped, no tool use, output schema-validated, never rendered as HTML |
| Privacy | only username/display name exposed in rooms; emails never in room payloads |

---

## 11. Performance Budgets & How They're Met
| Path | Budget (server) | Technique |
|---|---|---|
| `GET /state/` unchanged | < 5 ms | single indexed Room read + throttled heartbeat write + indexed count |
| `GET /state/` changed | < 15 ms | `select_related`, ranked index, ≤ 50 queue rows, ≤ 20 crates, ≤ 50 events |
| Suggest | < 20 ms p95 | lexicon in memory, prefix index range scans, FULLTEXT boolean, LIMITs |
| Search cache hit | < 10 ms p95 | unique-key lookup + `SearchCacheTrack` join ordered by position |
| Search cold | < 5 s p95 | parallel providers, hard deadline, partial results |
| Vote / skip | < 20 ms | short transactions, row locks only |
| Auto-DJ pick | < 15 ms | indexed prefilter ≤ 2 000 rows, numpy matmul on precomputed vectors |
| Recap | < 50 ms | aggregates over one room's rows |

Verification: `Server-Timing` header + a `bench` pytest marker running 200 iterations against seeded data and asserting p95.

---

## 12. Testing Strategy
- **Runner**: pytest + pytest-django against **real MySQL 8** (Docker locally, service container in CI) — `select_for_update`, FULLTEXT and DESC indexes can't be faithfully tested on SQLite.
- **Fixtures**: factory-boy factories for User, Room, Membership, Track (with vectors), QueueItem; `freezegun` for clock logic; `responses` for iTunes/Audius/YouTube/LLM HTTP mocks; `FakeLLMProvider`.

| Suite | Key cases |
|---|---|
| Parser / normalize | counts, years, decades, time cues, spell-fix ("loofy"), canonical key equality across word orders, stopwords, Malayalam/Tamil transliterations |
| Intent | EXACT vs ENTITY vs SCENE table-driven cases (≥ 30) |
| LLM layer | valid JSON, invalid JSON → fallback, timeout → fallback, bucket empty → fallback, schema violations |
| Rate bucket | refill math, daily cap, concurrent acquire from threads (no over-issue) |
| Hydrator | partial provider failure, deadline, dedupe preference, bulk insert idempotency |
| Suggest | prefix + FULLTEXT behavior, < 20 ms bench |
| Enqueue | cap for LISTENER, exemption for CO_DJ/HOST bulk, duplicates, ENDED room, autoplay on first add |
| Voting | set semantics, toggle, self-vote rejected, score correctness |
| **Concurrency** (`transaction=True`, threads) | 6 simultaneous skip votes → exactly one advance & one SKIPPED item; 30 concurrent votes → exact `vote_score`; 2 parallel enqueues at cap−1 → one accepted; concurrent lazy-advance from 5 state polls → one transition |
| Quorum math | ceil rules, active window, listener leaving triggers lazy skip, stale track 409 |
| Advance | ranking order (pin > user > AI, votes, FIFO), IDLE on empty, source/duration snapshot |
| Auto-DJ | taste weights, cold start, artist penalties, exclusion of played, lookahead inserts exactly one pick, AI pick ranks below new user tracks |
| Recap | arc shape classification, badge criteria & tie-breaks, every member gets a badge, Night Owl timezone |
| RBAC | parametrized matrix: every endpoint × role → expected status |
| API contract | drf-spectacular schema generation passes with no warnings |
| JS (node --test) | clock best-offset selection, drift decision function, ranking comparator parity with SQL |
| E2E smoke (Playwright, optional Day 10) | two browser contexts in one room: join, add, vote re-rank, skip quorum, positions within 400 ms |

Coverage target: ≥ 85 % lines on `services/`, `search/`, `ai_dj/`.

---

## 13. DevOps

### 13.1 Containers (`docker-compose.yml`)
| Service | Image | Notes |
|---|---|---|
| `db` | mysql:8.0 | `my.cnf` mounted, named volume, healthcheck `mysqladmin ping` |
| `web` | built from `deploy/Dockerfile` (python:3.12-slim, multi-stage, non-root) | entrypoint: wait-for-db → `migrate` → `createcachetable` → `collectstatic` → gunicorn (`gthread`, 3×8, timeout 30, `--access-logfile -`) |
| `scheduler` | same image | loop every 5 min: `sweep_rooms`, `purge_search_cache`, `finalize_recaps` |
| `nginx` | nginx:1.27-alpine | serves `/static/` (immutable cache headers, hashed via `ManifestStaticFilesStorage`), proxies rest, gzip, security headers, TLS (certbot certs volume) |

`docker-compose.dev.yml`: `runserver`, source bind-mount, DEBUG=1, MySQL exposed on 3306.

### 13.2 CI (`.github/workflows/ci.yml`)
1. `ruff check` + `ruff format --check`.
2. `python manage.py makemigrations --check --dry-run`.
3. pytest with `mysql:8.0` service (same `my.cnf` flags via command args), coverage report artifact.
4. `node --test tests_js/`.
5. `manage.py spectacular --validate --fail-on-warn`.
6. Docker build (push to GHCR on `main`).

### 13.3 Deployment
- **Target**: one small Linux VM (2 vCPU / 4 GB) running the compose stack, DNS + Let's Encrypt. (Alternative: Azure App Service for Containers + Azure Database for MySQL Flexible Server — same image, `DATABASE_URL` swap.)
- `deploy.yml` (manual dispatch): SSH → `docker compose pull && docker compose up -d && docker compose exec web python manage.py migrate`.
- Backups: nightly `mysqldump` to object storage (cron on VM), 7-day retention.

### 13.4 Management commands
| Command | Purpose |
|---|---|
| `seed_catalog` | runs ~60 seed queries (14 languages × moods/genres, e.g. "malayalam romantic", "tamil kuthu", "lofi focus", "hindi 90s") through the hydrator respecting buckets → baseline catalog of ~1 500 tracks for Auto-DJ & suggest |
| `sweep_rooms` | end rooms inactive 30 min (final recap), host transfer, compact old events (> 7 days) |
| `purge_search_cache` | delete expired caches not referenced by live crates |
| `finalize_recaps` | ensure ended rooms have final recaps |
| `recompute_features [--llm]` | rebuild `feature_vec`, optional LLM enrichment |

### 13.5 Observability
- JSON logs with `request_id`, `user_id`, `room_code`, `duration_ms`.
- Counters logged per search: `layer`, `cache_hit`, `llm_fallback_reason`, provider latencies/failures.
- `Server-Timing` on API responses; `/healthz/` for uptime checks.
- Django admin for every model (read-mostly list views with filters) for live debugging.

---

## 14. 10-Day Execution Roadmap

Each day ends with green CI and a short demo against the exit criteria.

### Day 1 — Foundation
- Project scaffold (§4), settings split, env loading, ruff/pytest config, docker-compose.dev with MySQL + `my.cnf`.
- `core`: request-id & Server-Timing middleware, error envelope handler, `timeutils` (UTC ms helpers).
- `accounts`: custom User, register/login/logout/me/csrf APIs, templates for auth pages.
- **Spikes (time-boxed 2 h)**: verify iTunes preview & artwork hosts, Audius host discovery + stream CORS behavior, whether Audius needs an API key; record findings in CSP & adapters. *Done — see `docs/spikes.md`: Audius enabled (stream chain + CORS verified), provider artwork and iTunes disabled, YouTube deferred.*
- **Exit**: register/login works via browser and Swagger; CI runs on MySQL.

### Day 2 — Data layer & rooms
- All 13 models, migrations (incl. FULLTEXT RunSQL, circular FK second migration), admin.
- Room code generator (ADR-13), create/list/detail/join/leave, membership + roles, RBAC permission classes, role PATCH, settings PATCH, end.
- RoomEvent emitter + `state_version` bump helper (`bump(room)` used inside transactions).
- **Exit**: RBAC matrix tests pass for room endpoints; migrations reproducible from zero.

### Day 3 — Search layers 1–2 + suggest
- Lexicon, normalize, parser, intent classifier, canonical keys, SearchCache read-through.
- Suggest endpoint (lexicon + playlists + tracks), Server-Timing, bench test.
- Feature estimator + vector builder.
- **Exit**: parser/intent table tests green; suggest p95 < 20 ms on 5 000 seeded tracks.

### Day 4 — Layers 3–4 + crates
- Rate bucket service (MySQL), LLM provider abstraction + Pydantic schema + fallbacks.
- Providers (iTunes, Audius), hydrator with deadline, dedupe, bulk persist, ranking/interleave.
- Search endpoint + auto-publish crates + `SEARCHED` events; crates endpoints.
- `seed_catalog` command; run it.
- **Exit**: "songs for a 3:00 a.m. driving" returns a titled playlist in < 5 s cold and < 10 ms warm; LLM disabled still returns a sensible playlist.

### Day 5 — Queue engine & playback clock
- Enqueue (single/bulk/crate), anti-hogging, duplicates, pin/remove, votes (set semantics), ranking query.
- Playback service: play/pause/seek/skip, `advance()` with CAS, playable-source resolution, lazy advance in state read.
- State snapshot endpoint (delta + heartbeat + active count).
- **Exit**: concurrency tests (votes, enqueue cap race, concurrent lazy advance) green.

### Day 6 — Quorum skip, Auto-DJ, recap
- Skip-vote POST/DELETE, quorum math, stale-track guard, lazy re-evaluation.
- Auto-DJ: taste vector, candidate prefilter, numpy scoring, lookahead, pool refill guard.
- Recap stats, arc shape, badges, narrative templates (+ optional LLM polish), recap endpoint & caching, final recap on end.
- Optional YouTube resolver behind flag.
- **Exit**: 6-thread simultaneous skip test → exactly one transition; Auto-DJ pick < 15 ms; recap gives every member a badge.

### Day 7 — Frontend core
- Design tokens, base layout, landing/auth/lobby pages.
- `api.js`, `clock.js`, `store.js`, `roomSync.js` (adaptive polling), room studio skeleton, now-playing card.
- `syncPlayer.js` + HTML5 adapter (gain, analyser, CORS fallback) + autoplay unlock + drift engine + preload.
- **Exit**: two browsers in one room hear the same audio within ±400 ms (measured via debug overlay showing drift).

### Day 8 — Frontend features
- Search combobox + playlist drawer + previewPlayer with ducking; crates tab; activity feed.
- Queue view with optimistic votes + FLIP animations; skip bar; members panel; host controls & settings dialog.
- YouTube adapter (if flag on), visualizer (real + synthetic), recap page with SVG energy arc, history page.
- Responsive tablet/mobile layouts, a11y pass.
- **Exit**: full user journey demoable on desktop + mobile emulation.

### Day 9 — Hardening & tests
- Complete RBAC parametrized matrix, recap/auto-DJ edge cases, JS node tests, throttles, CSP/security headers, error copy.
- drf-spectacular annotations (examples for state, search, queue), `--validate`.
- Performance bench suite; fix slow queries (`EXPLAIN` on rank/suggest/active-count queries).
- **Exit**: coverage ≥ 85 % on services; schema validates without warnings; benches pass.

### Day 10 — Packaging & deployment
- Production Dockerfile, gunicorn conf, nginx conf, scheduler, compose; CI build & push; deploy workflow.
- Provision VM, DNS, TLS, `.env`, run `seed_catalog`, smoke test with 3+ real devices.
- Optional Playwright two-context E2E.
- README (setup, architecture summary, API docs link, demo script).
- **Exit**: public HTTPS URL; acceptance checklist (§16) all ticked.

---

## 15. Risks & Mitigations
| # | Risk | Impact | Mitigation |
|---|---|---|---|
| R1 | iTunes/Audius audio hosts lack CORS → Web Audio analyser silent | No real visualizer | Detect & rebuild without `crossorigin`; synthetic bpm-driven visualizer; ducking falls back to `audio.volume` |
| R2 | iTunes Search rate limit (~20 req/min/IP) | Slow/empty cold searches | Shared bucket, cache-first, local FULLTEXT + Audius still answer, `seed_catalog` off-peak |
| R3 | Audius API changes / requires API key / host down / storage host changes | Full streams unavailable | Host rotation, configurable key, local catalog keeps answering searches; re-probe redirect hosts before CSP changes; adapters isolated (iTunes fallback only if later cleared) |
| R4 | iTunes previews are only 30 s | Short tracks in room | Source priority prefers Audius full streams; YouTube option; UI labels "Preview" source honestly |
| R5 | YouTube has a separate default 100 `search.list` calls/day; embed terms require verification | Few full-length hits | Lazy resolve only for #1/now playing, cache result & misses, visible ≥ 200×200 player, flag off by default |
| R6 | LLM free-tier RPM/RPD exhaustion | Lower scene quality | Bucket + daily cap + 24 h cache + Layer-2 scene expansion map |
| R7 | Browser autoplay policies | Silent join | Explicit "Tap to join audio" unlock; state visible even before unlock |
| R8 | Mobile background tab throttling → drift | Out-of-sync on return | `visibilitychange` hard resync; seek threshold |
| R9 | Deadlocks between vote/skip/enqueue/advance | 500s under load | ADR-08 lock order, short transactions, retry-once decorator on MySQL 1213 deadlock errors |
| R10 | Polling load as rooms grow | DB pressure | Version short-circuit, heartbeat write throttling, adaptive intervals; SSE upgrade path documented |
| R11 | Sparse feature data (no BPM) | Weak Auto-DJ | Heuristic priors + provider moods + optional batched LLM enrichment; continuity term in target |
| R12 | Provider licensing restrictions (including Apple’s promotional-content and preview-use terms) | Takedown risk | No re-hosting/downloading; iTunes disabled until cleared; Audius API terms reviewed before any public deployment (release gate); credit artist + link Audius permalink; `UPLOAD` deferred |
| R13 | 10-day scope pressure | Missed deadline | Must/Should split below; YouTube adapter, LLM recap polish, Playwright E2E are **Should** |

**Must**: F1 (L1, L2, L4; L3 with fallback), F2, F3 (HTML5 path), F4, F5, F6 (deterministic), F7.
**Should**: YouTube adapter, LLM narrative polish, Playwright E2E, LLM feature enrichment, share-as-image recap.

---

## 16. Acceptance Checklist (Definition of Done)
- [ ] **F1** Typing "malay" shows suggestions; server time < 20 ms (Server-Timing). "Smooth Like Butter" → exact match first. "Malayalam 2026 romantic Tovino song list" → ENTITY playlist. "late night coding vibe 50 songs" → 50-track (or best available) playlist. "songs for a 3:00 a.m. driving" → titled scene playlist; with LLM disabled still returns a sensible playlist. Repeating any query → `cached: true`, < 10 ms.
- [ ] **F2** Preview plays only locally, room ducks to 15 % and restores; Queue All is atomic and reports cap rejections; another member sees the crate within one poll and can preview/queue from it.
- [ ] **F3** Late joiner starts at the correct position; steady-state drift ≤ 400 ms between two devices; pause/resume/seek propagate; track end advances without any client action.
- [ ] **F4** Votes re-rank instantly (optimistic) and consistently across clients; ties FIFO; listener cap enforced; skip bar shows `votes / needed • pct`; simultaneous skip votes → exactly one transition (test-proven).
- [ ] **F5** Emptying the queue while playing never produces silence; next track is badged *AI Auto-DJ Pick*; adding a user track places it above the AI pick; pick computed < 15 ms.
- [ ] **F6** Recap available live and on end; shows start/peak/end energy, tracks played, skip survival, per-user efficiency; four primary badges with documented criteria; every participant receives a badge.
- [ ] **F7** All RBAC matrix cells enforced server-side (parametrized tests); UI hides disallowed controls.
- [ ] Security headers & CSP active; CSRF on all mutations; throttles active.
- [ ] Swagger docs complete with examples; CI green; deployed over HTTPS; `seed_catalog` run.

---

## 17. Post-v1 Backlog
- SSE / Django Channels push transport (drop polling to event-driven).
- Room chat & emoji reactions feeding Auto-DJ signals.
- Spotify/Apple "open in your app" deep links per track (no lock-in, optional).
- Per-user taste profiles across sessions; collaborative filtering once data exists.
- Client-side BPM detection from previews (Web Audio onset analysis) reported back to improve features.
- Moderation: kick/ban, explicit-content room filter.
- Horizontal scale: Redis for buckets/throttles, read replica for catalog.

---

## 18. Assumptions Made
1. Typical room 2–20 listeners; v1 is validated up to 50.
2. India-first catalog (`country=IN`) with multilingual lexicon; UI copy in English.
3. Full-length playback relies on Audius (and optional YouTube). iTunes is preview-only and disabled in V1 until Apple's usage terms are cleared; if enabled later it is labeled as a preview.
4. The "6-character invite code" is 3 letters + 3 digits displayed with a hyphen (`NWC-842`).
5. LLM provider is any OpenAI-compatible endpoint on a free tier; the product is fully functional without it.
6. Uploads (`UPLOAD` source) are out of scope for v1 for licensing reasons.
