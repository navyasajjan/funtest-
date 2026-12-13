# FunTest: AI Functional Testing Platform

Give it a website or an Android app. It explores, writes test cases, runs them, checks they really work and
reports PASS / FAIL / BLOCKED / INCONCLUSIVE with evidence. The full design and phases are in [PLAN.md](PLAN.md).

## Status

| Phase | What it does | State |
|---|---|---|
| 0 · Skeleton | Postgres, migrations, projects, run queue (workers, per-site lock, heartbeat), live WebSocket, dashboard | Done |
| 1 · Websites | Add a site, record permission, explore with Playwright, write tests, run them; PASS / FAIL / BLOCKED / INCONCLUSIVE with screenshots, video, trace, HTML report | Done · demo shop: all planted bugs found, no false failures |
| 2 · Tests follow the site | New / updated / retired after each exploration; flaky tests set aside; quick check and full suites; edit or write tests | Done |
| UI | Warm, minimal dashboard: Overview / Tests / History / Settings, plain words, light + dark | Done |
| 3 · Logins | Encrypted login per site; one-time code typed in the dashboard or made from an authenticator secret; saved encrypted session; re-login once when it expires; captcha stops | Done |
| 4 · Video playback | Start, black screen, frozen picture, buffering, sound, subtitles, pause, seek: measured, not guessed | Done · demo video site: 6 of 6 right |
| 5 · Android apps | APK upload (checked), install with adb, explore by tapping, crash / not-responding detection, tests per control | Built and tested on a scripted device; **not yet run on a real emulator or phone** (none on this PC) |
| 6 · AI help | Off by default; a Groq-hosted model suggests extra tests (each trial-run; made-up steps dropped) and doubts weak passes; never upgrades a result; budget per run | Built and tested with a fake client; **not yet called live** (needs GROQ_API_KEY) |
| 7 · Day-to-day | Re-test failures; new failure / fixed / still failing; download a test as a runnable pytest + Playwright file; old evidence cleaned up | Done |
| AI discovery ([AI_DISCOVERY_PLAN.md](AI_DISCOVERY_PLAN.md)) | Gets past pop-ups, language choosers, consent and login tabs on websites and Android: saved steps first, then rules, then AI (if on), then asks you once; Map tab with screens by feature and the links between them | Done |

Not built yet: email/SMS code providers, logins for the dashboard itself (it listens on 127.0.0.1 only), Smart TV.

## Run it (Windows, from the repo root)

```bash
docker compose up -d db                                   # Postgres on 127.0.0.1:5433

cd backend
py -3.15 -m venv .venv && .venv/Scripts/python -m pip install -r requirements.txt
cp .env.example .env                                  # then set SECRET_KEY (the command is in the file)
.venv/Scripts/python -m app.core.migrate up               # apply migrations (down = roll back the newest)
.venv/Scripts/python -m uvicorn app.main:app --host 127.0.0.1 --port 8000   # API
.venv/Scripts/python -m app.worker --name w1              # a worker; start more for parallel projects

.venv/Scripts/python demo_targets/site_shop/server.py 8765  # optional: the demo shop with planted bugs
.venv/Scripts/python demo_targets/site_login/server.py 8766 # optional: demo site with login + one-time code
.venv/Scripts/python demo_targets/site_ott/server.py 8767   # optional: demo video site (needs ffmpeg)

# Android: install Android platform-tools (adb) and start an emulator; the first online device is used
# AI (optional): set GROQ_API_KEY in backend/.env (GROQ_MODEL to change the model)

cd ../frontend
npm install
npm run dev                                               # http://localhost:5173
```

## Tests

```bash
cd backend && .venv/Scripts/python -m pytest              # needs the Postgres container; uses its own throw-away DB
cd frontend && npm test && npm run build                  # unit tests, then type-check + build
```

## Layout

```
backend/app/
  core/        config, db pool, migrations runner, security (write header, WebSocket origin)
  projects/    schemas · repo · router                  ← one folder per feature: schema, data access, HTTP
  runs/        schemas · repo · router · queue (claim, lock, heartbeat, reaper)
  events/      repo (store + NOTIFY) · hub (one LISTEN per process) · ws (the live socket)
  apps/        apps + environments (address rules, approval before any run)
  testcases/   app models (what Discover saw) + test cases (stable keys)
  results/     results, evidence (served only through its project), HTML report
  engine/      context · registry (run kind → handler) · generate (templates × elements → cases)
  engine/web/  urls (page templates) · facts.js (what a page holds) · crawl (Discover) · execute (one case,
               verdict + evidence) · handlers (discover / execute / full runs)
  worker.py    claims runs and runs their handler
backend/migrations/  NNN_name.sql + NNN_name.down.sql
backend/demo_targets/site_shop/  the test oracle: a shop with planted bugs (each bug and its expected result in server.py)
frontend/src/
  api/         typed client: http, types, one file per resource
  components/  ui/ (Button, Card, Field, StateViews) · layout/ (AppShell)
  features/    projects/ · apps/ · cases/ · results/ · runs/ (runStream = socket/reconnect/polling, tested without a browser)
  hooks/       useAsync, useTheme
```

## Machine notes

- This PC's Application Control policy blocks some native files: `psycopg-binary 3.3.10` (pinned to 3.3.9, which is
  allowed) and gstack's `browse.exe` (so browser screenshots can't be taken by the agent here).
- Vite's file watcher on this PC misses files replaced by rename: after a scripted file swap, `touch` the file.
- Writes to the API need the `X-FT-Client: 1` header (CSRF guard). The API listens on 127.0.0.1 only until real
  logins exist (PLAN §11 decision 5).
