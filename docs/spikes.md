# Phase 1 Provider Spikes

Probes run on 2026-11-23 from the development workstation. The bounded probe can be re-run with:

```powershell
python scripts\spike_providers.py
```

It makes one iTunes search request and one Audius discovery/search request. If a track is
returned, it makes one HEAD request for iTunes or one range-limited GET for the Audius stream
redirect and CORS headers. It prints response fields and hostnames, not full provider payloads
or API keys.

## Decision summary (Phase 1 gate)

| Source | Status for V1 | Flag | Reason |
|---|---|---|---|
| Audius search + full streams | **Enabled** | — | Stream chain, media type, and CORS verified live (below). Formal API-terms review is a release gate (Step 10). |
| Audius / provider artwork | **Disabled** — local placeholder | `PROVIDER_ARTWORK_ENABLED=0` | Artwork is served from arbitrary, changing validator hosts; no safe static allow-list exists. |
| iTunes search, previews, artwork | **Disabled** | `ITUNES_ENABLED=0` | Apple's terms restrict previews to promoting store content; use not cleared. Live API also unreachable from this network. |
| YouTube embeds | **Deferred** | `YOUTUBE_ENABLED=0` | No API key; no live search/embed test performed. Validate in Step 6.x before enabling. |

Disabled means: adapter code may exist and be unit-tested with mocked fixtures, but the
hydrator never calls it, no rows from that source are created, and no host from that source is
added to CSP. The `ITUNES` / `ITUNES_PREVIEW` enum values remain in the schema for forward
compatibility only.

## Audius — verified, enabled

**Discovery and search**

- `GET https://api.audius.co` returned HTTP 200 with host list `["https://api.audius.co"]`.
- `GET /v1/tracks/search?query=…&app_name=SyncQueue` returned HTTP 200 without an API key.
  A search without `app_name` also succeeded, but Audius docs say to send `app_name` when no
  API key is used for read scope, so keep sending it.

**Field mapping (used in Step 4.3)**

| `TrackDTO` field | Audius field | Notes |
|---|---|---|
| `external_id` | `id` | short hash id, e.g. `YmJWK` |
| `title` | `title` | |
| `artist` | `user.name` | present in all samples |
| `genre` | `genre` | provider genre → `feature_source=PROVIDER` |
| `provider_moods` | `mood` | may be null |
| `provider_bpm` | `bpm` | may be null |
| `duration_ms` | `duration * 1000` | `duration` is seconds |
| `popularity` | `play_count` | |
| `release_year` | `release_date[:4]` | may be null |
| `artwork_url` | *(not stored while `PROVIDER_ARTWORK_ENABLED=0`)* | see artwork section |
| `stream_url` / `preview_url` | `{api}/v1/tracks/{id}/stream?app_name=SyncQueue` | |
| skip rule | `is_streamable is False` **or** `is_stream_gated is True` | gated tracks are not playable without access |

Additional fields observed and worth keeping in mind: `license` (mostly `All rights reserved`,
some `Attribution CC BY`), `permalink`, `is_available`, `is_delete`, `is_unlisted`, `preview`.
Skip tracks where `is_available is False`, `is_delete is True`, or `is_unlisted is True`.

**Stream redirect chain (12 sampled tracks, `Range: bytes=0-0`, never downloaded in full)**

| Hop | Host | Status | Notes |
|---|---|---|---|
| 1 | `api.audius.co` | 302 | `Access-Control-Allow-Origin: *` |
| 2 | `creatornode.audius.co` | 307 (11 of 12) / 200 `application/octet-stream` (1 of 12) | ACAO `*` |
| 3 | `validator.eeba4a6ca56a0d87af802270217c2a51.r2.cloudflarestorage.com` | 206 `audio/mpeg`, `Content-Range: bytes 0-0/<size>` | ACAO `*` when `Origin` sent |

- **CORS verdict (R1, Step 7.6):** every hop returns `Access-Control-Allow-Origin: *` for a
  request with `Origin`, so `<audio crossorigin="anonymous">` + Web Audio analyser should work.
  Keep the R1 fallback (rebuild without `crossorigin`, synthetic visualizer) because the storage
  operator can change.
- **Range support:** confirmed (`206` with `Content-Range`), so seeking works.
- **Media host allow-list (Step 4.3 URL validation, Step 9.2 CSP `media-src`):**
  `https://api.audius.co`, `https://creatornode.audius.co`,
  `https://validator.eeba4a6ca56a0d87af802270217c2a51.r2.cloudflarestorage.com`.
  Adapters only store `api.audius.co` URLs; the later hosts appear via redirects, which CSP
  checks per hop. Re-run this probe in Step 9.2 before finalizing CSP, because the redirect
  target is operator-controlled. Do **not** widen to `*.r2.cloudflarestorage.com` (any R2 bucket).

**Artwork — disabled**

