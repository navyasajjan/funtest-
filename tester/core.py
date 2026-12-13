"""Shared core: observation format, tools + validation, guardrails, secrets, the LLM call, run/replay loops, checker.

Every driver (web.py, android.py) implements:
    observe(shot_path) -> Observation      act(action) -> ActionResult      check(action) -> ActionResult (truthy = passed)
    resolve(ref) -> locator dict           replay_step(step) -> ActionResult  close()
"""
import json
import os
import re
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlparse

import report

ROOT = Path(__file__).parent
DESTRUCTIVE = re.compile(r"(?i)\b(delete|remove|pay|buy|subscribe|send)\b")
PLACEHOLDER = re.compile(r"\{\{(TEST_[A-Z0-9_]+)\}\}")  # only TEST_* vars can be typed: the AI can't exfiltrate API keys
KEY_VARS = ("GROQ_API_KEY", "OPENAI_API_KEY")
BUDGET = {"web": 40, "android": 40, "androidtv": 80}
PROVIDERS = {  # both speak the OpenAI chat-completions + tools format
    "groq": ("https://api.groq.com/openai/v1/chat/completions", "GROQ_API_KEY"),
    "openai": ("https://api.openai.com/v1/chat/completions", "OPENAI_API_KEY"),
}
DEFAULT_MODEL = "openai/gpt-oss-120b"


# ---------- data ----------

@dataclass
class Element:
    ref: int
    kind: str
    name: str
    focused: bool = False
    extra: str = ""  # value=..., options: ..., checked


@dataclass
class Observation:
    platform: str
    screen: str
    app: str
    elements: list[Element]
    errors: list[str] = field(default_factory=list)   # everything seen since the last step
    fatal: list[str] = field(default_factory=list)    # the subset that fails the test (crash, ANR, console error, 5xx)
    warnings: list[str] = field(default_factory=list)
    player: str = ""
    screenshot: str = ""  # file path, or "" when blocked/disabled
    stop: str = ""        # set when a guardrail ended the run (left the host / app)

    def get(self, ref: int) -> Element | None:
        return next((e for e in self.elements if e.ref == ref), None)

    def focused(self) -> Element | None:
        return next((e for e in self.elements if e.focused), None)

    def text(self) -> str:
        lines = [f'platform: {self.platform}   screen: "{self.screen}"   app: {self.app}']
        for e in self.elements:
            star = "*" if e.focused else ""
            lines.append(f'[{e.ref}]{star} {e.kind} "{e.name}"' + (" (FOCUSED)" if e.focused else "")
                         + (f" {e.extra}" if e.extra else ""))
        lines.append("errors: " + ("; ".join(self.errors) if self.errors else "none"))
        if self.player:
            lines.append(f"player: {self.player}")
        lines.append("screenshot: " + ("available" if self.screenshot else "blocked"))
        lines += [f"warning: {w}" for w in self.warnings]
        if self.stop:
            lines.append(f"STOPPED: {self.stop}")
        return mask("\n".join(lines))


@dataclass
class ActionResult:
    ok: bool
    detail: str = ""
    locator: dict | None = None
    keys: list[str] = field(default_factory=list)   # TV: D-pad presses actually sent
    warnings: list[str] = field(default_factory=list)
    stop: str = ""

    def __bool__(self) -> bool:  # check() returns this; truthy means the assertion passed
        return self.ok


# ---------- tools ----------

