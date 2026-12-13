import { describe, expect, it } from "vitest";

import type { JourneyEdge, JourneyNode } from "../../api/types";
import { query } from "../../api/workspace";
import { boxStyle, COL_W, layoutJourney, navTree, ROW_H } from "./geometry";
import { preset, PRESETS, runCases } from "./presets";

const node = (fp: string, level: number | null = null): JourneyNode =>
  ({ id: 0, fingerprint: fp, template: fp, title: fp, feature: "", level, has_screenshot: false });
const edge = (from_fp: string, to_fp: string): JourneyEdge => ({ from_fp, to_fp, element: "x", last_action_id: null });

describe("boxStyle", () => {
  it("turns screenshot pixels into percentages of the picture", () => {
    expect(boxStyle([100, 50, 200, 25], 1000, 500)).toEqual({ left: "10%", top: "10%", width: "20%", height: "5%" });
  });
});

describe("layoutJourney", () => {
  it("puts screens in columns by level, else by steps from the start, unreachable last", () => {
    const nodes = [node("a"), node("b"), node("c"), node("d", 3), node("z")];
    const { pos } = layoutJourney(nodes, [edge("a", "b"), edge("a", "c"), edge("b", "d")], "a");
    expect(pos.get("a")).toEqual({ x: 0, y: 0 });
    expect(pos.get("b")).toEqual({ x: COL_W, y: 0 });
    expect(pos.get("c")).toEqual({ x: COL_W, y: ROW_H });
    expect(pos.get("d")).toEqual({ x: 3 * COL_W, y: 0 });
    expect(pos.get("z")).toEqual({ x: 4 * COL_W, y: 0 });
  });
});

describe("navTree", () => {
  it("hangs each screen under the first screen that reaches it; cycles do not repeat", () => {
    const t = navTree(["a", "b", "c", "z"], [edge("a", "b"), edge("b", "a"), edge("b", "c"), edge("a", "c")], "a");
    expect(t.roots).toEqual(["a", "z"]);
    expect(t.children.get("a")).toEqual(["b", "c"]);
    expect(t.children.get("b")).toBeUndefined();
  });
});

describe("presets", () => {
  it("match the rerun table", () => {
    expect(preset("audio")).toMatchObject({ kind: "execute", params: { kinds: ["media"], checks: ["audio"] } });
    expect(preset("level4")).toMatchObject({ kind: "levels", params: { levels: [4] } });
    expect(runCases([7]).params).toEqual({ case_ids: [7] });
    expect(new Set(PRESETS.map((p) => p.key)).size).toBe(PRESETS.length);
  });
});

describe("query", () => {
  it("leaves out empty filters", () => {
    expect(query({ status: "failed", kind: "", q: undefined, before_id: 12 })).toBe("?status=failed&before_id=12");
    expect(query({})).toBe("");
  });
});
