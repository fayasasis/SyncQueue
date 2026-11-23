# Phase 1 Provider Spikes

The bounded probe can be run with:

```powershell
python scripts\spike_providers.py
```

It makes one iTunes search request and one Audius discovery/search request. If a track is
returned, it makes one HEAD request for iTunes or one range-limited GET for the Audius stream
redirect and CORS headers. It prints response fields and hostnames, not full provider payloads
or API keys. The planned 25-call rate-limit burst was not run to avoid deliberately triggering
public-provider limits.

## iTunes Search API

- **Live probe:** the request timed out from this workstation; current result fields, hosts,
  and preview CORS are not live-verified here.
- **Documented mapping:** Apple documents song fields `trackName`, `artistName`,
  `collectionName`, `previewUrl`, `artworkUrl60`, `artworkUrl100`, `trackTimeMillis`, and
  `primaryGenreName`. `previewUrl` is a 30-second sample. Apple’s docs show example hosts
  `a1099.itunes.apple.com` (preview) and `a1.itunes.apple.com` (artwork); these examples are
  not a current allow-list. The requested `country=IN`, `entity=song`, and `limit=5` are valid
  Search API parameters.
- **Rate guidance:** Apple documents approximately 20 calls/minute, subject to change. Keep
  cache-first behavior and the configured shared rate guard.
- **Important usage restriction:** Apple’s published Search API terms restrict promotional
  audio/artwork to promoting the related store content, require an adjacent “Download on
  iTunes” badge for promotional use, and require previews to be streamed rather than saved,
  cached, or synchronized. The product’s preview/group-playback use must be reviewed and
  cleared before enabling this source; do not treat these URLs as general-purpose entertainment
  audio.
- **Status:** exact live hosts, CORS, current response shape, and permitted SyncQueue use remain
  unresolved.

## Audius

- Discovery returned HTTP 200 with `https://api.audius.co`.
- Track search returned HTTP 200 with five results without an API key when `app_name=SyncQueue`
  was supplied. A separate bounded search also returned HTTP 200 without either an API key or
  `app_name`; neither credential is required for the tested public search route.
- Returned fields include `id`, `title`, `user`, `duration`, `genre`, `mood`, `artwork`,
  `play_count`, `is_streamable`, and `is_stream_gated`. `user.name` was present in the sample.
- A range-limited GET for a result marked streamable and not gated returned HTTP 302 to
  `creatornode.audius.co` with `Access-Control-Allow-Origin: *`. The redirect target itself
  was not downloaded.
- Artwork URLs used changing external hosts across the samples (`v.monophonic.digital`,
  `audius-creator-5.theblueprint.xyz`). Do not assume artwork is confined to `*.audius.co` or
  broaden CSP to arbitrary hosts. The exact browser-safe allow-list or a controlled proxy
  remains a follow-up before rendering provider URLs.
- **Status:** public search and a stream redirect/CORS header were verified; redirect playback,
  licensing for each track, and a stable artwork allow-list were not.

## YouTube Data API

- No API key is configured; no live search or embed test was performed.
- Current official quota documentation states `search.list` costs 1 unit per call and has a
  separate default limit of 100 calls/day. Other API operations share the default 10,000-unit
  daily quota. Keep `YOUTUBE_ENABLED=0` until the embed and quota behavior are verified.

## References and follow-up

- Apple Search API: <https://performance-partners.apple.com/search-api>
- Audius API reference: <https://docs.audius.co/api>
- YouTube quota costs: <https://developers.google.com/youtube/v3/determine_quota_cost>
- Do not mark the provider spike checkpoint complete until the iTunes live probe and source-use
  decision, plus safe artwork host handling, are resolved.
