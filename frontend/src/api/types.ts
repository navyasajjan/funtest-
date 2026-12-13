/** Mirrors the backend schemas (app/projects/schemas.py, app/runs/schemas.py). */

export type AiMode = "off" | "text" | "screens";
export type SafetyMode = "read_only" | "full";

export interface ProjectSettings {
  ai_mode: AiMode;
  safety_mode: SafetyMode;
  never_click: string[];
  max_pages: number;
  max_minutes: number;
  retention_days: number;
  ai_budget_usd: number;
}

export interface Project {
  id: number;
  name: string;
  slug: string;
  description: string;
  settings: ProjectSettings;
  created_at: string;
  updated_at: string;
}

export interface ProjectCreate {
  name: string;
  slug: string;
  description?: string;
}

export type RunState = "queued" | "running" | "waiting_otp" | "done" | "aborted" | "error";
export const END_STATES: readonly RunState[] = ["done", "aborted", "error"];

export interface Run {
  id: number;
  project_id: number;
  kind: string;
  environment_id: number | null;
  state: RunState;
  params: Record<string, unknown>;
  progress_done: number;
  progress_total: number;
  abort_requested: boolean;
  paused: boolean;
  error: string | null;
  created_at: string;
  claimed_at: string | null;
  ended_at: string | null;
}

export interface StatePayload { state: RunState; done: number; total: number; error: string | null; paused?: boolean }
/** One recorded action, as the run's `action` event announces it. */
export interface ActionPayload { id: number; seq: number; kind: string; phase: string; element: { name?: string } | null; status: string; reason: string; has_after: boolean }
export interface LogPayload { lines: string[] }

export type RunEvent =
  | { id: number; type: "state"; payload: StatePayload; at: string }
  | { id: number; type: "log"; payload: LogPayload; at: string }
  | { id: number; type: string; payload: Record<string, unknown>; at: string };

export interface Environment {
  id: number;
  app_id: number;
  name: string;
  base_url: string;
  mode: "read_only" | "full";
  approved: boolean;
  approved_note: string | null;
  created_at: string;
  package?: string | null;
  apk_size?: number | null;
}

export interface App {
  id: number;
  project_id: number;
  kind: "web" | "android";
  name: string;
  description: string;
  created_at: string;
  environments: Environment[];
}

export type ResultStatus = "PASS" | "FAIL" | "BLOCKED" | "INCONCLUSIVE";
export type Severity = "critical" | "major" | "minor";
export const RESULT_STATUSES: readonly ResultStatus[] = ["PASS", "FAIL", "BLOCKED", "INCONCLUSIVE"];

export type CaseStatus = "new" | "active" | "changed" | "obsolete" | "quarantined" | "disabled";

export interface TestCase {
  id: number;
  key: string;
  title: string;
  kind: string;
  status: CaseStatus;
  priority: number;
  source: "rule" | "template" | "ai" | "user";
  suites: string[];
  steps: Record<string, unknown>[];
  expected: Record<string, unknown>;
  blocked_reason: string | null;
  last_status: ResultStatus | null;
  last_run_id: number | null;
  level: number;
}

export interface Evidence { id: number; step_n: number | null; type: "screenshot" | "video" | "trace" | "console" | "network" }

export interface Result {
  id: number;
  key: string;
  title: string;
  kind: string;
  status: ResultStatus;
  severity: Severity | null;
  actual: string;
  reason: string;
  duration_ms: number;
  evidence: Evidence[];
  change?: "new_test" | "new_failure" | "still_failing" | "fixed" | "";
  level?: number | null;
}

export interface RunResults { summary: Record<ResultStatus, number>; results: Result[] }

export interface ResultPayload { result_id: number; case_id: number; key: string; title: string; status: ResultStatus; severity: Severity | null; reason: string; level?: number | null }

/** One level of a level run (run_levels): what it found, what it skipped as duplicates, and how its tests went. */
export type LevelState = "queued" | "running" | "done" | "aborted" | "error";
export interface LevelDuplicate { kind: string; what: string; same_as: string; why: string; level: number }
export interface LevelStats {
  screens?: { level: number; title: string; template: string; screenshot: string | null }[];
  screens_found?: number;
  elements?: Record<string, number>;
  tests?: number;
  not_runnable?: number;
  duplicates?: LevelDuplicate[];
  skipped_duplicates?: number;
  counts?: Partial<Record<ResultStatus, number>>;
  untested?: number;
}
export interface LevelPayload { level: number; name: string; state: LevelState; stats: LevelStats }
export interface RunLevel extends LevelPayload {
  started_at: string | null;
  ended_at: string | null;
  results: Record<"all" | "navigation" | "functional", Partial<Record<ResultStatus, number>>>;
}

export interface ModelDiff {
  from_version: number | null;
  screens_added: string[];
  screens_gone: string[];
  cases?: { new: number; changed: number; active: number; obsolete: number; missing_once: number };
}

