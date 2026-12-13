# AI Functional Testing Platform: build plan (v2, stress-tested)

Add any number of projects. Each project has its own apps (websites, Android APKs), environments, logins and test
cases. For each app, the engine explores, works out what kind of app it is, **generates its own test cases from
what it finds**, runs them, checks that features really work, and reports PASS / FAIL / BLOCKED / INCONCLUSIVE with
evidence. When the app changes, its test cases change with it.

Stack: **Python 3.12+ / FastAPI** · **React + Vite + TypeScript** · **Postgres** (data, job queue, events) ·
**WebSockets** (live runs, OTP entry) · Playwright · Appium 2 + adb · ffmpeg · Claude API (optional, per project).

Reference engine: `Desktop\FunctionalTesting` (same goals, working). We lift its proven logic module by module
instead of rewriting it. The GitHub research is in its `docs/research.md`. The original brief is in [overview.md](overview.md).

---

## 1. Concepts

```
Project (e.g. "YuppTV", "Shop demo")
 ├── Members, settings: AI mode, safety mode, budgets, never-click words, retention
 ├── App (web | android)            one project can hold several: web + android + admin site
 │    ├── Environment (staging | prod | …): base URL or APK build, mode (read-only | full)
 │    ├── Credential set(s): username/password + OTP method   (encrypted; never shown again)
 │    ├── App model: screens, elements, journeys, detected features   (versioned per Discover)
 │    └── Test cases: generated + AI + user-written, each with a lifecycle (§4)
 └── Runs: discover | generate | execute | full | login → results → evidence → report
```

| Input in the brief | Where it goes |
|---|---|
| Website URL | App (web) → Environment.base_url |
| Web application ID / application details | App.package_name (Android app already installed on a device) and App.description: free text ("OTT app, users log in, watch movies, change audio"), which feeds feature detection and AI planning |
| Username / password | Credential set (encrypted at rest) |
| OTP | Credential set's OTP method: `manual` (dashboard box) · `totp` (secret key, RFC 6238) · `email` (test IMAP inbox) · `sms` (test-number provider). Non-manual methods only after the project owner turns them on. |
| Android APK | Upload → Environment.apk_build (aapt reads package + launch activity) |

## 2. Architecture

```
 React UI ──REST──► FastAPI ◄── one LISTEN connection per API process ── Postgres ◄── NOTIFY ── Workers ×N
    ▲                 │  fan-out in memory                                     ▲                │
    └──WebSocket──────┘                                                        └── jobs table ──┘
```

| Part | Choice | Why |
|---|---|---|
| Workers | N processes (`WORKERS=2` default); each claims a job with `FOR UPDATE SKIP LOCKED` | Several projects at once without Celery or Redis |
| Locks | **One run per environment at a time**; a device is held by one run | Two runs on the same site or account would log each other out |
| Heartbeat | Worker updates `jobs.heartbeat_at` every 10 s; a job silent for over 2 min is marked `error` with the reason | A crashed worker never leaves a run stuck at "running" |
| Events | Worker NOTIFYs `{run_id, event_id}`; the API reads the row and fans it out to that run's sockets; log lines batched every 0.5 s | One database listener, not one per browser tab; NOTIFY stays under 8 KB |
| Evidence | `runs/<project_id>/<run_id>/…`, served only through an endpoint that checks the project | No cross-project leaks through guessed paths |
| Secrets | Encrypted with a key from `.env` (`cryptography`/Fernet: the one dependency added for security) | Passwords and OTP secrets never sit in plain text in the database |
| AI | Per project `ai_mode: off | text | screens`, a cost cap per run, secrets scrubbed | Off by default; fixed rules decide PASS or FAIL |

## 3. Data model (Postgres)

All tables after `projects` carry `project_id`; **every query filters on it** (tested, see T-ISO).

