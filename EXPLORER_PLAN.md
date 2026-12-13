# FUNTEST plan v3: record every click, full app dashboard, rerun anything

Updated 2026-12-13. Replaces v2. Built on the code as it is now (branch `phase-0-skeleton`, uncommitted).
Earlier plans still stand: [PLAN.md](PLAN.md) (platform), [AI_DISCOVERY_PLAN.md](AI_DISCOVERY_PLAN.md) (onboarding, map).

## Build status (2026-12-13)

| Phase | Built | Where | Proven by |
|---|---|---|---|
| 1 Record every test step | `actions` table; web: before/after pictures, element box + properties, video + trace kept for every test (setting `recording`); Android: swipe to find, screen recording, before/after | `migrations/009_actions.sql`, `engine/recording.py`, `web/execute.py`, `android/engine.py`, `android/device.py` | `tests/test_actions.py` |
| 2 Record discovery + pause | web page opens and every Android discovery tap recorded; pause / resume (`POST /runs/{id}/pause`, `/resume`), waits between actions | `context.py`, `runs/router.py`, `worker.py` | `test_actions.py` pause tests |
| 3 Discovery that clicks | `explore` run: presses buttons, menus, icon-only and clickable `div`s, level order, menu buttons re-opened when needed, header items pressed once per run, crash / JS error / left-the-app detection | `engine/explore.py`, `engine/exploring.py`, `observe.py`, demo `site_spa` | `tests/test_explore.py` (real Chromium on `site_spa`, fake Android) |
| 4 AI understanding + why | one AI call per step (`Ai.next_step`), `max_steps` (project setting, default 40), rejected picks count, no spending cap while exploring, `replay` run with zero AI calls; understanding + reason on every action | `engine/ai.py`, `engine/explore.py` | `test_explore.py`: stops at `max_steps`; replay makes 0 LLM calls |
| 5–6 Workspace | 13 sections at `/projects/:p/apps/:a/:section`; read API `overview`, `screens`, `elements`, `actions`, `journeys`, `evidence` | `frontend/src/features/workspace/`, `discovery/router.py` | `npm run build`, vitest (41), `test_actions.py` workspace tests |
| 7 Retest + media | `kinds`, `checks`, `failed_only` filters; media checks selectable, one line per check | `runs/router.py`, `web/media.py`, `testcases/repo.py` | `test_actions.py` presets, `test_media.py` audio/subtitles reruns |
| 8 Reports | discovery + functional, HTML / PDF / JSON / CSV | `results/report.py`, `discovery/router.py` | `test_actions.py` reports |
| 9 Full check | see the final test run in the handover message | | |

Not built: audio-language switching check (no demo with two audio tracks wired yet); TV (D-pad) exploring, so the 80-step TV budget has no platform to apply to yet; iOS.

## 1. What you asked for

1. **Record every click.** During discovery *and* while test cases run, Playwright (web) and adb (Android) press real
   buttons, scroll to reach them, and every press is recorded and saved: what was pressed, where, why, the screen
   before and after, the video, and the result.
2. **A full dashboard per app** with 13 sections: Overview, Discovery Explorer, Journey Explorer, App Map, Screens &
   Elements, Action History, Test Cases, Test Suites, Test Execution, Media Testing, Screenshots & Evidence, Reports,
   Quick Testing / Retest Center.
3. **Rerun anything:** one button, one navigation, one video, login, search, audio, subtitles, one case, a whole suite.

Rule for all of it: **every number, picture and row on the dashboard comes from a stored record of a real run.**

---

## 2. Where the code is today

| Need | Today | Gap |
|---|---|---|
| Clicks during web tests | `web/execute.py run_case` clicks via Playwright locators (Playwright scrolls into view by itself) | ok |
| Clicks during Android tests | `android/engine.py run_case` taps by position from the UI tree | **no scrolling**: a control below the fold is "not found" |
| Web video + trace per test | recorded for every test… | **…but deleted unless the test FAILS** |
| Android video | none | **no `screenrecord`** |
| Screenshots per step | one picture **after** each step | **no "before" picture, no box around what was pressed** |
| Record of each press | steps list inside `results.steps` (test runs only) | **no action record**; discovery presses are not saved at all |
| Web discovery | follows links only (`crawl.py`), level by level | **never clicks buttons, menus, icons** |
| Android discovery | taps every control, level by level, Back instead of restart | taps not saved; no scrolling |
| Element positions and properties | Android has bounds in memory; web has none | **not stored** |
| What the AI understood | AI used only to get past pop-ups and to name features | **no per-screen reading, no "why this action"** |
| Saved during the run | events + results as they happen; app model only at the end | **discovery lost if stopped; no pause** |
| Levels 1–4, level runs, duplicates with reasons | built (`levels.py`, `run_levels`) | Level 4 has no button |
| Rerun selected cases | built (`case_ids`) | no presets (buttons, videos, audio…) |
| Media checks | one case checks picture, sound, subtitles, pause, seek together (`web/media.py`) | **audio and subtitles can't be rerun on their own**; web only |
| UI | one project page: Overview, Tests, Map, History, Settings | **no per-app workspace** |
| Reports | HTML functional report | no discovery report, no JSON/CSV/PDF |

