# SyncQueue v1.1: remaining implementation plan

This plan picks up where the automated work stopped. It follows the same rules as
[BUILD_PLAN.md](BUILD_PLAN.md): one branch per feature stacked on the previous one, a
verification step before every commit, no Co-authored-by trailers, and push after each feature.

## 0. Where things stand

| Branch | Status | Contents |
|---|---|---|
| `phase-01-foundation` … `phase-10-release` | ✅ pushed, CI green | v1.0 (see [ACCEPTANCE.md](ACCEPTANCE.md)) |
| `feature-01-live-reactions` | ✅ pushed | X1: reactions API, bursts, Auto-DJ weight, recap *Crowd favourite*, *The Spark* badge |
| `feature-02-room-chat` | ✅ pushed | X2: chat, `@dj` vibe requests, background refill and re-pick, *DJ Whisperer* / *Voice* badges |
| `feature-03-moderation` | ⏳ to do | X3: kick, ban, unban, explicit-content filter |
| `feature-04-take-it-home` | ⏳ to do | X4: open in Spotify/Apple/YouTube Music; setlist export |
| `feature-05-party-mode` | ⏳ to do | X5: invite QR, party screen (TV mode), installable PWA |

Branch layout: `main ← phase-01 ← … ← phase-10 ← feature-01 ← feature-02 ← (feature-03 …)`.

### Daily loop (same as phases 1–10)

```powershell
cd C:\SyncQueue
docker compose -f docker-compose.dev.yml up -d db
git switch feature-02-room-chat; git pull
git switch -c feature-03-moderation
.\.venv\Scripts\python.exe manage.py migrate
# … build …
.\.venv\Scripts\ruff.exe check . ; .\.venv\Scripts\ruff.exe format .
.\.venv\Scripts\python.exe -m pytest -m "not bench" -q
node --test tests_js/
.\.venv\Scripts\python.exe manage.py makemigrations --check --dry-run
.\.venv\Scripts\python.exe manage.py spectacular --validate --fail-on-warn --file schema.yml
git commit -m "feat: …"      # never add a Co-authored-by trailer
git push -u origin feature-03-moderation
```

### Conventions that new code must keep

- **Mutations**: `@retry_on_deadlock` → `transaction.atomic()` → `lock_room()` first → change →
  `emit()` **and** `bump()` in the same transaction (`apps/rooms/services/locking.py`). The state
  endpoint relies on "no bump ⇒ no new events".
- **Lock order**: Room → QueueItem → votes/reactions.
- **Errors**: raise `DomainError` subclasses (`apps/core/exceptions.py`); add human copy to
  `static/js/core/errors.js`.
- **Every new endpoint** gets: a row in `tests/test_rbac_matrix.py`, an entry in
  `apps/core/tests/test_api_contract.py`, a throttle scope in both `settings/base.py` and
  `settings/test.py` if it writes, and `@extend_schema` so the schema validates with
  `--fail-on-warn`.
- **Frontend**: server text only via `textContent`/`h()` (never `innerHTML`); no inline
  `style=""` (CSP), so set CSS variables from JS (`el.style.setProperty`); pure helpers are
  exported and unit-tested in `tests_js/*.test.mjs`.
- **Windows**: edit files with UTF-8 tools. PowerShell 5 `Set-Content`/`Out-File` add a BOM and
  pipes mangle emoji.
- **Benchmarks** (`pytest -m bench`) are CPU-time based and sensitive to machine load. On
  4 Dec 2026 the *unchanged* `phase-10-release` code measured state-changed 14.4–15.2 ms and
  Auto-DJ 14.8–16.8 ms. That is the machine, not the new features: round-trips stayed at 2/8.
  Re-run benches on an idle machine before release and refresh `docs/perf.md`.

---

## Step 1: Follow-up on X2, language tagging for request refills (≈30 min)

**Problem found in the live check:** `@dj more punjabi party` refilled 53 *party* tracks from
Audius, but all with `language=None`. `hydrate()` is called without a parsed query, so
`features.estimate()` can't infer the language, and the `+0.30` language boost never fires.

**Change** (`apps/ai_dj/lookahead.py`):
```python
def _refill(room_id: int, queries: list[str]) -> None:
    from apps.catalog.hydrator import hydrate
    from apps.catalog.search.parser import parse
    try:
        for q in queries:                       # one parsed query per call → language/mood tags
            hydrate([q], parse(q))
    ...
```
Check that `features.estimate(..., parsed)` assigns `parsed.languages[0]` when the provider has
no language (read `apps/catalog/features.py`). If it doesn't, add that fallback there, guarded so
it applies only when the query names exactly one language.

