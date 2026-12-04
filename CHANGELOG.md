# Changelog

## [Unreleased] — v1.1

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
