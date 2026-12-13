/** One place for the words and tones of every status, so the whole app says the same thing. */
import type { CaseStatus, ElementStatus, LevelState, ResultStatus, RunState } from "../../api/types";
import type { Tone } from "../../components/ui/Pill";

export const RESULT: Record<ResultStatus, { label: string; tone: Tone; hint: string }> = {
  PASS: { label: "Passed", tone: "pass", hint: "It worked as expected." },
  FAIL: { label: "Failed", tone: "fail", hint: "Something is broken." },
  BLOCKED: { label: "Blocked", tone: "warn", hint: "Not run, on purpose: a safety rule or the time limit." },
  INCONCLUSIVE: { label: "Inconclusive", tone: "idle", hint: "We could not tell: the page changed, or the test is flaky." },
};

export const RUN: Record<RunState, { label: string; tone: Tone; live?: boolean }> = {
  queued: { label: "Waiting", tone: "idle", live: true },
  running: { label: "Running", tone: "info", live: true },
  waiting_otp: { label: "Needs you", tone: "warn", live: true },
  done: { label: "Finished", tone: "pass" },
  aborted: { label: "Stopped", tone: "warn" },
  error: { label: "Didn't finish", tone: "fail" },
};

export const CASE: Record<CaseStatus, { label: string; tone: Tone; hint: string }> = {
  new: { label: "New", tone: "info", hint: "Found in the latest exploration." },
  active: { label: "Active", tone: "idle", hint: "Seen again, unchanged." },
  changed: { label: "Updated", tone: "warn", hint: "The page changed, so its steps were updated." },
  quarantined: { label: "Flaky", tone: "warn", hint: "Keeps flipping between passed and failed; its failures are not counted." },
  disabled: { label: "Off", tone: "idle", hint: "Switched off by you." },
  obsolete: { label: "Retired", tone: "idle", hint: "No longer on the site. Kept for history." },
};

/** What an element (or one action on it) has proved so far. */
export const ELEMENT: Record<ElementStatus, { label: string; tone: Tone; hint: string }> = {
  identified: { label: "Found", tone: "idle", hint: "Found on the screen, not tried yet." },
  interacted: { label: "Pressed", tone: "info", hint: "Pressed, but what it did is not checked yet." },
  navigation_verified: { label: "Opens the right screen", tone: "pass", hint: "Pressing it led where it should." },
  functionally_verified: { label: "Works", tone: "pass", hint: "Pressed and checked: it does what it should." },
  failed: { label: "Failed", tone: "fail", hint: "Pressing it did not do what it should." },
  blocked: { label: "Blocked", tone: "warn", hint: "Not pressed, on purpose: a safety rule." },
  not_found: { label: "Gone", tone: "warn", hint: "Was not on the screen when we looked again." },
};

export const KIND: Record<string, string> = {
  page: "Page opens", media: "Video plays", launch: "App opens", card: "List item", input: "Text box", ai: "Suggested by AI", link: "Link", tab: "Tab", button: "Button", search: "Search", custom: "Written by you",
};

export const RUN_KIND: Record<string, string> = {
  full: "Explore and test", discover: "Explore", execute: "Test run", ping: "Health check", login: "Log in", levels: "Level run", explore: "AI explore", replay: "Replay exploration",
};

/** Mirrors backend app/engine/levels.py. */
export const LEVEL: Record<number, string> = { 1: "Main navigation", 2: "Menus, settings and categories", 3: "Content", 4: "Deep features" };
export const SELECTABLE_LEVELS = [1, 2, 3] as const;

export const LEVEL_STATE: Record<LevelState, { label: string; tone: Tone }> = {
  queued: { label: "Waiting", tone: "idle" }, running: { label: "Running", tone: "info" }, done: { label: "Finished", tone: "pass" },
  aborted: { label: "Stopped", tone: "warn" }, error: { label: "Didn't finish", tone: "fail" },
};

/** "Level 1 · Level 3" for a run's params. */
export const levelsLabel = (levels: unknown) =>
  Array.isArray(levels) ? (levels.length === SELECTABLE_LEVELS.length ? "all levels" : levels.map((n) => `Level ${n}`).join(" · ")) : "";
