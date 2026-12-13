import { http } from "./http";
import type { LoginInfo, LoginSave } from "./types";

const base = (projectId: number, envId: number) => `/api/projects/${projectId}/apps/environments/${envId}/login`;

export const loginsApi = {
  get: (projectId: number, envId: number) => http.get<LoginInfo | null>(base(projectId, envId)),
  save: (projectId: number, envId: number, body: LoginSave) => http.put<LoginInfo>(base(projectId, envId), body),
  remove: (projectId: number, envId: number) => http.del(base(projectId, envId)),
  /** The one-time code goes straight to the waiting run; it is never stored. */
  sendCode: (projectId: number, runId: number, code: string) => http.post<{ sent: boolean }>(`/api/projects/${projectId}/runs/${runId}/otp`, { code }),
};
