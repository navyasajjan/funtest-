# tester: AI functional testing for Web, Android and Android TV

Give it an app and a goal in plain English. It drives the app the way a person would. An LLM picks each next step, plain
code checks the result, and you get a step-by-step report. A passing run is saved as a script that `replay` runs again
**without the LLM**.

```
observe (driver) → decide (LLM picks one tool call) → validate + guardrails (code) → act (driver) → check (code)
```

| File | What it does |
|---|---|
| `tester.py` | Command line: `run`, `replay` |
| `core.py` | Observation format, tools and validation, guardrails, secret masking, LLM call, run/replay loops, pass/fail checker |
| `report.py` | `reports/<run-id>/report.html` + `run.json` |
| `web.py` | Web driver (Playwright) |
| `android.py` | Android driver + Android TV driver (Appium UiAutomator2 + adb) |

## Setup

```powershell
cd tester
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python -m playwright install chromium     # web only
```

Android/TV also needs: Android SDK (adb, build-tools/aapt), Appium 2+ with the uiautomator2 driver
(`npm i -g appium; appium driver install uiautomator2`). **Start Appium with `ANDROID_HOME` set**, or sessions fail:

```powershell
$env:ANDROID_HOME = "$env:LOCALAPPDATA\Android\Sdk"; appium
```

Settings come from environment variables. Alternatively, copy `.env.example` to `.env` in this folder and fill it in;
real environment variables win, and `.env` is git-ignored.

| Var | Meaning |
|---|---|
| `LLM_PROVIDER` | `groq` (default) or `openai` |
| `LLM_MODEL` | model id, default `openai/gpt-oss-120b`; must support tool calling |
| `GROQ_API_KEY` | your Groq key (or `OPENAI_API_KEY`) |
| `TEST_USER`, `TEST_PASS` (any `TEST_*`) | credentials. The AI only sees `{{TEST_PASS}}`; the driver types the real value |
| `APPIUM_URL` | default `http://127.0.0.1:4723` |

## Run

```powershell
python tester.py run --platform web --url http://127.0.0.1:8000/index.html --goal "Log in, submit the contact form" --name login_form
python tester.py run --platform android --app apks\ApiDemos-debug.apk --device emulator-5554 --goal "Open Views > Controls > 1. Light Theme, check it, go back home" --name apidemos_nav
python tester.py run --platform androidtv --app com.android.tv.settings/.MainSettings --device emulator-5556 --goal "Open Display & Sound using the D-pad, check it opened, come back" --name tv_settings
```

- `--app` takes a `.apk` path (installed with `adb install -r`), a `package/activity`, or just a `package`.
- Common flags: `--headed` (web), `--no-screenshots`, `--max-steps N` (default 40; 80 on TV), `--allow-destructive`, `--allow-errors`.
- Android: `--error-tag MyAppTag` also fails the test on `E/MyAppTag` logcat lines.
- Exit code: 0 = pass, 1 = fail.

## Replay (no LLM)

```powershell
python tester.py replay tests\login_form.json
python tester.py replay tests\tv_settings.json --device emulator-5556
python tester.py replay tests\tv_settings.json --no-restart   # start from the current screen (focus-drift check)
```

Replay restarts the app (Android/TV) and runs each recorded step by its locator. It stops at the first element that is
missing, or (TV) the first time focus is not where the recording says it should be, and the report names that step.

## What counts as a pass

All of these must be true. The LLM never grades its own test.
- The AI called `done(passed=true)`.
- At least one `assert_*` ran, and every one passed. They run in code against the real app.
- No crash, ANR, uncaught console error or HTTP 5xx happened, unless you passed `--allow-errors`.
- No guardrail stopped the run.

## Guardrails

- Step budget per run. Rejected actions count toward it: unknown tool, a tool not allowed on this platform, a missing
  element number, or bad arguments.
- Web never leaves the target host. Navigation to any other host is aborted and the run stops.
- Android/TV: if another app comes to the front (anything except the app itself or a permission dialog), the tool
  presses Back once and stops.
- Taps on elements labelled delete/remove/pay/buy/subscribe/send are blocked unless you pass `--allow-destructive`. On
  TV this also covers `center` pressed on a focused element with one of those labels.
- Secrets: only `{{TEST_*}}` placeholders can be typed. Every `TEST_*` value and the API key are masked in prompts,
  console output, reports and saved tests.
- One run per device at a time (OS file lock). A failing step is never retried automatically.

## Tests

```powershell
.venv\Scripts\python -m pytest -q
```

- `tests/test_core.py`: action validation per platform, destructive block, host and package allowlists, secret masking,
  verdict rules.
- `tests/test_android.py`: builds observations from `tests/fixtures/*.xml` (a normal screen, a TV screen with one focused
  element, a near-empty Flutter screen, a Compose screen without ids). Also covers locator priority, D-pad direction and
  focus pathing (simulated grid), the empty-tree warning, logcat, media session parsing and screenshot helpers. No
  device needed.
- `tests/test_web.py`: the fixture site in `tests/site/`. A full run with a scripted fake LLM, then a replay with the LLM
  disabled. Also checks console error / 500 detection, the off-site block, rejected actions, the step budget, and that
  no secret appears in any output.

The fixture site can be served by hand with `python tests/site/serve.py 8000`.

## Device smoke tests (manual)

**Android, ApiDemos**: download
https://github.com/appium/android-apidemos/releases/latest/download/ApiDemos-debug.apk into `apks/`, start an emulator,
then run the `apidemos_nav` command above, followed by `python tester.py replay tests\apidemos_nav.json`.

**Android TV, Settings**: start an Android TV emulator. Finish or skip first-boot setup so that Settings opens. Then:
1. Run the `tv_settings` command above.
2. Run `python tester.py replay tests\tv_settings.json`. It should pass.
3. Check drift detection: open Settings, press Down a few times on the remote, then run
   `python tester.py replay tests\tv_settings.json --no-restart`. It should fail at step 1 with "focus drift".

If an app stays on its splash screen in the emulator, the emulator may have no DNS. Start it with
`emulator -avd <name> -dns-server 8.8.8.8`.
