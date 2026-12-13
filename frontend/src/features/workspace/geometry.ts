import type { Box, JourneyEdge, JourneyNode } from "../../api/types";

/** A box in screenshot pixels as percentages of the picture, so it stays on its element at any rendered size. */
export function boxStyle([x, y, w, h]: Box, naturalW: number, naturalH: number) {
  const pct = (v: number, of: number) => `${(100 * v) / of}%`;
  return { left: pct(x, naturalW), top: pct(y, naturalH), width: pct(w, naturalW), height: pct(h, naturalH) };
}

/** Steps from the start screen along the links; unreachable screens are absent. */
export function depths(edges: JourneyEdge[], start: string | null): Map<string, number> {
  const d = new Map<string, number>();
  if (!start) return d;
  d.set(start, 0);
  const queue = [start];
  while (queue.length) {
    const fp = queue.shift()!;
    for (const e of edges) if (e.from_fp === fp && !d.has(e.to_fp)) { d.set(e.to_fp, d.get(fp)! + 1); queue.push(e.to_fp); }
  }
  return d;
}

/** Navigation tree: each screen under the screen it is first reached from. Roots are the start and unreached screens. */
export function navTree(fps: string[], edges: JourneyEdge[], start: string | null) {
  const children = new Map<string, string[]>();
  const seen = new Set<string>();
  const roots: string[] = [];
  const known = new Set(fps);
  const walk = (root: string) => {
    seen.add(root);
    roots.push(root);
    const queue = [root];
    while (queue.length) {
      const fp = queue.shift()!;
      for (const e of edges) {
        if (e.from_fp !== fp || seen.has(e.to_fp) || !known.has(e.to_fp)) continue;
        seen.add(e.to_fp);
        children.set(fp, [...(children.get(fp) ?? []), e.to_fp]);
        queue.push(e.to_fp);
      }
    }
  };
  if (start && known.has(start)) walk(start);
  for (const fp of fps) if (!seen.has(fp)) walk(fp);
  return { roots, children };
}

export const NODE_W = 170, NODE_H = 52, COL_W = 230, ROW_H = 84;

/** Columns by level (no level: steps from the start; unreachable: one column after the rest), rows in order. */
export function layoutJourney(nodes: JourneyNode[], edges: JourneyEdge[], start: string | null) {
  const d = depths(edges, start);
  const known = nodes.map((n) => n.level ?? d.get(n.fingerprint));
  const cols = known.filter((c): c is number => c != null);
  const last = cols.length ? Math.max(...cols) : -1;
  const firstCol = cols.length ? Math.min(...cols) : 0;
  const rows = new Map<number, number>();
  const pos = new Map<string, { x: number; y: number }>();
  nodes.forEach((n, i) => {
    const col = (known[i] ?? last + 1) - firstCol;
    const row = rows.get(col) ?? 0;
    rows.set(col, row + 1);
    pos.set(n.fingerprint, { x: col * COL_W, y: row * ROW_H });
  });
  const width = Math.max(0, ...[...pos.values()].map((p) => p.x)) + NODE_W;
  const height = Math.max(0, ...[...pos.values()].map((p) => p.y)) + NODE_H;
  return { pos, width, height };
}
