# Changelog

## [Unreleased] — v1.1

### Room chat and "@dj" vibe requests
- `GET/POST /api/rooms/{code}/chat/` (history of the latest 50 visible messages; send up to
  280 characters, throttle scope `chat` 20/min) and `DELETE /api/rooms/{code}/chat/{id}/`
  (author, Host or Co-DJ). New `ChatMessage` model; delivery via `CHAT` / `CHAT_HIDDEN` events.
- Messages addressed to the DJ (`@dj …` or `/dj …`) are parsed with the search lexicon into
  moods, genres, languages and an energy nudge (`apps/ai_dj/vibe.py`). The last 5 requests live
  on `Room.dj_requests` (no extra query per pick) and for 15 minutes they:
  - blend into the Auto-DJ target vector (weight 0.6) and nudge tempo/energy;
  - widen the candidate prefilter and boost matching languages (+0.30), genres (+0.15) and
    moods (+0.10 each, max 2);
  - replace the waiting, untouched AI pick immediately (`refresh_pending_pick`) and hydrate
    matching tracks in the background, then re-pick (`request_refill`).
  Hiding a request removes its influence.
- Recap: per-user `messages_sent` and `vibe_requests`; fallback badges *The DJ Whisperer* 🎛
  and *The Voice* 💬.
- Client: Chat tab (desktop and mobile), unread badge, "Auto-DJ noted: …" chips, delete on
  hover. Chat events travel as `bursts` and never enter the activity feed.

### Live reactions
- `POST /api/rooms/{code}/reactions/` (`FIRE`, `LOVE`, `DANCE`, `CHILL`, `WOW`) on the playing
  track. Every tap is broadcast as a `REACTION` event; each user's first tap per emoji counts.
  Throttle scope `react` (40/min).
- Counts are kept on `QueueItem.reaction_counts` under the item lock and returned as
  `playback.reactions` in the state snapshot (no extra query on the polling path).
- Auto-DJ: each counted reaction adds +0.4 (capped at +2.0) to a played track's taste weight; a
  vote-skip still counts as negative.
- Recap: `crowd_favourite`, `total_reactions`, per-arc-point `reactions`, per-user
  `reactions_sent`, a fallback badge *The Spark* ✨, and a narrative line for the favourite.
- Client: reaction bar and floating bursts (reduced-motion users get a pulse instead).
  Reaction events are delivered as `bursts` and kept out of the activity history.

### Fixes
- The "Queued …" toast in the room page showed `?` instead of curly quotes.

## [1.0.0]
- Initial release: smart search, previews and crates, synchronized playback, democratic queue,
  Auto-DJ, Session Vibe Recap, roles. See `docs/ACCEPTANCE.md`.
