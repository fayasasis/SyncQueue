# Acceptance (§16) — evidence

Status key: ✅ verified locally (tests, benchmarks, or a browser run against the production
Docker stack) · ⏳ needs the production deployment or real devices (release gate, Step 10.7/10.9).

Last local verification: Phase 10, using the production image behind nginx
(`docker compose -f docker-compose.yml -f docker-compose.local.yml up -d --build`).

## F1 — Search

| Criterion | Status | Evidence |
|---|---|---|
| "malay" shows suggestions, server time < 20 ms | ✅ | `apps/catalog/tests/test_suggest.py::test_suggest_merges_keywords_playlists_and_tracks`, `::test_suggest_endpoint_headers` (Server-Timing header); bench `apps/catalog/tests/test_bench.py` (5 000 tracks, < 20 ms) |
| "Smooth Like Butter" → exact match first | ✅ | `apps/catalog/tests/test_pipeline.py::test_exact_title_comes_first` |
| "Malayalam 2026 romantic Tovino song list" → ENTITY playlist | ✅ | `test_pipeline.py::test_entity_title_mentions_language`, `apps/catalog/tests/test_intent.py` |
| "late night coding vibe 50 songs" → 50 (or best available) | ✅ | `test_pipeline.py::test_requested_limit_is_respected` |
| "songs for a 3:00 a.m. driving" → titled scene playlist, also with LLM off | ✅ | `test_pipeline.py::test_scene_with_llm_uses_l3`, `::test_scene_without_llm_uses_l2_expansion`; live: 4.6 s cold against Audius (docs/perf.md) |
| Repeat query → `cached: true`, < 10 ms | ✅ | `test_pipeline.py::test_repeat_search_is_cached_with_zero_http`; bench (cache hit < 10 ms); live warm 5–7 ms |

## F2 — Preview, Queue All, crates

| Criterion | Status | Evidence |
|---|---|---|
| Preview plays locally, room ducks to 15 % and restores | ✅ | Phase 8 two-user browser run (preview gain and room duck checked through the debug overlay) |
| Queue All atomic, reports cap rejections | ✅ | `apps/queue_eng/tests/test_enqueue.py::test_listener_bulk_is_capped_with_reasons`, `::test_crate_source_and_subset`; `test_concurrency.py::test_two_enqueues_at_cap_minus_one` |
| Another member sees the crate within one poll | ✅ | `test_pipeline.py::test_search_api_publishes_crate_for_members`; Phase 8 browser run |

## F3 — Synchronized playback

| Criterion | Status | Evidence |
|---|---|---|
| Late joiner starts at the correct position | ✅ | `tests_js/sync.test.mjs`, `tests_js/clock.test.mjs`; Phase 7 browser run |
| Steady-state drift ≤ 400 ms between two clients | ✅ local / ⏳ devices | `tests_e2e/test_two_listeners.py` through nginx: worst \|driftA − driftB\| = **0.040 s**; Phase 7: +0.198 s / +0.001 s. Real phones still need checking in Step 10.7. |
| Pause / resume / seek propagate | ✅ | `apps/rooms/tests/test_playback.py` (5 tests) |
| Track end advances without client action | ✅ | `apps/queue_eng/tests/test_advance.py::test_lazy_advance_after_end_plus_grace`; `test_concurrency.py::test_five_lazy_advances_at_track_end_happen_once` |

## F4 — Democratic queue

| Criterion | Status | Evidence |
|---|---|---|
| Votes re-rank instantly and consistently | ✅ | E2E rank-change assertion; `tests/test_ranking_parity.py` + `tests_js/ranking.test.mjs` (identical server/client order) |
| Ties FIFO | ✅ | `test_advance.py::test_rank_order_pinned_user_ai_votes_fifo` |
| Listener cap enforced | ✅ | `test_enqueue.py::test_single_add_over_cap_is_422`, `::test_playing_item_does_not_count_toward_cap` |
| Skip bar `votes / needed • pct` | ✅ | E2E assertion "Skip votes: 1 / 2 needed"; `apps/rooms/tests/test_skip.py::test_quorum_math` |
| Simultaneous skip votes → exactly one transition | ✅ | `test_skip.py::test_six_simultaneous_votes_transition_exactly_once`; `test_concurrency.py` (5 storm tests, 10/10 repeated runs green) |

