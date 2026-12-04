# Performance budgets and query plans

All numbers come from the benchmark suite (`pytest -m bench`) and `scripts/explain_queries.py`,
run on the development machine (Windows 11, Docker Desktop MySQL 8.0, Python 3.12). Benchmarks
are not part of default CI because shared runners are noisy.

## Why server CPU time, not wall-clock, on dev machines

Docker Desktop adds roughly 0.6–1 ms of network latency to every MySQL round-trip and shows large
run-to-run jitter. Production runs MySQL next to the app (~0.1 ms). The benches therefore assert
two host-independent properties — the **number of DB round-trips** per request and the **mean
server CPU time** (`time.process_time`, which excludes waiting on the network) — and print the
local wall-clock p50/p95 for reference. DB execution cost is covered by the query-plan checks
below.

## Budgets (§11)

| Path | Budget | Measured (CPU) | Round-trips | Local wall p95 | Bench |
|---|---|---|---|---|---|
| `GET /state/` unchanged | < 5 ms | 1.7 ms | 2 | ~5 ms | `apps/rooms/tests/test_bench.py` |
| `GET /state/` changed | < 15 ms | 9.0 ms | 8 | ~23 ms | `apps/rooms/tests/test_bench.py` |
| Suggest (5 000 tracks) | < 20 ms | — | 2–3 | < 20 ms (wall) | `apps/catalog/tests/test_bench.py` |
| Search cache hit | < 10 ms | — | 2 | < 10 ms (wall) | `apps/catalog/tests/test_bench.py` |
| Vote | < 20 ms | 8.9 ms | 9 | ~28 ms | `tests/test_benchmarks.py` |
| Skip vote (no advance) | < 20 ms | 4.7 ms | 8 | ~19 ms | `tests/test_benchmarks.py` |
| Auto-DJ pick (2 000 candidates, warm vectors) | < 15 ms | 7–11 ms | 4 | ~10 ms | `apps/ai_dj/tests/test_bench.py` |
| Recap generation (120 items, 15 users) | < 50 ms | 13 ms | 7 | ~40 ms | `tests/test_benchmarks.py` |
| Smart search, cold (live Audius) | < 5 s | — | — | 4.6 s | Phase 4 live check |
| Smart search, warm | < 10 ms | — | — | 5–7 ms | Phase 4 live check |

## Optimizations that came out of measuring

- **State polling** — unchanged polls make two round-trips: the room, its current item and the
  caller's membership in one `FilteredRelation` join; active-listener count and skip voters in
  one query. The events query is skipped when the version is unchanged, which is sound because
  every `emit()` is committed together with a `bump()`. The changed path reads queue and members
  with `.values()` instead of model instances.
- **Search cache hits** — `hit_count` increments are buffered per process and flushed every 30 s
  (and by `sweep_rooms`), removing a durable write from the read path.
- **Auto-DJ** — track vectors are cached per process (bounded, refreshed hourly; `recompute_features`
  clears it), avoiding ~0.9 MB of JSON decoding per pick; penalties are vectorized with NumPy.
- **Rate buckets** — missing bucket rows are created with an idempotent
  `INSERT IGNORE` outside the locking transaction, which removed a deadlock under concurrency.

## Query plans at realistic volume

`tests/test_query_plans.py` seeds 5 000 tracks and 50 rooms × 60 queue items, runs
`ANALYZE TABLE`, and asserts the plans below. On the tiny development database MySQL may
legitimately prefer full scans (for example 28 queue rows), so plans are only asserted at volume.

| Query | Access | Index |
|---|---|---|
| Queue ranking (`ranked_queue`) | `ref` | `idx_queue_rank (room, status, is_pinned DESC, is_ai_pick, vote_score DESC, created_at)` |
| Active listener count | `ref`/`range` | `uq_room_member` / `idx_member_presence` |
| Suggest single-token prefix | `range` | `catalog_track.search_key` |
| Suggest / Layer-2 multi-token | `fulltext` | `ft_tracks (title, artist, album, mood_tags)` |
| Auto-DJ language + energy prefilter | `range` | `idx_track_lang_energy` |
| Lobby (public, live rooms) | `range` | `idx_room_lobby (is_public, state, last_activity_at)` |

Refresh the development-database plans with `python scripts/explain_queries.py`.
