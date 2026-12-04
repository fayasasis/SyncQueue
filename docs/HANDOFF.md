# Continuing SyncQueue on another machine

A self-contained guide for setting up a fresh computer (Windows, macOS or Linux), checking that
everything works, and finishing the project to a released v1.1. Read it from top to bottom the
first time. After that, the checklists at the end are enough.

Related documents: [V1_1_PLAN.md](V1_1_PLAN.md) (remaining feature work in detail) ·
[BUILD_PLAN.md](BUILD_PLAN.md) (how v1.0 was built) · [ACCEPTANCE.md](ACCEPTANCE.md) ·
[spikes.md](spikes.md) · [perf.md](perf.md).

---

## Part A: Prerequisites

| Tool | Version | Why | Check |
|---|---|---|---|
| Git | 2.40+ | source control | `git --version` |
| Python | **3.12** | Django app, tests | `python --version` (Windows: `py -3.12 --version`) |
| Docker Desktop / Docker Engine + compose plugin | 24+ | MySQL 8.0 for dev and tests; the production stack | `docker compose version` |
| Node.js | 20 LTS or newer | JavaScript unit tests only (`node --test`) | `node --version` |
| A browser | Chrome/Edge | manual checks; Playwright installs its own Chromium | — |
| (optional) GitHub CLI | latest | open PRs, watch CI from the terminal | `gh --version` |

OS notes:
- **Windows:** use PowerShell. Python packages live in `.\.venv\Scripts\`. Don't edit source
  files with PowerShell 5 `Set-Content`/`Out-File`, because they add a BOM and can mangle emoji.
  Use an editor or Python with UTF-8.
- **macOS / Linux:** replace `.\.venv\Scripts\python.exe` with `.venv/bin/python` and `\` with
  `/` in paths. `mysqlclient` needs build headers: macOS `brew install mysql-client pkg-config`
  (and export `PKG_CONFIG_PATH="$(brew --prefix mysql-client)/lib/pkgconfig"`); Debian/Ubuntu
  `sudo apt install build-essential pkg-config default-libmysqlclient-dev python3.12-dev`.
- **Windows mysqlclient:** a prebuilt wheel installs with pip on Python 3.12. If pip tries to
  compile, upgrade pip first.
- **Corporate networks** may block Audius, Docker Hub, PyPI or GitHub (this happened in Phase 1).
  Do the network-dependent steps (Part C3, the Part E1 re-checks, the live search checks) on a
  home or open network.

---

## Part B: Get the code and your identity right

```powershell
git clone https://github.com/fayasasis/SyncQueue.git
cd SyncQueue
git fetch --all
git branch -a                      # main, phase-01 … phase-10, feature-01, feature-02
git switch feature-02-room-chat    # newest branch, contains everything so far
```

Commit identity (keeps your email private and matches the history):
```powershell
git config user.name  "fayasasis"
git config user.email "fayasasis@users.noreply.github.com"
```

**Commit rules for this repository:**
- One branch per feature, stacked on the previous one (see [V1_1_PLAN.md](V1_1_PLAN.md) §0).
- Conventional messages: `feat: …`, `fix: …`, `docs: …`, `test: …`, `build: …`, `ci: …`.
- **Never add a `Co-authored-by:` trailer.** If an AI assistant or editor adds one, remove it
  before committing. Check with `git log -5 --format=%B`.
- Push after every feature: `git push -u origin <branch>`.

Branch map (each builds on the one before):
```
main ← phase-01-foundation ← phase-02-data-rooms ← … ← phase-10-release
     ← feature-01-live-reactions ← feature-02-room-chat ← (feature-03-moderation …)