| Table | Key columns |
|---|---|
| `projects` | id, name, slug, settings jsonb (ai_mode, budgets, never_click[], retention_days, safety_mode) |
| `apps` | id, project_id, kind, name, description, package_name |
| `environments` | id, app_id, name, base_url / apk_build_id, mode (`read_only`/`full`), approved, approved_note |
| `credentials` | id, environment_id, label, username_enc, password_enc, otp_method, otp_config_enc |
| `devices` | id, serial, kind (emulator/real), state, held_by_run |
| `runs` | id, project_id, environment_id, kind, state (`queued`/`running`/`waiting_otp`/`done`/`aborted`/`error`), progress, model_version |
| `jobs` | id, run_id, worker, claimed_at, heartbeat_at |
| `app_models` | id, app_id, version, run_id, features jsonb (player, search, cart, login, forms, tabs …) |
| `screens` / `elements` | model_id, fingerprint, title, locators (ladder), kind |
| `test_cases` | id, app_id, **key** (stable), title, kind, template, steps jsonb, expected jsonb, source (`rule`/`template`/`ai`/`user`), status (`active`/`new`/`changed`/`obsolete`/`quarantined`/`disabled`), priority, suites[], first_model, last_model |
| `results` | id, run_id, test_case_id, status, severity, actual, reason, duration_ms |
| `evidence` | id, result_id, step_n, type (shot/video/trace/log/har/console/logcat), path |
| `events` | id, run_id, type, payload jsonb (WebSocket replay; trimmed after the run) |
| `audit` | who, project, what, when (approvals, credential changes, AI turned on) |

## 4. Dynamic test cases: how they are made and kept in step

1. **Discover** builds a new `app_model` version: screens grouped by fingerprint (template, not URL, so 5,000
   product pages count as one screen type with a few samples), elements with a locator ladder (test-id → role+name
   → text → css/xpath → resource-id), and **detected features**.
2. **Feature detection** picks test packs; one app can get several:

   | Detected feature | Test pack (templates) |
   |---|---|
   | any | navigation (every link/tab/menu opens what it should), back/forward, broken links, console errors, failed API calls, empty pages, responsive layout |
   | login form | login good / bad password / logout / session kept / protected page redirect |
   | search box | known item found, nothing found message, empty query |
   | forms | required fields, invalid input messages (**only in `full` mode**) |
   | video player | play, pause/resume, seek, black, freeze, buffering, sound, subtitles, audio language, next episode / channel switch |
   | list / catalogue | opens item details, pagination / infinite scroll loads more |
   | cart / checkout | add/remove item, totals (never pays: "pay/buy/place order" are never-click words by default) |
   | Android | launch, rotate, background/foreground, back-stack, crash/ANR, toasts |

3. **Generation** = templates × the elements found + journeys (paths through the app map) + optional AI cases +
   cases the user writes in the UI. Each case gets a **stable key** (app + screen type + element role/name +
   template), so history follows it across runs.
4. **Re-discover → diff** against the last model:
   - new screens/elements → new cases (`new`)
   - an element's locator or text changed → case `changed`, its steps re-resolved
   - gone for 2 Discovers in a row → `obsolete` (kept for history, not run, never deleted)
   - a pass/fail flip 3 times in 5 runs with no app change → `quarantined` (reported separately, not counted as FAIL)
5. **Suites** per app: `smoke` (top priority per feature), `regression` (all active), `media`, `custom`. Runs pick
   a suite.
6. The user can edit, disable or pin any case. Edited cases become `source=user` and are never overwritten by
   generation.

## 5. WebSocket contract

`/ws/runs/{run_id}?since=<event_id>` (plus `/ws/projects/{id}` for project-wide run states). The first message must
carry the session token, and `Origin` is checked.

Server → UI: `state`, `log` (batched), `screen`, `result`, `otp_required {credential_label, method}`, `live_frame`
(≤ 1/s), `done`.
UI → server: `otp {code}` (passed to the worker in memory: never written to a table, event, log or screenshot) and `abort`.
On disconnect, the UI reconnects with `since`. After 3 failures it polls `GET /runs/{id}/events?since=`.

