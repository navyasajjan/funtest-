import { http } from "./http";
import type { RunLevel, RunResults } from "./types";

export const resultsApi = {
  forRun: (projectId: number, runId: number) => http.get<RunResults>(`/api/projects/${projectId}/runs/${runId}/results`),
  levels: (projectId: number, runId: number) => http.get<RunLevel[]>(`/api/projects/${projectId}/runs/${runId}/levels`),
  reportUrl: (projectId: number, runId: number) => `/api/projects/${projectId}/runs/${runId}/report`,
  evidenceUrl: (projectId: number, evidenceId: number) => `/api/projects/${projectId}/evidence/${evidenceId}`,
};