ALL = {"web", "android", "androidtv"}
REF = {"type": "integer", "description": "element number from the current list"}
STR = {"type": "string"}
TV_KEYS = ["up", "down", "left", "right", "center", "back", "home", "play_pause"]
# name: (platforms, description, properties, required)
TOOLS = {
    "assert_text": (ALL, "Check this text is on screen now.", {"text": STR}, ["text"]),
    "assert_visible": (ALL, "Check element [ref] is visible.", {"ref": REF}, ["ref"]),
    "wait": (ALL, "Wait for loading.", {"seconds": {"type": "number", "minimum": 0, "maximum": 5}}, ["seconds"]),
    "back": (ALL, "Go back.", {}, []),
    "done": (ALL, "Finish the test.", {"passed": {"type": "boolean"}, "reason": STR}, ["passed", "reason"]),
    "tap": ({"web", "android"}, "Tap/click element [ref].", {"ref": REF}, ["ref"]),
    "type": ({"web", "android"}, "Replace the text in field [ref].", {"ref": REF, "text": STR}, ["ref", "text"]),
    "select": ({"web"}, "Pick an option in dropdown [ref].", {"ref": REF, "option": STR}, ["ref", "option"]),
    "scroll": ({"web"}, "Scroll the page.", {"direction": {"type": "string", "enum": ["up", "down"]}}, ["direction"]),
    "swipe": ({"android"}, "Swipe the screen; 'up' moves content up to show more below.",
              {"direction": {"type": "string", "enum": ["up", "down", "left", "right"]}}, ["direction"]),
    "hide_keyboard": ({"android"}, "Hide the on-screen keyboard.", {}, []),
    "accept_permission_dialog": ({"android"}, "Allow a system permission dialog.", {}, []),
    "restart_app": ({"android"}, "Close and reopen the app.", {}, []),
    "press": ({"androidtv"}, "Press a remote key.", {"key": {"type": "string", "enum": TV_KEYS}}, ["key"]),
    "focus": ({"androidtv"}, "Move D-pad focus onto element [ref] (code finds the path).", {"ref": REF}, ["ref"]),
    "assert_focused": ({"androidtv"}, "Check element [ref] has focus.", {"ref": REF}, ["ref"]),
    "assert_playing": ({"androidtv"}, "Check video/audio is really playing (position advances).",
                       {"seconds": {"type": "number", "minimum": 1, "maximum": 15}}, ["seconds"]),
}


def tool_schemas(platform: str) -> list[dict]:
    return [{"type": "function", "function": {"name": n, "description": d, "parameters": {
        "type": "object", "properties": p, "required": r}}}
        for n, (plats, d, p, r) in TOOLS.items() if platform in plats]


def _coerce(v, spec):
    """Models often send "3" for 3 or "true" for true: parse those; anything else stays as-is and fails the type check."""
    if isinstance(v, str) and spec.get("type") in ("integer", "number") and re.fullmatch(r"-?\d+(\.\d+)?", v.strip()):
        return float(v) if "." in v else int(v)
    if isinstance(v, str) and spec.get("type") == "boolean" and v.lower() in ("true", "false"):
        return v.lower() == "true"
    return v


def validate(action: dict, platform: str, obs: Observation) -> str:
    """Return why the action is rejected, or "" if it is fine. Coerces arg types in place."""
    name, args = action.get("tool"), action.get("args")
    if name not in TOOLS:
        return f"unknown tool {name!r}"
    plats, _, props, required = TOOLS[name]
    if platform not in plats:
        return f"{name} is not allowed on {platform}"
    if not isinstance(args, dict):
        return "args must be an object"
    if extra := set(args) - set(props):
        return f"unexpected args {sorted(extra)}"
    if missing := [r for r in required if r not in args]:
        return f"missing args {missing}"
    for k, spec in props.items():
        if k not in args:
            continue
        v = args[k] = _coerce(args[k], spec)
        t = spec.get("type")
        if t == "integer" and (not isinstance(v, int) or isinstance(v, bool)) \
                or t == "number" and (not isinstance(v, (int, float)) or isinstance(v, bool)) \
                or t == "boolean" and not isinstance(v, bool) \
                or t == "string" and not isinstance(v, str):
            return f"{k} must be {t}"
        if "enum" in spec and v not in spec["enum"]:
            return f"{k} must be one of {spec['enum']}"
        if "minimum" in spec and v < spec["minimum"] or "maximum" in spec and v > spec["maximum"]:
            return f"{k} must be between {spec.get('minimum')} and {spec.get('maximum')}"
    if "ref" in args and obs.get(args["ref"]) is None:
        return f"no element [{args['ref']}] on this screen"
    return ""