## 6. Folder layout

```
testing/
  backend/
    app/main.py
    app/api/        projects, apps, environments, credentials, runs, cases, results, reports, ws
    app/core/       config, db, migrate, queue, locks, events, secrets, auth
    app/engine/
      intake.py     URL / APK / package + description → app + environment
      auth.py       login, OTP providers (manual, totp, email, sms), session save/reuse/expiry
      web/          crawl, fingerprint, locate, actions, runner
      android/      apk, device pool, crawl, runner, logcat
      model.py      app model + diff between versions
      features.py   feature detection → test packs
      generate.py   templates × elements + journeys → cases with stable keys
      ai.py         optional: plan, write cases, second look
      verify.py     navigation, DOM change, network, console, visual blank
      media.py      playback checks
      report.py     statuses, severity, HTML report
    worker.py
    migrations/
    tests/
    demo_targets/   site_ott/, site_shop/, demo.apk notes: planted-bug oracles
  frontend/src/pages/  Projects, Project, App, NewApp, Runs, RunLive, Cases, Results, Report
  docker-compose.yml   Postgres
```

## 7. Stress test of this plan: what breaks, and the fix

| # | Failure mode | What would happen | Fix built into the plan | Test |
|---|---|---|---|---|
| S1 | Crawl explodes (catalogues, calendars, infinite scroll) | Runs never end | Group screens by template; N samples per type; page, depth and time budgets per project | T-CRAWL-1 |
| S2 | Crawl presses logout / delete / buy | Session lost, data destroyed, money spent | Never-click words (default list + per project); `read_only` mode by default; detect logout → re-login once | T-SAFE-1/2 |
| S3 | Single-page app: URL never changes | Every screen looks like one | Fingerprint by DOM structure + headings, not URL | T-CRAWL-2 |
| S4 | Content changes between Discover and Execute | False FAILs | Locator ladder re-resolves; still missing → INCONCLUSIVE + "re-discover" hint, not FAIL | T-GEN-3 |
| S5 | Flaky tests | Trust in the report drops | One in-test wait/retry for the element (never a whole-run retry); flip tracking → `quarantined` | T-GEN-5 |
| S6 | Too many test cases | Hours-long runs | Template dedupe, priorities, smoke suite, time budget → rest marked BLOCKED (budget) | T-GEN-4 |
| S7 | OTP spam / account lockout | Real user locked out | One login per run, session reused until expiry, at most 1 login retry, then BLOCKED | T-AUTH-3 |
| S8 | Captcha | Bot gets blocked | Detect → `waiting_otp`-style manual step or BLOCKED; never bypass | T-AUTH-4 |
| S9 | OTP leaks into evidence | Security incident | Password/OTP fields masked in screenshots and video (Playwright `mask`); scrub logs; grep test | T-AUTH-2 |
| S10 | Two projects share one site or account at once | Logouts, corrupted results | Lock per environment; locks per credential set | T-Q-2 |
| S11 | Worker crashes mid-run | Run stuck "running" forever | Heartbeat + reaper marks `error` | T-Q-3 |
| S12 | Cross-project data leak | One customer sees another's evidence | `project_id` on every row and query; evidence served only after a project check; isolation test | T-ISO-1/2 |
| S13 | DRM video | Black check always fails | DRM detected (EME in use) → skip pixel checks, use player clock + frame counters; said in the result | T-MEDIA-6 |
| S14 | Sound can't be measured (headless, CORS, DRM) | False "no sound" | WebAudio analyser where allowed, else ffmpeg on a captured stream, else INCONCLUSIVE, never PASS | T-MEDIA-4 |
| S15 | Canvas / game / Flutter-web UIs | No DOM to crawl | Use the accessibility tree; then AI screens if allowed; else report "not explorable" | T-CRAWL-3 |
| S16 | iframes, shadow DOM, new tabs, popups | Missed elements | Playwright pierces shadow DOM; same-origin frames crawled; new tabs followed and closed; dialogs logged | T-CRAWL-4 |
| S17 | AI makes things up / costs too much | False passes, surprise bill | AI cases must pass a trial run; AI can only move PASS → INCONCLUSIVE, never → PASS; cost cap per run | T-AI-1…4 |
| S18 | WebSocket floods (many log lines, many viewers) | API slows down | One LISTEN per API process, logs batched, frames ≤ 1/s, events trimmed | T-WS-4 |
| S19 | Disk fills with videos and traces | Server stops | Video only on FAIL; retention days per project; cleanup job | T-RET-1 |
| S20 | Testing a site you don't own / production | Legal and safety risk | Environment `approved` with a note before any run; prod defaults to `read_only`; audit log | T-SAFE-3 |
| S21 | Android: emulator boot slow or device busy | Runs hang | Device pool with hold/release; boot timeout → BLOCKED (no device) | T-DROID-5 |
| S22 | App needs data (a purchased plan, a region) | Most tests fail the same way | Group failures with the same root cause → one "blocker" in the report (e.g. "Play needs a subscription") | T-REP-3 |
| S23 | The "app ID" given is a Play Store link | Can't download it legally | Accept only an uploaded APK or a package already installed on the device; a store link gets a clear message | T-INT-3 |