export interface AppModel {
  version: number;
  features: string[];
  stats: { visited: number; screen_types: number; skipped_same_type: number; stopped_by: string; seconds: number };
  diff: ModelDiff;
  created_at: string;
  screens: { id: number; template: string; title: string; samples: number; facts: { status: number } }[];
}

export interface CaseEdit {
  title?: string;
  status?: "active" | "disabled";
  priority?: number;
  suites?: string[];
  steps?: Record<string, unknown>[];
  expected?: Record<string, unknown>;
}

export type OtpMethod = "none" | "manual" | "totp";

export interface LoginInfo {
  login_url: string;
  username: string;
  otp_method: OtpMethod;
  password_set: boolean;
  before_clicks: string[];
  session_saved_at: string | null;
  updated_at: string;
}

export interface LoginSave {
  login_url: string; username: string; password?: string; otp_method: OtpMethod; otp_secret?: string; before_clicks: string[];
}

export interface HelpChoice { id: string; name: string }
export interface HelpPayload { prompt: string; choices: HelpChoice[]; has_screen: boolean; wait_s: number }

export interface MapScreen {
  id: number; fingerprint: string; template: string; title: string; feature: string; has_screenshot: boolean; elements: number;
}
export interface MapLink { from_fp: string; element: string; to_fp: string }
export interface LearnedStep {
  id: number; purpose: "start" | "login"; screen_title: string; action: "tap" | "arrived"; element_name: string;
  source: "rule" | "ai" | "person"; uses: number; last_used_at: string;
}
export interface AppMap {
  version: number | null; screens: MapScreen[]; links: MapLink[]; unlinked: string[]; steps: LearnedStep[];
}

/* ── App workspace (backend app/discovery/router.py) ─────────────────────────── */

export type ElementStatus = "identified" | "interacted" | "navigation_verified" | "functionally_verified" | "failed" | "blocked" | "not_found";
/** [x, y, w, h] in screenshot pixels. */
export type Box = [number, number, number, number];

export interface Overview {
  model: { version: number; created_at: string; stats: Record<string, unknown> } | null;
  screens: number;
  elements: number;
  features: string[];
  journeys: number;
  elements_by_status: Partial<Record<ElementStatus, number>>;
  cases: Partial<Record<CaseStatus, number>>;
  results: Partial<Record<ResultStatus, number>>;
  by_level: { level: number; cases: number; tested: number; passed: number; failed: number }[];
  actions: number;
  recent_ai: { id: number; at: string; kind: string; element: string | null; reason: string; status: ElementStatus }[];
  last_run: { id: number; kind: string; state: RunState; created_at: string; ended_at: string | null } | null;
}

export interface ScreenRow {
  id: number; fingerprint: string; url: string; template: string; title: string; feature: string; samples: number;
  level: number | null; understanding: Record<string, unknown> | null; has_screenshot: boolean; elements: number;
}

export interface ElementRow {
  id: number; kind: string; name: string; locator: unknown; data: { box?: Box } & Record<string, unknown>;
  screen_id: number; screen_title: string; template: string; fingerprint: string; screen_level: number | null;
  status: ElementStatus; last_action_id: number | null; last_action_at: string | null; actions: number;
}

export interface ActionRow {
  id: number; run_id: number | null; seq: number; at: string;
  phase: "discover" | "test" | "explore" | "replay"; connector: "playwright" | "adb";
  kind: "open" | "tap" | "type" | "key" | "scroll" | "back" | "launch";
  case_id: number | null; case_title?: string | null; result_id: number | null;
  from_screen: string | null; to_screen: string | null; url: string | null;
  element: { name?: string; role?: string; locator?: unknown; bounds?: Box; properties?: Record<string, unknown> } | null;
  level: number | null; chosen_by: "test" | "rule" | "ai" | "person" | "replay"; reason: string; status: ElementStatus;
  verdict: unknown; understanding: unknown; duration_ms: number | null; has_before: boolean; has_after: boolean;
}

export interface ScreenDetail extends Omit<ScreenRow, "level" | "elements"> {
  facts: Record<string, unknown>;
  elements: ElementRow[];
  actions: ActionRow[];
  links_out: { element: string; to_fp: string }[];
}

export interface JourneyNode { id: number; fingerprint: string; template: string; title: string; feature: string; level: number | null; has_screenshot: boolean }
export interface JourneyEdge { from_fp: string; element: string; to_fp: string; last_action_id: number | null }
export interface Journeys { nodes: JourneyNode[]; edges: JourneyEdge[]; start: string | null }

export interface EvidenceRow {
  id: number; type: Evidence["type"]; step_n: number | null; result_id: number; run_id: number; status: ResultStatus;
  case_id: number; title: string; case_kind: string; created_at: string;
}