def guard(action: dict, obs: Observation, allow_destructive: bool) -> str:
    """Block taps on delete/remove/pay/buy/subscribe/send unless allowed. On TV, 'center' acts on the focused element."""
    if allow_destructive or action["tool"].startswith("assert"):
        return ""
    target = obs.get(action["args"]["ref"]) if "ref" in action["args"] else None
    if action["tool"] == "press" and action["args"].get("key") == "center":
        target = obs.focused()
    if target and DESTRUCTIVE.search(target.name):
        return f'blocked: "{target.name}" looks destructive (run with --allow-destructive to permit)'
    return ""


def same_host(url: str, host: str) -> bool:
    p = urlparse(url)
    return p.scheme in ("about", "data", "blob") or (p.hostname or "").lower() == host.lower()


def allowed_package(pkg: str, app_pkg: str) -> bool:
    return pkg == app_pkg or "permissioncontroller" in pkg or pkg == "com.android.packageinstaller"


# ---------- secrets ----------

def _secrets() -> dict[str, str]:
    return {k: v for k, v in os.environ.items() if v and (k.startswith("TEST_") or k in KEY_VARS)}


def fill(text: str) -> str:
    """Swap {{TEST_X}} for the env value. Only drivers call this, right before typing."""
    def one(m):
        if (v := os.environ.get(m.group(1))) is None:
            raise ValueError(f"{m.group(1)} is not set in the environment")
        return v
    return PLACEHOLDER.sub(one, text)


def mask(obj):
    """Replace every secret value with its {{NAME}} placeholder, in strings, lists and dicts."""
    if isinstance(obj, str):
        for k, v in sorted(_secrets().items(), key=lambda kv: -len(kv[1])):  # longest first: no partial overlaps
            obj = obj.replace(v, "{{" + k + "}}")
        return obj
    if isinstance(obj, list):
        return [mask(x) for x in obj]
    if isinstance(obj, dict):
        return {k: mask(v) for k, v in obj.items()}
    return obj


def say(msg: str) -> None:
    print(mask(msg), flush=True)


# ---------- LLM ----------

def decide(messages: list[dict], tools: list[dict]) -> dict:
    """One chat call that must return one tool call. Returns {"tool","args"} or {"error": why}."""
    provider = os.environ.get("LLM_PROVIDER", "groq").lower()
    if provider not in PROVIDERS:
        raise SystemExit(f"LLM_PROVIDER must be one of {sorted(PROVIDERS)}")
    url, key_var = PROVIDERS[provider]
    if not (key := os.environ.get(key_var)):
        raise SystemExit(f"{key_var} is not set")
    body = json.dumps({"model": os.environ.get("LLM_MODEL", DEFAULT_MODEL), "messages": messages, "tools": tools,
                       "tool_choice": "required", "parallel_tool_calls": False, "temperature": 0}).encode()
    for attempt in range(6):
        req = urllib.request.Request(url, body, {"Authorization": f"Bearer {key}", "Content-Type": "application/json",
                                                 "User-Agent": "tester/1.0"})
        try:
            with urllib.request.urlopen(req, timeout=90) as r:
                msg = json.load(r)["choices"][0]["message"]
            break
        except urllib.error.HTTPError as e:
            text = mask(e.read().decode(errors="replace"))
            if e.code == 429 or e.code >= 500:  # rate limit / overload: wait and re-ask (this is not a step retry)
                wait = float(e.headers.get("retry-after") or 2 ** attempt)
                say(f"  LLM {e.code}, waiting {wait:.0f}s")
                time.sleep(min(wait, 60))
                continue
            if e.code == 400 and "tool_use_failed" in text:  # the model produced a malformed tool call
                return {"error": "your reply was not a valid tool call; call exactly one tool with valid JSON args"}
            raise SystemExit(f"LLM error {e.code}: {text[:400]}")
        except urllib.error.URLError as e:
            say(f"  LLM connection error: {e.reason}; retrying")
            time.sleep(2 ** attempt)
    else:
        raise SystemExit("LLM kept failing (rate limit or network); stopped")
    calls = msg.get("tool_calls") or []
    if not calls:
        return {"error": "reply with exactly one tool call"}
    f = calls[0]["function"]
    try:
        args = json.loads(f.get("arguments") or "{}")
    except json.JSONDecodeError:
        return {"error": "tool arguments were not valid JSON"}
    return {"tool": f["name"], "args": args if isinstance(args, dict) else {}}


