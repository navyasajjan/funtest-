import type { App } from "../../api/types";

/** One-click reruns (EXPLORER_PLAN §6). Each becomes POST /runs {kind, params, environment_id}. */
export interface Preset { key: string; label: string; hint: string; kind: string; params: Record<string, unknown> }

export const PRESETS: Preset[] = [
  { key: "buttons", label: "All buttons", hint: "Every button and list item", kind: "execute", params: { kinds: ["button", "card"] } },
  { key: "navigation", label: "All navigation", hint: "Pages, links, menus and tabs", kind: "execute", params: { kinds: ["page", "link", "nav", "tab", "launch"] } },
  { key: "videos", label: "All videos", hint: "Every video check", kind: "execute", params: { kinds: ["media"] } },
  { key: "audio", label: "Audio only", hint: "Sound and audio language on every video", kind: "execute", params: { kinds: ["media"], checks: ["audio"] } },
  { key: "subtitles", label: "Subtitles only", hint: "Subtitles on every video", kind: "execute", params: { kinds: ["media"], checks: ["subtitles"] } },
  { key: "search", label: "Search", hint: "Every search box", kind: "execute", params: { kinds: ["search"] } },
  { key: "login", label: "Login", hint: "A fresh login, ignoring the saved session", kind: "login", params: {} },
  { key: "failed", label: "Failed last time", hint: "Only what failed or was unclear last time", kind: "execute", params: { failed_only: true } },
  ...[1, 2, 3, 4].map((n) => ({ key: `level${n}`, label: `Level ${n}`, hint: "Explore and test this level", kind: "levels", params: { levels: [n] } })),
  { key: "regression", label: "Full regression", hint: "Every test, without exploring first", kind: "execute", params: { suite: "regression" } },
  { key: "explore", label: "AI explore", hint: "Let the AI look around and try things", kind: "explore", params: {} },
  { key: "replay", label: "Replay last exploration", hint: "Press the same things again, in the same order", kind: "replay", params: {} },
];

export const preset = (key: string) => PRESETS.find((p) => p.key === key)!;

/** Run the test cases picked (one: "Rerun this"). */
export const runCases = (ids: number[]): Preset => ({ key: "cases", label: "Rerun this", hint: "", kind: "execute", params: { case_ids: ids } });

/** Runs go to the app's first environment that has permission recorded. */
export const runnableEnv = (app: App) => app.environments.find((e) => e.approved);
