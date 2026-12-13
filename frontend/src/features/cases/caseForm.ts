/** Turns the case editor's text fields into an API body, or says what is wrong. The server validates again. */
import type { CaseEdit } from "../../api/types";

export interface CaseFormFields {
  title: string;
  priority: string;
  suites: string;
  steps: string;
  expected: string;
}

export type ParseResult = { ok: true; body: CaseEdit & { title: string; steps: Record<string, unknown>[] } } | { ok: false; errors: Partial<Record<keyof CaseFormFields, string>> };

const SUITE = /^[a-z0-9][a-z0-9-]{0,29}$/;

function json(text: string): { value?: unknown; error?: string } {
  try { return { value: JSON.parse(text) }; } catch (e) { return { error: `Not valid JSON: ${(e as Error).message}` }; }
}

export function parseCaseForm(f: CaseFormFields): ParseResult {
  const errors: Partial<Record<keyof CaseFormFields, string>> = {};
  const title = f.title.trim();
  if (!title) errors.title = "Give the case a title.";

  const priority = Number(f.priority);
  if (![1, 2, 3].includes(priority)) errors.priority = "1 (high), 2 or 3 (low).";

  const suites = f.suites.split(",").map((s) => s.trim()).filter(Boolean);
  if (!suites.length) errors.suites = "At least one suite, e.g. regression.";
  else if (suites.some((s) => !SUITE.test(s))) errors.suites = "Lowercase letters, numbers and dashes.";

  const steps = json(f.steps);
  if (steps.error) errors.steps = steps.error;
  else if (!Array.isArray(steps.value) || steps.value.length === 0) errors.steps = "A list of steps, e.g. [{\"do\": \"goto\", \"url\": \"…\"}].";
  else if ((steps.value[0] as { do?: string })?.do !== "goto") errors.steps = "The first step must open a page: {\"do\": \"goto\", \"url\": \"…\"}.";

  const expected = json(f.expected || "{}");
  if (expected.error) errors.expected = expected.error;
  else if (typeof expected.value !== "object" || expected.value === null || Array.isArray(expected.value)) errors.expected = "An object, e.g. {\"dom_changes\": true}.";

  if (Object.keys(errors).length) return { ok: false, errors };
  return {
    ok: true,
    body: { title, priority, suites, steps: steps.value as Record<string, unknown>[], expected: expected.value as Record<string, unknown> },
  };
}