SYSTEM = """You are a careful human tester driving a real {platform} app. Test goal: {goal}

Each turn you see the current screen as a numbered element list. Call exactly ONE tool per turn.
- Element numbers change every turn: only use numbers from the latest list.
- Before done(passed=true), prove the goal with assert_text / assert_visible{tv_assert}. Pick text that only appears if the goal worked.
- If the goal cannot be reached, call done(passed=false, reason=...). Do not loop on the same failing action.
- Credentials: type {secrets} exactly as written (with the braces). Never invent credentials.
{tv}"""
TV_HINT = ("- This is a TV: there is no touch. Use focus(ref) to move to an element, then press(key='center') to open it. "
           "The element marked * is focused.")


def _prompt(platform: str, goal: str, history: list[str], obs: Observation) -> list[dict]:
    secrets = ", ".join("{{" + k + "}}" for k in sorted(os.environ) if k.startswith("TEST_")) or "(none set)"
    system = SYSTEM.format(platform=platform, goal=goal, secrets=secrets,
                           tv_assert=" / assert_focused / assert_playing" if platform == "androidtv" else "",
                           tv=TV_HINT if platform == "androidtv" else "")
    past = "\n".join(history[-20:]) or "(nothing yet)"
    return [{"role": "system", "content": mask(system)},
            {"role": "user", "content": mask(f"Steps so far:\n{past}\n\nCurrent screen:\n{obs.text()}")}]


# ---------- run / replay ----------

def _describe(action: dict, obs: Observation | None) -> str:
    args = dict(action.get("args") or {})
    el = obs.get(args.pop("ref")) if obs and isinstance(args.get("ref"), int) else None
    target = f' {el.kind} "{el.name}"' if el else ""
    rest = " ".join(f"{k}={v!r}" for k, v in args.items())
    return f"{action.get('tool')}{target} {rest}".strip()


def _new_run(name: str, mode: str) -> Path:
    rd = ROOT / "reports" / f"{time.strftime('%Y%m%d-%H%M%S')}-{mode}-{re.sub(r'[^A-Za-z0-9_-]', '_', name)}"
    (rd / "shots").mkdir(parents=True, exist_ok=True)
    return rd


def _observe(driver, rd: Path, n: int, screenshots: bool) -> Observation:
    obs = driver.observe(str(rd / "shots" / f"{n:03d}.png") if screenshots else None)
    if obs.screenshot:
        obs.screenshot = os.path.relpath(obs.screenshot, rd).replace("\\", "/")
    return obs


def verdict(steps: list[dict], done: dict | None, allow_errors: bool, stopped: str) -> dict:
    """Plain-code pass/fail. The LLM's done() is necessary but never sufficient."""
    for s in steps:
        if s["kind"] == "assert" and not s["ok"]:
            return {"passed": False, "reason": f"check failed: {s['action']}", "failed_step": s["n"],
                    "expected": s.get("expected") or s["action"], "actual": s["result"]}
        if s["kind"] == "replay" and not s["ok"]:
            return {"passed": False, "reason": f"replay stopped at step {s['n']}", "failed_step": s["n"],
                    "expected": s.get("expected") or s["action"], "actual": s["result"]}
        if s["fatal"] and not allow_errors:
            return {"passed": False, "reason": "app error during the run", "failed_step": s["n"],
                    "expected": "no crash, ANR, console error or 5xx", "actual": "; ".join(s["fatal"])}
    if stopped:
        return {"passed": False, "reason": stopped, "failed_step": steps[-1]["n"] if steps else 0,
                "expected": "stay inside the app under test", "actual": stopped}
    if done is None:
        return {"passed": False, "reason": "step budget used up before done()", "failed_step": steps[-1]["n"] if steps else 0,
                "expected": "done(passed=true)", "actual": "no done() call"}
    if not done.get("passed"):
        return {"passed": False, "reason": f"AI reports goal not reached: {done.get('reason')}", "failed_step": steps[-1]["n"],
                "expected": "goal reached", "actual": done.get("reason", "")}
    if not any(s["kind"] == "assert" for s in steps):
        return {"passed": False, "reason": "done(passed=true) without any assert: nothing was verified",
                "failed_step": steps[-1]["n"], "expected": "at least one passing assert", "actual": "none"}
    return {"passed": True, "reason": done.get("reason", "goal reached"), "failed_step": None, "expected": "", "actual": ""}