**Test** (`apps/ai_dj/tests/test_lookahead.py`): use `responses` to mock an Audius search for
"punjabi party", run `lookahead._refill(room.pk, ["punjabi party"])`, and assert the new tracks
have `language == "punjabi"`.

**Verify live:** run the `@dj more punjabi party` flow and confirm the waiting AI pick becomes
a punjabi track within ~10 s.

💾 `fix: tag request refills with the requested language` (on `feature-02-room-chat`, then push)

---

## Step 2: X3 Moderation (branch `feature-03-moderation`, ≈1 day)

### 2.1 Data model
`apps/rooms/models.py`:
```python
class RoomBan(models.Model):
    room = FK(Room, CASCADE, related_name="bans")
    user = FK(User, CASCADE, related_name="+")
    banned_by = FK(User, SET_NULL, null=True, related_name="+")
    reason = CharField(max_length=140, blank=True)
    created_at = DateTimeField(auto_now_add=True)
    class Meta: constraints = [UniqueConstraint(fields=["room", "user"], name="uq_room_ban")]
```
- `RoomEvent.Type`: add `KICKED`, `UNBANNED`. `max_length=16` is enough.
- `Room.explicit_filter = BooleanField(default=False)`, added to
  `lifecycle.SETTINGS_FIELDS`, `RoomSettingsSerializer` and `room_settings()`.
  `Track.explicit` already exists and is filled by the providers.
- `python manage.py makemigrations rooms`

### 2.2 Rules (put this table in the docstring of `apps/rooms/services/moderation.py`)

| Actor ↓ / target → | Listener | Co-DJ | Host | Self |
|---|---|---|---|---|
| Host | kick / ban | kick / ban | — | — |
| Co-DJ | kick | ✗ | ✗ | — |
| Listener | ✗ | ✗ | ✗ | — |

Only the Host can ban and unban.

### 2.3 Services (`apps/rooms/services/moderation.py`)
- `kick(room, actor, target_user_id, *, ban=False, reason="")`: lock room → load both
  memberships → enforce the table (raise `ForbiddenRole`) → set the target's `left_at=now`,
  `role=LISTENER` and add presence time (reuse the `leave()` logic) → if `ban`, create the
  `RoomBan` and set the target's QUEUED items to `REMOVED` → delete the target's pending
  `SkipVote` on the current item → `emit(KICKED, user_id, display_name, banned)` → `bump()` →
  after the transaction, `after_change(room.pk)` (the queue may have changed).
- `unban(room, actor, user_id)`: Host only, delete the ban, `emit(UNBANNED)`, `bump()`.
- `apps/rooms/services/membership.join()`: if a `RoomBan` exists, raise a new
  `Banned(DomainError)` with `code="BANNED"`, status 403 and message "You can't rejoin this
  room."
- Explicit filter: in `apps/queue_eng/services/enqueue.py`, reject `track.explicit` with
  reason `EXPLICIT` (bulk) or `DomainError("EXPLICIT_BLOCKED", …, 422)` (single). In
  `apps/ai_dj/recommender.py`, add `.exclude(explicit=True)` to `base` when the room filter is on.

### 2.4 API
| Method | Path | Permission | Throttle |
|---|---|---|---|
| POST | `/api/rooms/{code}/members/{user_id}/kick/` body `{ban: bool, reason?: str}` | Host or Co-DJ (service enforces the table) | `moderate` 30/min |
| GET | `/api/rooms/{code}/bans/` | Host | — |
| DELETE | `/api/rooms/{code}/bans/{user_id}/` | Host | — |

Add the views to `apps/rooms/views.py` and the URLs to `apps/rooms/urls.py`, following the
`MemberRoleView` pattern.

### 2.5 Frontend
- `static/js/room/membersView.js`: extend `menu()` with "Remove from room" (Host, and Co-DJ
  on listeners) and "Ban" (Host). Confirm with `ctx.confirm()`, then call `api.post(.../kick/)`.
  Show the menu button to Co-DJs too (`me.can.moderate`), with only the allowed actions.
- `static/js/pages/room.js` `onFatal`: on `NOT_A_MEMBER` after the studio was open, show the
  toast "You were removed from this room" before `showJoinCard()`. On join, `BANNED` shows its
  copy and hides the join button.