## 8. Phases

| # | Phase | Done when |
|---|---|---|
| 0 | **Skeleton**: git, Postgres (compose), migrations, FastAPI, auth, worker pool + locks + heartbeat, React shell, Projects CRUD, demo targets | T-Q, T-ISO, T-MIG green; can create 2 projects |
| 1 | **Web slice**: intake, Discover, features, templates, generate, execute, verify, report, live WebSocket | Full run on `site_shop` finds every planted bug (T-DEMO) with no false FAIL |
| 2 | **Dynamic cases**: model versions, diff, lifecycle, suites, editing in the UI | Changing `site_shop` (add/remove/rename pages) gives the right new/changed/obsolete cases |
| 3 | **Login + OTP**: credential sets, manual OTP over WebSocket, TOTP, session reuse/expiry, masking | T-AUTH green; OTP never found anywhere after a run |
| 4 | **Playback**: media pack on `site_ott` | T-MEDIA green; planted black/freeze/silence/subtitle bugs caught |
| 5 | **Android**: APK intake, device pool, crawl, logcat crash/ANR, toasts, recording, media on Android | Sample APK: report with recording; planted crash caught |
| 6 | **AI layer** (per project): screen names, journeys, extra cases, second look, cost cap | T-AI green; AI off → zero network calls |
| 7 | **Hardening**: rerun failed, history diff, export to Playwright, retention, email/SMS OTP providers, roles | Everything above still green |

## 9. Test tasks

**Oracles** (each planted bug has a known expected status):

| ID | `demo_targets/site_shop` (SPA) | Expected |
|---|---|---|
| T-DEMO-1 | Link to a 404 | FAIL major |
| T-DEMO-2 | "Add to cart" API returns 500 | FAIL, network evidence attached |
| T-DEMO-3 | Tab throws a JS error | FAIL, console attached |
| T-DEMO-4 | Search misses a known item | FAIL |
| T-DEMO-5 | "Delete account" button | BLOCKED, never pressed |
| T-DEMO-6 | Login + OTP (TOTP secret and manual mode) | Login passes |
| T-DEMO-7 | 2,000 product pages | Discover finishes inside its budget, 1 screen type |
| T-DEMO-8 | Healthy pages | PASS, zero false FAIL |