def _row(n, kind, action, obs, result, ok, expected=None) -> dict:
    row = {"n": n, "kind": kind, "action": action, "observation": obs.text() if obs else "", "result": result, "ok": ok,
           "screenshot": obs.screenshot if obs else "", "errors": obs.errors if obs else [],
           "fatal": obs.fatal if obs else [], "warnings": obs.warnings if obs else []}
    if expected:
        row["expected"] = expected
    return mask(row)


def run(driver, platform: str, goal: str, name: str, target: dict, max_steps: int | None = None,
        screenshots: bool = True, allow_destructive: bool = False, allow_errors: bool = False) -> dict:
    max_steps = max_steps or BUDGET[platform]
    rd = _new_run(name, "run")
    tools = tool_schemas(platform)
    steps, recorded, history = [], [], []
    done, stopped, calls, last = None, "", 0, None
    say(f"run {rd.name}: {goal}")
    try:
        for n in range(1, max_steps + 1):
            obs = _observe(driver, rd, n, screenshots)
            if platform == "androidtv" and (f := obs.focused()):  # TV: remember where focus is, so replay can spot drift
                loc = driver.resolve(f.ref)
                if n == 1:
                    recorded.append({"tool": "assert_focused", "locator": loc, "note": "focus at start"})
                elif last is not None:
                    last["expect_focus"] = loc
            if obs.stop:
                stopped = obs.stop
                steps.append(_row(n, "stop", "", obs, obs.stop, False))
                break
            action = decide(_prompt(platform, goal, history, obs), tools)
            calls += 1
            if "error" in action:
                why = action["error"]
                action = {"tool": "?", "args": {}}
            else:
                why = validate(action, platform, obs) or guard(action, obs, allow_destructive)
            desc = _describe(action, obs)
            if why:
                say(f"{n:>3}. {desc}  REJECTED: {why}")
                steps.append(_row(n, "rejected", desc, obs, f"rejected: {why}", False))
                history.append(f"{n}. {desc} -> REJECTED: {why}")
                continue
            tool, args = action["tool"], action["args"]
            if tool == "done":
                done = args
                say(f"{n:>3}. done passed={args['passed']}: {args['reason']}")
                steps.append(_row(n, "done", desc, obs, args["reason"], bool(args["passed"])))
                break
            is_assert = tool.startswith("assert")
            res = driver.check(action) if is_assert else driver.act(action)
            say(f"{n:>3}. {desc}  -> {'ok' if res.ok else 'FAIL'} {res.detail}")
            row = _row(n, "assert" if is_assert else "action", desc, obs, res.detail, res.ok)
            row["warnings"] = row["warnings"] + mask(res.warnings)
            if res.keys:
                row["result"] += f" (keys: {' '.join(res.keys)})"
            steps.append(row)
            history.append(f"{n}. {desc} -> {'ok' if res.ok else 'FAILED'}: {res.detail}"[:300])
            if res.ok:
                last = {"tool": tool, "args": {k: v for k, v in args.items() if k != "ref"}}
                if res.locator:
                    last["locator"] = res.locator
                if res.keys:
                    last["keys"] = res.keys
                recorded.append(last)
            if res.stop:
                stopped = res.stop
                break
            if is_assert and not res.ok:
                break  # a failed check fails the test; more steps would only blur the report
        if not stopped:  # catch errors caused by the last action
            obs = _observe(driver, rd, len(steps) + 1, screenshots)
            if platform == "androidtv" and last is not None and (f := obs.focused()):
                last["expect_focus"] = driver.resolve(f.ref)
            stopped = obs.stop
            steps.append(_row(len(steps) + 1, "final", "(final check)", obs, obs.stop or "", not obs.stop))
    except KeyboardInterrupt:
        stopped = "interrupted"
    v = verdict(steps, done, allow_errors, stopped)
    data = mask({"run_id": rd.name, "mode": "run", "platform": platform, "goal": goal, "name": name, "target": target,
                 "llm_calls": calls, **v, "steps": steps})
    if v["passed"]:
        test = mask({"name": name, "platform": platform, "target": target, "goal": goal,
                     "created": time.strftime("%Y-%m-%d %H:%M:%S"), "steps": recorded})
        path = ROOT / "tests" / f"{name}.json"
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps(test, indent=2), encoding="utf-8")
        data["saved_test"] = str(path)
    report.write(rd, data)
    say(f"{'PASS' if v['passed'] else 'FAIL'}: {v['reason']}\nreport: {rd / 'report.html'}")
    return data