- `static/js/core/errors.js`: copy for `BANNED`, `EXPLICIT_BLOCKED`.
- Settings dialog (`templates/room.html` + `settingsDialog.js`): an "Explicit filter" switch,
  and a "Banned listeners" list with Unban buttons (fetched from `GET /bans/` when the dialog
  opens).
- `activityView.js`: `KICKED` → "👢 X was removed" / "⛔ X was banned"; `UNBANNED` → "X can
  rejoin".

### 2.6 Tests
- `apps/rooms/tests/test_moderation_members.py`: the permission table (parametrized), ban
  blocks rejoin (403 `BANNED`), unban allows rejoin, a banned user's queued items are removed,
  a kicked Co-DJ returns as a listener, the kicked user's next `/state/` is 403 `NOT_A_MEMBER`.
- Explicit filter: single add → 422; bulk → rejected with reason `EXPLICIT`; Auto-DJ never
  picks explicit tracks.
- RBAC matrix rows for kick (`(403, 403, 200, 200)` against a listener target), bans GET/DELETE
  (`(403, 403, 403, 200)`); API contract entries.
- Browser: the host bans the guest → the guest sees the toast and the join card, and the join
  button is refused.

💾 `feat: kick, ban and explicit filter for rooms` · `feat: moderation menu and banned list` ·
`docs: changelog for moderation`

---

## Step 3: X4 Take it home (branch `feature-04-take-it-home`, ≈½ day)

### 3.1 Deep links (frontend only)
- New `static/js/core/deepLinks.js`:
  ```js
  export function deepLinks(track) {
    const q = encodeURIComponent(`${track.title} ${track.artist}`.trim());
    return [
      ["Spotify", `https://open.spotify.com/search/${q}`],
      ["Apple Music", `https://music.apple.com/search?term=${q}`],
      ["YouTube Music", `https://music.youtube.com/search?q=${q}`],
    ];
  }
  ```
  Unit test the encoding (Malayalam/Tamil titles, `&`, `#`).
- Now Playing: a "↗ Open in…" button opening a small menu of `<a target="_blank"
  rel="noopener noreferrer">` links. Also add it to the track rows in the drawer and to the
  recap tracklist. These are plain links, so CSP is unaffected.

### 3.2 Setlist export
- `GET /api/rooms/{code}/setlist/?format=json|csv|txt`, with the same access rule as
  `RecapView` (current member, or past member once the room has ended). Factor that rule into a
  helper in `apps/ai_dj/views.py` and reuse it.
- Rows: PLAYED/SKIPPED items ordered by `started_at`, each with `offset` (mm:ss from the first
  start), title, artist, added_by (or "Auto-DJ"), votes, reactions total, end_reason,
  source, and the three deep links.
- `txt` = YouTube-chapter style `00:00 Title — Artist`, ready to paste in a description.
- `csv` via the `csv` module (quote everything; escape leading `=+-@` to prevent formula
  injection).
- `Content-Disposition: attachment; filename="syncqueue-{code}-setlist.{ext}"`; JSON stays
  inline.
- Recap page: "Download setlist" buttons (CSV / TXT) and "Copy tracklist" (clipboard of the
  TXT format).

### 3.3 Tests
- Ordering and offsets, AI rows labelled "Auto-DJ", REMOVED items excluded, CSV
  formula-escaping, access rule (non-member 403; past member allowed after end), API contract.

💾 `feat: setlist export and open-in links`

---

## Step 4: X5 Party mode (branch `feature-05-party-mode`, ≈1 day)

### 4.1 Invite QR
- Add `segno~=1.6` (pure Python, BSD) to `requirements/base.txt`; `pip install -r
  requirements/dev.txt`.
- Page route `r/<str:code>/qr.svg` in `apps/core/page_urls.py` → view returning
  `segno.make(f"{scheme}://{host}/r/{code}", error="m").svg_inline(scale=8, dark="#ecedee",
  light=None)` with `Content-Type: image/svg+xml` and `Cache-Control: public, max-age=86400`.
  Return 404 for unknown codes. It encodes only the public room URL, so no auth is needed.
- Invite button: open a `<dialog>` with the QR `<img src="/r/{code}/qr.svg">`, the big code,
  and Copy/Share buttons (keep the existing `navigator.share` path).

