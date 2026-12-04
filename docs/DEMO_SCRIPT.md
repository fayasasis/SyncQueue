# SyncQueue — 7-minute demo script

**Cast:** A (host, laptop), B and C (guests, phones). Use one browser profile per person.
**Before the demo:** the catalog is seeded (`python manage.py seed_catalog`), all three accounts
exist, and every device has its volume up. Add `?debug=1` to a room URL to show the drift overlay.

| Time | Who | Action | What the audience should notice |
|---|---|---|---|
| 0:00 | A | Lobby → **Create room** "Hostel 4B" (public, Auto-DJ on). | A short code such as `NWC-842` and a share link appear immediately. |
| 0:45 | B, C | Lobby → **Join by code** → type `nwc842` (case and hyphen don't matter). | Both members pop into the member list with presence dots. |
| 1:15 | A | Search **songs for a 3:00 a.m. driving** → press Enter. | The drawer opens with a titled scene playlist ("3 A.M. Drive"-style) and a "Smart" badge. |
| 1:45 | B | Open the **Crates** tab. | A's crate appeared for B within one poll; nothing was sent manually. |
| 2:15 | B | Press **Preview** on a crate track (headphones are a nice touch). | The preview plays only on B's device and the room audio ducks to 15 %, then restores. |
| 2:45 | B | Press **Queue All**. | The toast reads "Added N of M — …" with the cap reasons: listener caps are enforced atomically. |
| 3:15 | All | B and C upvote one track low in the queue. | The row jumps up instantly (optimistic) and lands in the same place on every screen. |
| 4:00 | B, C | Press **Skip**. | The bar reads `1 / 2 needed • 50%` and then advances exactly once when quorum is reached. |
| 4:45 | A | Remove the remaining queued tracks (✕ on each queue row). | When the queue drains, an **AI Auto-DJ Pick** is already queued, so there's no silence. |
| 5:30 | C | Search **Smooth Like Butter** → add the first result. | The exact match is first, and C's track lands **above** the AI pick. |
| 6:00 | A | Settings → **End room** → confirm. | Everyone lands on the recap: energy arc, tracks played, skip survival, and a badge for every participant. |
| 6:45 | A | Open **History**. | The ended room and its frozen recap are listed for later. |

**Talking points**
- No accounts with any streaming service: full tracks come from Audius, with an optional YouTube
  fallback. SyncQueue never re-hosts audio.
- Every client follows one server clock anchor, so late joiners start at the right position and
  steady-state drift stays under 400 ms (the debug overlay shows `drift_s`).
- Search works without an LLM: Layer 2 scene expansion and the spell-fixer handle the 3 A.M.
  query, and any repeated query is served from cache in under 10 ms.

**Fallbacks if something misbehaves on stage**
- No audio on a phone: tap the "Tap to join audio" overlay (browsers need a gesture).
- Network hiccup: the room resyncs automatically when the tab regains focus.
- Search provider slow: use a query that has already been searched; it is cached.