def replay(driver, test: dict, screenshots: bool = True, allow_errors: bool = False) -> dict:
    """Re-run a recorded test step by step. No LLM. Stops at the first missing element or focus drift."""
    platform = test["platform"]
    rd = _new_run(test["name"], "replay")
    steps, stopped = [], ""
    say(f"replay {rd.name}: {len(test['steps'])} steps")
    try:
        for n, step in enumerate(test["steps"], 1):
            obs = _observe(driver, rd, n, screenshots)
            if obs.stop:
                stopped = obs.stop
                steps.append(_row(n, "stop", "", obs, obs.stop, False))
                break
            desc = step["tool"] + (f" {step['locator']}" if step.get("locator") else "") + \
                (f" {step['args']}" if step.get("args") else "") + (f" keys={step['keys']}" if step.get("keys") else "")
            res = driver.replay_step(step)
            expected = f"{step['note']}: {step['locator']}" if step.get("note") else ""
            if not res.ok and step.get("note"):
                res.detail = f"focus drift before step 1 - {res.detail}"
            if res.ok and step.get("expect_focus"):
                drift = driver.check({"tool": "assert_focused", "locator": step["expect_focus"]})
                if not drift.ok:
                    res = ActionResult(False, f"focus drift after this step: {drift.detail}")
                    expected = f"focus on {step['expect_focus']}"
            say(f"{n:>3}. {desc}  -> {'ok' if res.ok else 'FAIL'} {res.detail}")
            row = _row(n, "assert" if step["tool"].startswith("assert") else "replay", desc, obs, res.detail, res.ok, expected or desc)
            row["warnings"] = row["warnings"] + mask(res.warnings)
            steps.append(row)
            if not res.ok or res.stop:
                stopped = res.stop
                break
        if not stopped and all(s["ok"] for s in steps):
            obs = _observe(driver, rd, len(steps) + 1, screenshots)
            stopped = obs.stop
            steps.append(_row(len(steps) + 1, "final", "(final check)", obs, obs.stop or "", not obs.stop))
    except KeyboardInterrupt:
        stopped = "interrupted"
    v = verdict(steps, {"passed": True, "reason": "all recorded steps replayed"}, allow_errors, stopped)
    if v["passed"] and not any(s["kind"] in ("replay", "assert") for s in steps):
        v = {"passed": False, "reason": "test has no steps", "failed_step": None, "expected": "", "actual": ""}
    data = mask({"run_id": rd.name, "mode": "replay", "platform": platform, "goal": test.get("goal", ""),
                 "name": test["name"], "target": test["target"], "llm_calls": 0, **v, "steps": steps})
    report.write(rd, data)
    say(f"{'PASS' if v['passed'] else 'FAIL'}: {v['reason']}\nreport: {rd / 'report.html'}")
    return data