### 4.2 Party screen (TV mode)
- A "📺 Party screen" button toggles `document.body.classList.toggle("party-mode")` and requests
  fullscreen.
- `room.css` `.party-mode`: hide the side panels and controls; enlarge the Now Playing art to
  the viewport; overlay the title/artist in large type, the next 3 queue rows, live reaction
  bursts (already rendered in `#burst`), and the QR + code in a corner. Esc or the button exits.
- No new API: it reuses the store.

### 4.3 Installable PWA
- `static/manifest.webmanifest` (name, short_name "SyncQueue", `start_url: "/lobby"`,
  `display: "standalone"`, theme `#7c5cff`, background `#0e0f13`, icons 192/512 PNG + maskable).
  Generate the icons once with a small Pillow script (dev-only) and commit the PNGs under
  `static/icons/`.
- `templates/base.html`: `<link rel="manifest" href="{% static 'manifest.webmanifest' %}">`,
  `<meta name="theme-color" content="#7c5cff">`, `<link rel="apple-touch-icon" …>`.
- Service worker at the **root scope**: page route `sw.js` → view that renders
  `templates/sw.js` with `Content-Type: application/javascript`, `Cache-Control: no-cache`.
  Strategy:
  - `/static/` → cache-first (hashed filenames are immutable).
  - Navigations → network-first, falling back to a cached `/offline` page (new simple template).
  - `/api/` → **never cached** (live room state must not be stale).
- Register it in `static/js/core/shell.js` (`navigator.serviceWorker.register("/sw.js")`
  when supported).
- CSP: `default-src 'self'` already covers `worker-src` and `manifest-src`. Re-run
  `tests/test_security.py`.
- nginx: add `location = /sw.js { proxy_pass …; add_header Cache-Control "no-cache"; }` so it
  isn't cached as a static file.

### 4.4 Tests
- QR view: 200 SVG for a real room, 404 for an unknown one, and the URL encoded in the SVG
  matches.
- `sw.js` served with the right content type and no-cache; the manifest is reachable via
  `collectstatic` (ManifestStaticFilesStorage). The manifest must be referenced through `{%
  static %}`.
- Browser: Lighthouse "Installable" check in Chrome DevTools; the party screen at 1920×1080
  (computed styles, not just screenshots).

💾 `feat: invite qr and party screen` · `feat: installable pwa with offline shell` ·
`docs: changelog for party mode`

---

## Step 5: Wrap-up and v1.1 release

1. **Docs:** add a CHANGELOG section per feature (keep the format used for X1/X2), a README
   *v1.1 additions* row (X3–X5), and *v1.1 features* rows in `docs/ACCEPTANCE.md` with test
   names. Mark the delivered §17 backlog items in `docs/IMPLEMENTATION_PLAN.md` ("Delivered in
   v1.1: chat & reactions → Auto-DJ signals, deep links, kick/ban & explicit filter").
2. **Demo script:** add a 2-minute v1.1 encore to `docs/DEMO_SCRIPT.md`: reactions burst →
   `@dj more punjabi party` → the AI pick changes → party screen on the TV → scan the QR to join.
3. **Production stack check:**
   `docker compose -f docker-compose.yml -f docker-compose.local.yml up -d --build`, then run
   `tests_e2e/test_two_listeners.py` with `SYNCQ_E2E_URL=http://127.0.0.1:8080`. Extend it with
   one reaction and one chat message.
4. **Benchmarks** on an idle machine; update `docs/perf.md` (state changed path now also
   returns `playback.reactions` with no extra query; Auto-DJ facet columns are fetched only while
   an `@dj` request is active).
5. **Merge order** via pull requests on GitHub, each after CI is green:
   `phase-01` → `main`, then `phase-02` … `phase-10`, then `feature-01` … `feature-05`. Because
   the branches are stacked, each PR's diff is just that branch's work once the previous one is
   merged.
6. **Release:** `git switch main; git pull; git tag -a v1.1.0 -m "SyncQueue v1.1.0"; git push
   origin v1.1.0`. Write the GitHub release notes from CHANGELOG.md. The still-open v1.0 release
   gates (Audius terms review, HTTPS deployment, real-device test, backup restore) apply before
   a public deploy.

### Estimated effort
| Step | Effort |
|---|---|
| 1 Language-tag fix | 30 min |
| 2 Moderation | 1 day |
| 3 Take it home | ½ day |
| 4 Party mode | 1 day |
| 5 Wrap-up & release | ½ day |