```

---

## Part C: Set up the development environment

### C1. Environment file
```powershell
Copy-Item .env.example .env        # macOS/Linux: cp .env.example .env
```
Edit `.env`:
```dotenv
DJANGO_SECRET_KEY=<generate: python -c "import secrets; print(secrets.token_urlsafe(50))">
DJANGO_DEBUG=1
DJANGO_ALLOWED_HOSTS=localhost,127.0.0.1
DATABASE_URL=mysql://syncqueue:devpass@127.0.0.1:3306/syncqueue
MYSQL_ROOT_PASSWORD=rootpass
MYSQL_PASSWORD=devpass
LLM_ENABLED=0
ITUNES_ENABLED=0
PROVIDER_ARTWORK_ENABLED=0
YOUTUBE_ENABLED=0
AUDIUS_APP_NAME=SyncQueue
```
`.env` is git-ignored. Never commit it.

### C2. Python environment
```powershell
py -3.12 -m venv .venv                          # macOS/Linux: python3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install --upgrade pip
.\.venv\Scripts\python.exe -m pip install -r requirements\dev.txt
```

### C3. Database
```powershell
docker compose -f docker-compose.dev.yml up -d --build db
docker compose -f docker-compose.dev.yml ps      # wait for "healthy"
.\.venv\Scripts\python.exe manage.py migrate
.\.venv\Scripts\python.exe manage.py createcachetable
.\.venv\Scripts\python.exe manage.py createsuperuser          # optional, for /admin/
.\.venv\Scripts\python.exe manage.py seed_catalog --limit 10  # needs internet (Audius)
```
`deploy/mysql/init/01-grants.sql` lets the `syncqueue` user create the `test_*` databases that
pytest needs. If you ever change the passwords, recreate the volume:
`docker compose -f docker-compose.dev.yml down -v`.

### C4. Run it
```powershell
.\.venv\Scripts\python.exe manage.py runserver
```
Open <http://127.0.0.1:8000>, register two accounts (use a second browser profile or a private
window), create a room, join with the code, search "lofi chill", and queue tracks. Then try the
v1.1 features: tap a reaction, open **Chat**, and send `@dj more chill`. Swagger is at `/api/docs/`;
add `?debug=1` to a room URL to see drift readouts.

### C5. Verify the machine (must all pass before you change anything)
```powershell
.\.venv\Scripts\python.exe -m ruff check . ; .\.venv\Scripts\python.exe -m ruff format --check .
.\.venv\Scripts\python.exe manage.py makemigrations --check --dry-run
.\.venv\Scripts\python.exe manage.py spectacular --validate --fail-on-warn --file schema.yml
.\.venv\Scripts\python.exe -m pytest -m "not bench" -q       # ~450 tests, needs the db container
node --test tests_js/                                        # 17 tests
```
Optional:
```powershell
.\.venv\Scripts\python.exe -m pytest -m concurrency -q       # locking stress tests
.\.venv\Scripts\python.exe -m pytest -m bench -s             # CPU budgets; run on an idle machine
.\.venv\Scripts\python.exe -m pip install playwright ; .\.venv\Scripts\python.exe -m playwright install chromium
$env:SYNCQ_E2E_URL="http://127.0.0.1:8000"; .\.venv\Scripts\python.exe tests_e2e\test_two_listeners.py
```
Expected E2E output: `rank change ok, skip quorum ok, worst |driftA - driftB| = 0.0xx s`.

**Troubleshooting**

| Symptom | Fix |
|---|---|
| `mysqlclient` fails to build | install the OS headers in Part A, upgrade pip, retry |
| `Can't connect to MySQL server` | `docker compose -f docker-compose.dev.yml ps`; is port 3306 free? Is `DATABASE_URL` host `127.0.0.1`? |
| tests: `Access denied … test_syncqueue` | the init grants only run on a fresh volume, so run `down -v` then `up -d db` |
| 429 `THROTTLED` creating rooms while testing by hand | the dev limit is 5/hour; clear it: `python manage.py shell -c "from django.core.cache import cache; cache.clear()"` |
| browser shows old CSS/JS | hard refresh (Ctrl+Shift+R); `runserver` serves unhashed files in DEBUG |
| search returns nothing | network blocks Audius; try another network, or use seeded tracks |
| bench failures | CPU noise; re-run on an idle machine (see the V1_1_PLAN §0 note) |