| ID | `demo_targets/site_ott` | Expected |
|---|---|---|
| T-DEMO-9…13 | Black video · freezes at 3 s · silent · subtitle track with no cues · buffering 8 s | FAIL critical each, with reason |
| T-DEMO-14 | Good video with 2 audio tracks | PASS play/pause/seek/audio switch |

**Unit and integration tests** (`backend/tests/`):

| Area | Tests |
|---|---|
| Queue (T-Q) | 1 two workers, one claim · 2 lock per environment blocks a second run · 3 dead heartbeat → `error` |
| Isolation (T-ISO) | 1 every API list/detail with project A's token never returns B's rows (looped over all routes) · 2 evidence URL of B → 404 for A |
| Migrations (T-MIG) | apply on an empty DB, roll back, apply again |
| Crawl (T-CRAWL) | 1 budget + template grouping · 2 SPA fingerprint · 3 canvas page → "not explorable" · 4 shadow DOM / iframe / new tab |
| Safety (T-SAFE) | 1 never-click never pressed · 2 logout detected → one re-login · 3 unapproved environment → run refused |
| Features (T-FEAT) | each demo page → the expected features detected; none on a plain page |
| Generate (T-GEN) | 1 templates × elements → expected cases · 2 stable keys across two Discovers · 3 changed locator → `changed`, missing → INCONCLUSIVE · 4 time budget → BLOCKED rest · 5 flip ×3 → `quarantined` · 6 user-edited case untouched by regeneration · 7 gone twice → `obsolete` |
| Verify (T-VER) | navigation target, DOM change, same-origin 4xx/5xx, third-party failure ignored, blank-page detection |
| Auth (T-AUTH) | 1 TOTP code matches RFC 6238 test vectors · 2 OTP/password not in DB, events, logs, runs/, screenshots · 3 lockout guard (max 1 retry) · 4 captcha → BLOCKED · 5 session expiry → re-login · 6 OTP wait timeout → BLOCKED |
| Media (T-MEDIA) | 1 start · 2 freeze · 3 black · 4 sound or INCONCLUSIVE · 5 subtitles · 6 DRM skips pixel checks · 7 buffering time measured |
| Android (T-DROID) | 1 APK parse · 2 tree parse (XML fixtures) · 3 logcat crash/ANR → FAIL critical · 4 toast capture · 5 no device → BLOCKED · 6 loop breaker |
| Intake (T-INT) | 1 https URL only · 2 APK size/type check · 3 store link refused with a message · 4 description stored and passed to features |
| WebSocket (T-WS) | 1 replay with `since` · 2 order kept · 3 bad origin/no token → close 1008 · 4 500 log lines/s batched, 50 sockets, API stays responsive · 5 OTP message never persisted |
| AI (T-AI) | 1 off → no network · 2 prompts scrubbed · 3 cost cap stops · 4 verifier can't promote to PASS |
| Report (T-REP) | 1 status mapping (each outcome → one status + severity) · 2 HTML failures first with evidence links · 3 same root cause grouped as one blocker |
| Retention (T-RET) | old runs' files removed, rows kept per setting |
| UI | `npm run build`; Playwright smoke: create project → add app → start run → live updates arrive → OTP box → report opens |
| Regression | Full runs on both demo sites give the same statuses as the last green run |

## 10. Definition of done (v1)

Two projects run side by side without touching each other's data. Each gets test cases built from its own app, and
those cases update when the app changes. A login with an OTP works from the dashboard. Every planted bug in both
demo sites is found and no healthy feature fails. Every FAIL carries a screenshot, a video and a log, and a run can
be watched live over the WebSocket.

## 11. Open decisions

1. **OTP methods for v1:** manual + TOTP (planned), or email/SMS now too?
2. **Reuse:** lift modules from `Desktop\FunctionalTesting` (planned), or write everything fresh?
3. **Postgres:** Docker or a local install?
4. **AI:** Claude API key available? (off per project until it's turned on)
5. **Dashboard users:** single user for v1, or logins with roles per project from the start?