## F5 — Auto-DJ

| Criterion | Status | Evidence |
|---|---|---|
| Emptying the queue while playing never produces silence | ✅ | `apps/ai_dj/tests/test_lookahead.py::test_queue_draining_while_playing_gets_exactly_one_ai_pick`, `::test_concurrent_hooks_insert_one_pick` |
| Badged *AI Auto-DJ Pick* | ✅ | Phase 8 browser run (queue chip) |
| User track ranks above the AI pick | ✅ | `test_enqueue.py::test_ai_pick_stays_below_new_user_tracks` |
| Pick computed < 15 ms | ✅ | `apps/ai_dj/tests/test_bench.py`: 7–11 ms CPU for 2 000 candidates |

## F6 — Recap

| Criterion | Status | Evidence |
|---|---|---|
| Live and final recap; energy arc, tracks, skip survival, per-user efficiency | ✅ | `apps/ai_dj/tests/test_recap.py`, `test_recap_api.py`; Phase 8 recap page in the browser |
| Four primary badges with documented criteria; everyone badged | ✅ | `test_recap.py::test_badges_one_per_user_everyone_covered_and_ties_by_join_time`; criteria in IMPLEMENTATION_PLAN §7.10 |
| Generation < 50 ms | ✅ | `tests/test_benchmarks.py`: 13 ms CPU for 120 items and 15 users |

## F7 — RBAC

| Criterion | Status | Evidence |
|---|---|---|
| Every matrix cell enforced server-side | ✅ | `tests/test_rbac_matrix.py::test_rbac_matrix` (77 cases), `apps/rooms/tests/test_rbac_rooms.py` |
| UI hides disallowed controls | ✅ | Phase 8 browser run as listener / Co-DJ / host (`me.can` drives visibility) |

## Platform

| Criterion | Status | Evidence |
|---|---|---|
| Security headers and CSP active | ✅ | `tests/test_security.py` (headers, exact provider hosts, Swagger-only relaxation); through nginx: CSP, nosniff, and Referrer-Policy present; zero CSP violations in the browser (Phase 9) |
| CSRF on all mutations | ✅ | `apps/accounts/tests/test_auth_api.py::test_authenticated_post_without_csrf_token_is_rejected`, `::test_register_requires_csrf_token`; the stack rejected a cross-origin register until the origin was trusted |
| Throttles active | ✅ | `test_security.py::test_throttle_scopes_return_429_envelope`, `::test_every_throttle_scope_is_attached` |
| Swagger complete with examples | ✅ | `apps/core/tests/test_api_contract.py::test_every_contract_endpoint_is_in_the_schema`; CI `manage.py spectacular --validate --fail-on-warn` |
| CI green | ✅ | GitHub Actions on every phase branch (ruff, pytest with an 85 % core coverage gate measured at 96 %, Node tests, schema) |
| Production stack | ✅ | Image is non-root with a healthcheck; nginx serves hashed static files with `Cache-Control: public, max-age=31536000, immutable` and gzip; migrations run before the scheduler starts; E2E passes through nginx |
| Deployed over HTTPS | ⏳ | Needs a VM, DNS, and TLS (Step 10.6), then `deploy.yml` |
| `seed_catalog` run | ✅ local / ⏳ prod | Phase 4 live seed against Audius; `apps/catalog/tests/test_commands.py`. Run again on production after deploy. |

## Release gate (owner actions)

- ⏳ Review the Audius API terms (https://audius.co/legal/api-terms) and record them in `docs/spikes.md`
  (Cloudflare blocked it from the corporate network).
- ⏳ Home-network re-checks from Phase 1 (iTunes probe, Audius redirect chain).
- ⏳ Real-device smoke test on 3+ devices (laptop Chrome, Android Chrome, iPhone Safari).
- ⏳ Test a backup restore once; set up an uptime monitor on `/healthz/`.
- ⏳ Merge the phase branches into `main`, then tag `v1.0.0`.