---

## Part D: Finish the remaining features

Follow [V1_1_PLAN.md](V1_1_PLAN.md) step by step. Each step lists the files, code sketches,
rules, tests, verification and commit messages. The summary:

| # | Branch (create from the previous one) | Work | Effort |
|---|---|---|---|
| 1 | `feature-02-room-chat` (commit on it) | tag `@dj` refills with the requested language | 30 min |
| 2 | `feature-03-moderation` | kick / ban / unban, explicit-content filter | 1 day |
| 3 | `feature-04-take-it-home` | "Open in Spotify / Apple Music / YouTube Music", setlist CSV/TXT | ½ day |
| 4 | `feature-05-party-mode` | invite QR, party screen (TV), installable PWA | 1 day |
| 5 | — | docs, demo encore, stack check, benches, merges, `v1.1.0` tag | ½ day |

Loop for every step:
```powershell
git switch <previous-branch>; git pull
git switch -c <new-branch>
# build → ruff → pytest → node --test → makemigrations --check → spectacular --validate
# browser check with two accounts
git add … ; git commit -m "feat: …"      # no Co-authored-by
git push -u origin <new-branch>
# confirm CI is green on GitHub → Actions
```

---

## Part E: Make it production-ready

### E1. Release gates (owner actions; do these first)
1. **Phase 1 home-network re-checks** (they were blocked on the corporate network): the iTunes
   probe, the Audius redirect-chain re-probe, and confirming the exact media hosts in
   `CSP_MEDIA_HOSTS`. Record the results and the date in [spikes.md](spikes.md).
2. **Audius API terms:** read <https://audius.co/legal/api-terms>, record the review date and
   any attribution or usage conditions in `docs/spikes.md`, and implement any required
   attribution (e.g. "Streams from Audius" plus a track link in Now Playing). If the terms don't
   allow this use, **don't deploy publicly**.
3. Keep `ITUNES_ENABLED=0` and `PROVIDER_ARTWORK_ENABLED=0` unless you have written clearance.

### E2. Local production-stack rehearsal
```powershell
docker compose -f docker-compose.yml -f docker-compose.local.yml up -d --build
curl http://127.0.0.1:8080/healthz/                       # 200
$env:SYNCQ_E2E_URL="http://127.0.0.1:8080"; .\.venv\Scripts\python.exe tests_e2e\test_two_listeners.py
docker compose -f docker-compose.yml -f docker-compose.local.yml down -v
```
This runs the real image (gunicorn, nginx, scheduler) over HTTP on :8080 with insecure-cookie
overrides. It verified clean in Phase 10.

### E3. Merge everything into `main`
On GitHub, open PRs **in order**, wait for CI on each, and merge (use "Create a merge commit" to
keep the history that the stacked branches rely on):
```
phase-01-foundation → main
phase-02-data-rooms → main   (after phase-01 is merged its diff is only phase-02's work)
… phase-10-release → main
feature-01-live-reactions → main
… feature-05-party-mode → main
```
From the terminal, for each branch in order:
`gh pr create --base main --head <branch> --title "<branch>" --body "See CHANGELOG"`.
After `phase-10-release` is on `main`, CI's `image` job publishes
`ghcr.io/fayasasis/syncqueue:latest` and `:sha-<short>`.

### E4. Provision a server (Step 10.6 of BUILD_PLAN)
1. VM: Ubuntu 24.04, 2 vCPU / 4 GB. Firewall allows only 22/80/443. Create a non-root deploy
   user. Install Docker Engine and the compose plugin.
