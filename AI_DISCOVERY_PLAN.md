# AI discovery plan (from ai.md, checked against what already exists)

## Status (2026-12-12): steps 1–5 built

| Step | Where | Proven by |
|---|---|---|
| 1 One observation format | `engine/observe.py` (WebConnector, AndroidConnector) | used by every test below |
| 2 Getting in that learns | `engine/onboard.py`, `engine/getting_in.py`, table `learned_steps` | `tests/test_onboard.py`; `test_discovery.py`: an unseen age gate passed by AI once, then 0 AI calls |
| 3 Navigation graph | table `transitions`, filled by web Discover (links) and Android explore (real taps) | `test_discovery.py` map tests |
| 4 Ask a person | `RunContext.wait_for_help`, `POST /runs/{id}/help`, dashboard "I'm stuck" box | `test_discovery.py`: a login unblocked once, never asked again |
| 5 Features and map view | `engine/features.py` (rules), `Ai.label_screens` (AI on), dashboard **Map** tab | `test_discovery.py` |

Not done: Android TV (D-pad) and iOS (no devices); feature-specific test generation beyond today's search/media tests.

## Verdict

ai.md is a good direction, but it was written for the old `funtest/` engine. This engine already does most of it:

| ai.md asks for | Status here |
|---|---|
| Phase 0: audit, regression baseline | Done: 150+ backend tests, demo sites with planted bugs |
| Web connector (Playwright) | Done: crawl, generate tests, run, evidence, report |
| Android APK connector (ADB) | Done: install, explore, tests; verified on an emulator with aha |
| Store screens, elements, versions in PostgreSQL + JSONB | Done: `app_models`, `screens`, `elements`, versioned with diffs |
| Generated tests that use verified locators and fixed checks | Done: the locator ladder; AI never decides PASS |
| Credentials kept out of the map and the logs | Done: Fernet-encrypted, scrubbed from logs |
| Live progress (WebSockets), dashboard | Done |
| Limits on screens, time, depth | Done: per-project budgets |
| **Handle unseen onboarding: pop-ups, language, consent, ads** | **Rules only** (added this week for aha). No AI fallback yet |
| **Navigation graph (screen → action → screen)** | **Missing**: transitions are not stored |
| **Ask for help when blocked** | **Only for one-time codes** |
| **Feature understanding (this screen is Search, Player...)** | **Partly**: AI suggests tests; screens are not labelled |

So the real work is the four bold rows. Together they make the "observe → understand → act → verify" loop.

## What to skip (and why)

- **Redis + Celery**: the Postgres job queue already handles locking, heartbeats and retries. A second system adds moving parts and fixes nothing.
- **Neo4j, pgvector**: one table of transitions covers a navigation graph of a few hundred screens. Add them only if a real need appears.
- **S3 object storage**: evidence on local disk is fine on one machine. Move it when the platform runs on a server.
- **OpenAI/Claude model router**: one provider behind one small module (`engine/ai.py`) is enough. A router is code to maintain with no user benefit today.
- **iOS, desktop, hardware**: they need a Mac, devices and hardware we don't have. ai.md itself says not to start them before the shared abstraction works.
- **A rewrite**: ai.md agrees. Everything below extends the current engine.

## The plan: 5 steps, each shippable on its own

### Step 1: one observation format (2–3 days)
Web pages and Android screens already turn into similar data. Give them one shape:
`Observation {platform, screen fingerprint, title, screenshot path, elements [{id, role, name, enabled, bounds}], texts}`
- Web: built from the existing `facts.js` output. Android: from `ui.read()`.
- Both connectors gain the same three calls: `observe()`, `act(element id | text | key)`, `restart()`.
- **Done when:** all existing tests pass unchanged, and one test drives a demo site and the fake phone through the same interface.

### Step 2: onboarding that learns (4–5 days), the highest-value step
This is the problem that hit aha twice. Layered, cheapest first:
1. **Rules** (exist now): close buttons, Save/Continue, pick the first choice when the button is greyed out, Email/Mobile tabs.
2. **Learned steps**: what worked last time for this app, stored per screen fingerprint. No AI cost on repeat runs.
3. **AI, only when 1 and 2 fail**: send the screenshot plus the element list. Get a structured answer: `{kind: popup | consent | language | onboarding | login | home | blocked, action: tap element N | type username | wait | ask a person, reason}`.
4. **Verify after every action**: the screen must change. If it doesn't, try the next option. After 3 failures, ask a person (step 4).
- The AI picks only from elements that really exist on the screen (the same guard `propose_cases` already uses), and never taps never-click words (pay, subscribe, delete...).
- Steps that worked are saved and shown in the dashboard ("Getting in: closed offer pop-up → picked Telugu → Save").
- **Done when:** 3 new demo variants the rules have never seen (a cookie wall, a 3-page intro carousel, an age gate) are passed by the AI. Then they are passed again with **zero** AI calls on the second run. The aha website and app still pass.
- **Cost:** roughly 1–3 AI calls per new kind of start screen, only the first time.

### Step 3: navigation graph (2–3 days)
- New table `transitions (model_id, from_screen, element, to_screen, verified_at)`, filled during exploring on web and Android.
- Used for: loop detection (stop trying actions that lead back to known screens); shortest path to replay a test (instead of the full recorded path); "untested routes" in the report.
- **Done when:** the explorer never visits the same screen state twice in a run, and the map survives restarts with a version.

### Step 4: ask a person when stuck (2 days)
- Reuse the one-time-code pattern: the run pauses in state `waiting_help`, the dashboard shows the screenshot and asks "What should I press here?" (tap on the picture, or type a button's words).
- The answer becomes a learned step (step 2), so it is asked only once per app.
- **Done when:** a demo screen that nothing can pass (a custom drawn button with no label) is solved by one answer, then passed automatically.

### Step 5: features and the map view (3–4 days)
- AI labels each screen with a feature name (Home, Search, Player, Profile, Settings, Plans...). Labels are hints: they name tests and group the report, never decide a result.
- Dashboard "App map": screens as cards grouped by feature, arrows from the transitions, onboarding steps at the top, "not reached yet" in grey.
- Test generation adds feature tests where the label is confident and the elements exist (e.g. Search: type a word, results appear).
- **Done when:** the aha web and aha app maps show their main features, and the generated tests run with the same pass/fail rules as today.

### Later, when hardware exists
- **Android TV**: D-pad focus navigation (`input keyevent` 19–23) instead of taps. Medium effort, same connector.
- **iOS**: Appium + XCUITest behind the same connector. Needs a Mac and a device.

## Order and total
Step 1 → 2 → 4 → 3 → 5. Step 2 gives the most value right away. Step 4 makes "never get stuck" true. About **3 weeks** of focused work in total.

## Rules carried over from ai.md (all already followed)
No app-specific code or selectors (no "if aha"). AI never decides PASS/FAIL. An AI-named element is not verified until a tap on it is observed to work. A map is not "complete" just because every button was clicked; coverage is reported as screens reached versus screens seen.
