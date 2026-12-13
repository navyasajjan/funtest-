import { describe, expect, it } from "vitest";

import { parseCaseForm, type CaseFormFields } from "./caseForm";

const good: CaseFormFields = {
  title: " Search finds lamps ",
  priority: "1",
  suites: "smoke, regression",
  steps: '[{"do":"goto","url":"https://shop.test/search"},{"do":"fill","target":{"css":"#q"},"value":"lamp"}]',
  expected: '{"text_contains":"Lamp"}',
};

describe("parseCaseForm", () => {
  it("builds the API body", () => {
    const r = parseCaseForm(good);
    expect(r.ok).toBe(true);
    if (r.ok) {
      expect(r.body.title).toBe("Search finds lamps");
      expect(r.body.suites).toEqual(["smoke", "regression"]);
      expect(r.body.priority).toBe(1);
      expect(r.body.steps).toHaveLength(2);
    }
  });

  it.each<[Partial<CaseFormFields>, keyof CaseFormFields]>([
    [{ title: "  " }, "title"],
    [{ priority: "0" }, "priority"],
    [{ priority: "" }, "priority"],
    [{ suites: " , " }, "suites"],
    [{ suites: "Smoke Tests" }, "suites"],
    [{ steps: "[{" }, "steps"],
    [{ steps: "[]" }, "steps"],
    [{ steps: '{"do":"goto"}' }, "steps"],
    [{ steps: '[{"do":"click","target":{"css":"#a"}}]' }, "steps"],
    [{ expected: "[]" }, "expected"],
    [{ expected: "null" }, "expected"],
  ])("refuses %o in %s", (change, field) => {
    const r = parseCaseForm({ ...good, ...change });
    expect(r.ok).toBe(false);
    if (!r.ok) expect(r.errors[field]).toBeTruthy();
  });

  it("an empty expected box means no extra expectations", () => {
    const r = parseCaseForm({ ...good, expected: "" });
    expect(r.ok && r.body.expected).toEqual({});
  });
});
