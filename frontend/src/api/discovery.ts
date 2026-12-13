import { http } from "./http";
import type { AppMap } from "./types";

const base = (projectId: number, appId: number) => `/api/projects/${projectId}/apps/${appId}`;

export const discoveryApi = {
  map: (projectId: number, appId: number) => http.get<AppMap>(`${base(projectId, appId)}/map`),
  screenshotUrl: (projectId: number, appId: number, screenId: number) => `${base(projectId, appId)}/screens/${screenId}/screenshot`,
  forgetStep: (projectId: number, appId: number, stepId: number) => http.del(`${base(projectId, appId)}/learned/${stepId}`),
};
