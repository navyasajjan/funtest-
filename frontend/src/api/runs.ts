import { http } from "./http";
import type { Run, RunEvent } from "./types";

const base = (projectId: number) => `/api/projects/${projectId}/runs`;

export const runsApi = {
  list: (projectId: number) => http.get<Run[]>(base(projectId)),
  get: (projectId: number, runId: number) => http.get<Run>(`${base(projectId)}/${runId}`),
  start: (projectId: number, kind: string, params: Record<string, unknown> = {}, environmentId?: number) =>
    http.post<Run>(base(projectId), { kind, params, environment_id: environmentId }),
  abort: (projectId: number, runId: number) => http.post<Run>(`${base(projectId)}/${runId}/abort`),
  pause: (projectId: number, runId: number) => http.post<Run>(`${base(projectId)}/${runId}/pause`),
  resume: (projectId: number, runId: number) => http.post<Run>(`${base(projectId)}/${runId}/resume`),
  help: (projectId: number, runId: number, answer: string) => http.post<{ sent: boolean }>(`${base(projectId)}/${runId}/help`, { answer }),
  helpScreenUrl: (projectId: number, runId: number) => `${base(projectId)}/${runId}/help/screen`,
  events: (projectId: number, runId: number, since: number) =>
    http.get<RunEvent[]>(`${base(projectId)}/${runId}/events?since=${since}`),
};

export const runSocketUrl = (projectId: number, runId: number, since: number) => {
  const proto = window.location.protocol === "https:" ? "wss" : "ws";
  return `${proto}://${window.location.host}/ws/projects/${projectId}/runs/${runId}?since=${since}`;
};