---

## 3. The one new record: `actions`

Every press, type, scroll, back and page open, in discovery **and** in test runs, writes one row the moment it happens.

| Column | Holds |
|---|---|
| id, project_id, app_id, run_id, seq, at, duration_ms | where and when, in order |
| phase | `discover` / `test` / `retest` |
| case_id, result_id | the test case and result it belongs to (test runs) |
| connector | `playwright` / `adb` |
| kind | `open`, `tap`, `type`, `scroll`, `back`, `restart` |
| from_screen, to_screen | screen before / after (fingerprints, linked to `screens`) |
| element | jsonb: name, role, ids (test-id / resource-id / DOM id), locator used, **bounds**, properties (enabled, selected, in nav, in dialog…) |
| level | 1–4 |
| chosen_by, reason | `rule` / `ai` / `person` / `test`, and **why** ("Level 1: in the bottom tab bar", or the AI's reason) |
| status | `interacted`, `navigation_verified`, `functionally_verified`, `failed`, `blocked` |
| before_shot, after_shot | pictures; the before picture has the pressed element's box drawn on it |
| verdict | jsonb: what changed (URL, screen, dialog opened, text appeared), JS errors, failed calls, crash |

Also (small changes to existing tables):
- `elements`: `status` (discovered → identified → interacted → navigation verified → functionally verified / failed / blocked / untested), `level`, `bounds`, `confidence`, `grounding`; properties go in the existing `data` jsonb.
- `screens`: `understanding` jsonb (what the AI or the rules understood), `level`.
- `app_models.state` (`building` / `complete`): the model is created when discovery starts and filled as it goes, so nothing is lost if a run stops.
- `runs.pause_requested` + state `paused`.
- `evidence` keeps videos and traces for **every** test (see the recording setting below).

One helper, `record_action(...)`, is called from the four places that press things: web test runner, Android test
runner, Android explorer, and the new web explorer. No other code writes it.

---

## 4. Recording: how each press is captured

**Web (Playwright), each step:**
1. find the element (locator ladder, as now); Playwright scrolls it into view;
2. read its box (`bounding_box()`) and properties;
3. **before** picture with the box drawn (a short-lived outline added in the page, removed right after);
4. click / type;
5. wait for the page to settle (as now);
6. **after** picture, compare before/after, write the action row.
Video and Playwright trace: **kept for every test** (today they are deleted on PASS).

**Android (adb), each step:**
1. read the UI tree; if the control is not on screen, **swipe the scrollable list and look again** (up to N swipes);
2. before picture (box drawn by the dashboard from stored bounds, no image library needed);
3. tap; wait; read the tree; after picture; crash check; write the action row.
Video: `adb shell screenrecord` running for the whole test, pulled when it ends (3-minute device limit per file:
long tests are recorded in parts).

**Recording setting per project:** `everything` (default, as you asked) or `failures only`. Retention days already
exist; the cleanup job is extended to action pictures and videos so the disk doesn't fill.

---

## 5. The dashboard: one workspace per app

Route: `/projects/:p/apps/:a/:section`, with a left-hand list of the 13 sections. The project page keeps the list of
apps and opens the workspace. Existing components are moved in, not rewritten.

| Section | What you see | Data | Reuses |
|---|---|---|---|
| **1 Overview** | screens, elements, features, journeys, test cases; PASS/FAIL/BLOCKED/INCONCLUSIVE; elements by status; progress per level; latest run; recent AI decisions | counts over the tables | `SummaryTiles`, `LevelsSummary` |
| **2 Discovery Explorer** | left: navigation tree (screens by level, parent → child from the graph). Middle: the real screenshot with **boxes on every element**, coloured by status; hover/click a box. Right: element name, role, ids, locator, properties, level, status; **what the AI understood** about this screen; **actions on this screen** with before/after; verification results | `screens`, `elements`, `screens.understanding`, `actions` | screenshot endpoint exists |
| **3 Journey Explorer** | interactive graph: screens as nodes, presses as arrows, laid out by level; click a node → its screen, click an arrow → the action with pictures; highlight a path from the start screen | `transitions` + `actions` | plain SVG, no new library |
| **4 App Map** | screens grouped by feature (Home, Search, Player…), getting-in steps, screens not reached yet | existing `/map` | `AppMapCard` |
| **5 Screens & Elements** | one table of all elements; filter by screen, kind, level, status; "untested" and "only clicked, not verified" one click away | `elements` | — |
| **6 Action History** | timeline of every action (discovery and tests): time, action, element, locator, connector, why, result; open one → before/after side by side, video at that moment | `actions` | — |
| **7 Test Cases** | all cases with level, status, last result, linked element and screen; edit, disable, rerun | `test_cases`, `results` | `CasesCard`, `CaseEditor`, `ChangesCard` |
| **8 Test Suites** | smoke / regression / media / custom, per level; run a suite | `test_cases.suites` | — |
| **9 Test Execution** | runs list, live run (current screenshot, current step, next step, level progress, pause / resume / stop), results with step-by-step pictures and video | `runs`, `results`, `actions`, `evidence` | `RunLive`, `RunsTable`, `ResultsPanel`, `LevelSteps` |
| **10 Media Testing** | every video found; per check: starts, picture (not black), not frozen, buffering time, sound, audio language switch, subtitles, pause, seek; frames and video | media cases + per-check results | — |
| **11 Screenshots & Evidence** | gallery of every picture, video, trace and log; filter by run, screen, test, status | `evidence` + `actions` pictures | — |
| **12 Reports** | Discovery report and Functional report; download HTML, PDF, JSON, CSV | `results/report.py` (HTML exists) | — |
| **13 Quick Testing / Retest** | one-click reruns (next section) | `execute` runs with filters | `case_ids` exists |

**Live view during a run** (inside Test Execution, and Discovery Explorer while discovering): current screenshot with
boxes, what the AI understood, current level, next planned action, actions done, results so far, remaining queue.
New WebSocket events: `action` (row id + pictures) and `plan` (next action + queue size). The socket already exists.

**API** (all under `/api/projects/{p}/apps/{a}/`, all project-checked like today):
`overview`, `screens`, `screens/{id}`, `elements?screen&kind&level&status`, `actions?run&screen&element&case&status`
(paged), `actions/{id}/before|after`, `journeys`, `evidence?run&type`, `reports/{discovery|functional}.{html|pdf|json|csv}`.

---

## 6. Rerun anything (Quick Testing / Retest Center)

All reruns are an `execute` run with filters, so they record actions and evidence exactly like a normal run.

| Button | Runs |
|---|---|
| All buttons | cases of kind `button`, `card` |
| All navigation | `page`, `link`, `nav`, `tab`, `launch` |
| All videos | `media` |
| Login | a fresh login (ignoring the saved session) + the "is logged in" check, as a result with pictures |
| Search | `search` |
| Audio | media cases, only the sound and audio-language checks |
| Subtitles | media cases, only the subtitle check |
| Level 1 / 2 / 3 / 4 | `levels` run (adds the missing Level 4 button) |
| This button / this navigation / this video | from any element, action, screen or case: its own case (`case_ids`) |
| Failed last time | cases whose last result was FAIL or INCONCLUSIVE |
| Full regression / a suite | `suite` |

Needed for this: `execute` accepts `kinds` and `checks`; `check_media` runs only the checks asked for; each media
check is stored as its own line in the result (so Media Testing and reports can show audio and subtitles separately).
Before every rerun the element is found again by its locator ladder; if it is gone the result is INCONCLUSIVE with
"re-discover", never a false FAIL (as today).

---

## 7. Discovery that clicks (so the explorer has real data)

The dashboard is only as good as what discovery records, so this is part of the plan:
- **Web:** after the link pass, press buttons, tabs, menu toggles, icons and clickable `div`s, level by level, through
  the existing `WebConnector`. Wider element reading (`facts.js` / `OBSERVE_JS`): bounds, accessible names, icon
  names from `title`/`alt`/SVG title, `menuitem`, `tabindex`, pointer-cursor elements. Each press: the same 6
  recording steps; a press that opens a new screen adds a graph edge and a `nav:` test case.
- **Android:** scroll each list once; count clickable parents; explore menus that open in place; record every tap.
- **What the AI understood:** one AI call **per step** while exploring: screenshot + numbered element list → screen
  kind, regions (top bar, bottom bar, menu, content rows, player, form, dialog), the next element to press and why.
  Stored with the step (`actions.understanding`) and on the screen for display. The AI may only name elements from
  the list; a press it suggests must match exactly one real element. AI off → the same fields from position rules.
- **AI cost (step budget, no caching by screen type):** one screen often needs several different actions, so a
  decision cached per screen type would repeat itself and loop. Instead:
  - **run:** one AI call per step, capped by `max_steps` (40 for web and Android, 80 for TV). Rejected actions (an
    id not on the screen, a never-press word, no visible change) count toward the budget.
  - **replay:** follows the recorded actions with **zero** AI calls.
  - No spending cap for now: the step budget is the limit.
  - Test: with a fake LLM, a run stops at `max_steps`, and a replay makes zero LLM calls.
- **Why this action:** every action stores its reason (the level rule that ranked it, or the AI's reason).
- **Statuses:** a click alone is only `interacted`; `navigation_verified` needs the expected screen; `functionally_verified`
  needs a feature check (results appear, tab selected, video plays, subtitle shows).

---

## 8. Phases

| # | Phase | Work | Done when | Size |
|---|---|---|---|---|
| 0 | Baseline | Commit current work; run all tests on Postgres | green suite recorded | ½ day |
| 1 | **Record every test step** | `actions` table + `record_action`; web before/after with box; keep video + trace for every test (setting); Android swipe-to-find, `screenrecord`, before/after; retention covers it | After a web and an Android test run: every step has an action row, two pictures and a box; every test has a video; tests for a control below the fold pass on Android | 4–5 days |
| 2 | **Record discovery + pause** | model saved as it is built; Android explorer writes actions; pause / resume / stop; resume after a crash | Kill a worker mid-discovery → rerun continues with no duplicate rows | 3 days |
| 3 | **Web discovery that clicks** | wider element reading with bounds and properties; press non-link controls level by level; statuses | Demo pages with JS-only nav, hamburger menu, icon-only search, clickable `div` are found, pressed, recorded, verified; a "button does nothing" ends Failed | 1.5 weeks |
| 4 | **What the AI understood + why** | `Ai.read_screen` once per step, `max_steps` budget, replay mode, reasons on every action | Fake-LLM tests: a wrong element id is ignored and counted; the run stops at `max_steps`; a replay makes 0 LLM calls | 4–5 days |
| 5 | **Workspace part 1** | app workspace shell, read API; Overview, Discovery Explorer, Screens & Elements, Action History, Screenshots & Evidence | Every number links to its rows; UI smoke test opens each section on a real demo run | 1.5 weeks |
| 6 | **Workspace part 2** | Journey Explorer (SVG graph), App Map moved in, Test Cases / Suites / Execution moved in, live view with pause/resume/stop | Graph arrows equal `transitions` rows; existing UI tests pass | 1 week |
| 7 | **Retest Center + Media Testing** | `kinds` / `checks` filters, presets, Level 4 button, per-check media results, audio-language check | Each preset runs only its cases; audio-only rerun reports only audio; planted media bugs still caught | 1 week |
| 8 | **Reports** | Discovery report; Functional report; HTML, PDF (Playwright `page.pdf`, no new dependency), JSON, CSV | Exports match the dashboard counts | 3–4 days |
| 9 | **Full check + polish** | Full runs on all demo sites, the real website and one APK; compare with baseline; UI polish | No new false FAILs; every dashboard section shows real data for each app | 1 week |

**Total: about 8 weeks.** Phase 1 gives you recorded clicks with videos in the first week. Phases 1–4 make the data;
5–8 show it; each phase reports what existed, what changed, what was tested and what is still missing.

## 9. Decisions needed

1. **Commit the current work first?** Strongly recommended: nothing on this branch is committed yet.
2. **Recording default:** keep video + trace for **every** test (uses much more disk; old runs are cleaned after the
   project's retention days), or only for failures with pictures for every step?
3. **AI cost:** settled: one call per step, `max_steps` 40 (web, Android) / 80 (TV), replay makes no calls, no spending cap.
4. **iOS:** not in this plan (needs a Mac and a device).

## 10. Limits to know

- Android `screenrecord` stops after 3 minutes per file and does not record some protected (DRM) video; such parts
  show black in the recording, which is noted, not reported as a failure.
- Custom-drawn screens (canvas, games, Flutter without accessibility) have no element tree: they can be pressed only
  by position, with low confidence.
- "Functionally verified" exists only where a feature check exists; other controls stop at "navigation verified" or
  "interacted", and the dashboard says so.