- Artwork for 12 sampled tracks came from at least 10 independent operator hosts
  (`*.theblueprint.xyz`, `*.figment.io`, `*.staked.cloud`, `val0NN.open-audio-validator.com`,
  `v.monophonic.digital`, `cn0/cn1.mainnet.audiusindex.org`, `audius-nodes.com`,
  `audius.zeogrid.com`, …), and responses include a `mirrors` array of further hosts.
- Audius' own "Image Loading & Mirrors" guide confirms artwork hosts are arbitrary validator
  nodes and clients must retry across mirrors.
- **Decision:** a static CSP allow-list is not feasible and allowing arbitrary hosts is unsafe.
  V1 renders a local placeholder/generated cover (`img-src 'self' data:`). A future controlled
  image proxy may enable artwork only if it validates the source host against the API-returned
  mirror list, re-validates every redirect, blocks private/link-local addresses, caps size/time,
  and accepts only `image/*` content.

**Terms — release gate**

- Audius developer docs position the API for third-party apps that "stream music from the
  catalog" and require `app_name` or an API key.
- The formal API terms page (`https://audius.co/legal/api-terms`) returned a Cloudflare block
  (HTTP 403) from this network for both scripted and browser access, so it has **not** been
  reviewed. This must be read and recorded before any public deployment (Step 10 release gate).
  Until then, SyncQueue runs only in development. UI must credit the artist and link to the
  Audius `permalink`; streams are never downloaded, cached, or re-hosted.

## iTunes Search API — disabled for V1

- **Live probe:** TCP/TLS connects in ~0.2 s, but no HTTP response within 5 s (script) or 19 s
  (`curl`); `https://www.apple.com/` returns 200 from the same network. The API is unreachable
  from this network, so response shape, hosts, and preview CORS were not live-verified.
- **Documented mapping (for future use only):** `trackId`, `trackName`, `artistName`,
  `collectionName`, `previewUrl`, `artworkUrl100`, `trackTimeMillis`, `primaryGenreName`,
  `releaseDate`, `trackExplicitness`. `previewUrl` is a 30-second sample.
- **Rate guidance:** Apple documents ~20 calls/minute, subject to change. `ITUNES_RPM=18` is a
  conservative design value, not a measured limit.
- **Usage restriction:** Apple's Search API terms restrict promotional audio/artwork to
  promoting the related store content, require an adjacent store badge, and require previews to
  be streamed rather than saved, cached, or synchronized. SyncQueue's room-queue use is not a
  store-promotion use, so the source is not cleared.
- **Decision:** `ITUNES_ENABLED=0`. Re-enable only with written clearance plus a successful
  live probe recording exact hosts and CORS.

## YouTube Data API — deferred

- No API key is configured; no live search or embed test was performed.
- Current official quota documentation states `search.list` costs 1 unit per call and has a
  separate default limit of 100 calls/day; other operations share the default 10,000-unit daily
  quota. Revisit `YOUTUBE_DAILY_UNITS` and the cost constant when the feature is built.
- **Decision:** `YOUTUBE_ENABLED=0`. Before enabling: restricted key in env/secret store, one
  `search.list` test, verify the chosen video is embeddable, and enforce the quota guard.

## Rate-limit burst — intentionally not run

The planned "25 quick calls until the first 403/429" burst was **waived**: deliberately
triggering a public provider's abuse controls is not acceptable, and iTunes is disabled anyway.
SyncQueue's own limiter (Step 4.1 `api_rate_buckets`) is verified locally with a frozen clock and
concurrency tests instead. Any future live limit test needs provider permission, a slow controlled
rate, and must stop at the first 429 with no retries.

## Pending re-checks from an unrestricted (home) network

The 2026-11-23 probes ran on a corporate laptop/network that blocks or stalls some providers.
Repeat these from an unrestricted network and update this file:

1. `python scripts\spike_providers.py` — confirm iTunes now responds; record real `previewUrl` /
   artwork hosts and the preview `Access-Control-Allow-Origin` header. (iTunes stays disabled
   regardless until Apple terms are cleared; this only replaces documented values with observed ones.)
2. Open `https://audius.co/legal/api-terms` in a browser; record the review date, attribution
   requirements, and any restrictions relevant to group listening rooms. If the terms forbid this
   use, set Audius playback as blocked here and in `IMPLEMENTATION_PLAN.md`.
3. Re-run the Audius redirect-chain probe (1-byte `Range` request with an `Origin` header) and
   confirm the final media hosts still match the allow-list above.

## References

- Apple Search API: <https://performance-partners.apple.com/search-api>
- Audius API reference: <https://docs.audius.co/api>
- Audius image mirrors guide: <https://docs.audius.co/developers/guides/image-mirrors>
- Audius API terms (not reachable from this network): <https://audius.co/legal/api-terms>
- YouTube quota costs: <https://developers.google.com/youtube/v3/determine_quota_cost>
