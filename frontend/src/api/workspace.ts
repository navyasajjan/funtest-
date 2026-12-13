import { http } from "./http";
import type { ActionRow, ElementRow, EvidenceRow, Journeys, Overview, ScreenDetail, ScreenRow } from "./types";

const base = (projectId: number, appId: number) => `/api/projects/${projectId}/apps/${appId}`;

/** "?a=1&b=x" from the filters that are set; empty values are left out. */
export function query(params: Record<string, string | number | null | undefined>): string {
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== null && v !== "") q.set(k, String(v));
  const s = q.toString();
  return s ? `?${s}` : "";
}

export interface ElementFilter { screen_id?: number; status?: string; kind?: string; q?: string; limit?: number }
export interface ActionFilter { run_id?: number; case_id?: number; status?: string; phase?: string; screen?: string; q?: string; before_id?: number; limit?: number }

export const workspaceApi = {
  overview: (p: number, a: number) => http.get<Overview>(`${base(p, a)}/overview`),
  screens: (p: number, a: number) => http.get<ScreenRow[]>(`${base(p, a)}/screens`),
  screen: (p: number, a: number, id: number) => http.get<ScreenDetail>(`${base(p, a)}/screens/${id}`),
  elements: (p: number, a: number, f: ElementFilter = {}) => http.get<ElementRow[]>(`${base(p, a)}/elements${query({ ...f })}`),
  actions: (p: number, a: number, f: ActionFilter = {}) => http.get<ActionRow[]>(`${base(p, a)}/actions${query({ ...f })}`),
  action: (p: number, a: number, id: number) => http.get<ActionRow>(`${base(p, a)}/actions/${id}`),
  actionPictureUrl: (p: number, a: number, id: number, which: "before" | "after") => `${base(p, a)}/actions/${id}/${which}`,
  journeys: (p: number, a: number) => http.get<Journeys>(`${base(p, a)}/journeys`),
  evidence: (p: number, a: number, f: { run_id?: number; type?: string } = {}) => http.get<EvidenceRow[]>(`${base(p, a)}/evidence${query(f)}`),
  reportUrl: (p: number, a: number, which: "discovery" | "functional", ext: "html" | "pdf" | "json" | "csv", runId?: number) =>
    `${base(p, a)}/reports/${which}.${ext}${query({ run_id: runId })}`,
};