2. DNS: an `A` record for your domain pointing to the VM's IP.
3. On the VM, in `/opt/syncqueue/`: put `docker-compose.yml` and `deploy/` (copy from the repo),
   plus a production `.env`:
   ```dotenv
   DJANGO_SECRET_KEY=<new long random value>
   DJANGO_DEBUG=0
   DJANGO_ALLOWED_HOSTS=your.domain
   CSRF_TRUSTED_ORIGINS=https://your.domain
   DATABASE_URL=mysql://syncqueue:<strong>@db:3306/syncqueue
   MYSQL_ROOT_PASSWORD=<strong>
   MYSQL_PASSWORD=<strong>
   SERVER_NAME=your.domain
   AUDIUS_APP_NAME=SyncQueue
   ```
4. TLS: obtain certificates with certbot (webroot through the nginx ACME location), mount them
   into the certs volume, and add a renewal cron job:
   `certbot renew && docker compose exec nginx nginx -s reload`.
5. Backups: a nightly
   `docker compose exec -T db mysqldump --single-transaction syncqueue | gzip > backup-$(date +%F).sql.gz`
   copied off the server, with 7-day retention. **Test a restore once** into a scratch database.
6. Uptime monitor on `https://your.domain/healthz/`.
7. Alternative: Azure App Service for Containers with Azure Database for MySQL Flexible Server
   (same image; set `DATABASE_URL` and `MYSQL_SSL_CA`).

### E5. Deploy
1. GitHub → Settings → Secrets → Actions: `DEPLOY_HOST`, `DEPLOY_USER`, `DEPLOY_KEY` (a private
   SSH key whose public key is in the deploy user's `authorized_keys`).
2. GitHub → Actions → **deploy** → *Run workflow* with tag `latest` (or a `sha-…` tag).
3. On the server:
   `docker compose exec web python manage.py createsuperuser` and
   `docker compose exec web python manage.py seed_catalog` (it takes a while because of the
   rate limits).

### E6. Acceptance on production
- Smoke-test on **3+ real devices** (laptop Chrome, Android Chrome, iPhone Safari): create, join
  by code or QR, tap to join audio, add / vote / skip, preview ducking, react, chat with
  `@dj …`, let the queue drain (Auto-DJ), end the room, open the recap and export the setlist.
- Fill the remaining ⏳ rows in [ACCEPTANCE.md](ACCEPTANCE.md) with evidence: the HTTPS URL,
  the Server-Timing values, and screenshots.
- Re-run `pytest -m bench -s` on an idle machine and refresh [perf.md](perf.md).

### E7. Release
```powershell
git switch main; git pull
git tag -a v1.1.0 -m "SyncQueue v1.1.0"
git push origin v1.1.0
```
Create a GitHub Release from the tag. Paste the v1.1 section of `CHANGELOG.md` and list the known
limitations: iTunes off, placeholder covers, YouTube off by default, polling transport.

---

## Part F: Checklists

**New machine ready**
- [ ] Prerequisites installed (Part A)
- [ ] Repository cloned, `feature-02-room-chat` checked out, git identity set (Part B)
- [ ] `.env` created, venv installed, DB healthy, migrations and cache table done (C1–C3)
- [ ] App runs; two accounts can share a room (C4)
- [ ] Ruff, migrations check, schema, pytest and Node tests all green (C5)

**Features complete** (V1_1_PLAN)
- [ ] Step 1 language tagging · [ ] X3 moderation · [ ] X4 take it home · [ ] X5 party mode
- [ ] CHANGELOG, README, ACCEPTANCE and DEMO_SCRIPT updated · [ ] CI green on every branch

**Production ready**
- [ ] Home-network re-checks and Audius terms recorded (E1)
- [ ] Local stack rehearsal passes (E2)
- [ ] All branches merged into `main` in order; image published (E3)
- [ ] Server, DNS, TLS, backups (restore tested) and monitor in place (E4)
- [ ] Deployed and seeded (E5) · [ ] real-device test and ACCEPTANCE filled (E6)
- [ ] `v1.1.0` tagged and released (E7)
