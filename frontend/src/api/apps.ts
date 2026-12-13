import { http } from "./http";
import type { App, AppModel, CaseEdit, Environment, TestCase } from "./types";

const base = (projectId: number) => `/api/projects/${projectId}/apps`;

export interface NewWebApp { name: string; description?: string; environment: { name?: string; base_url: string } }

export const appsApi = {
  list: (projectId: number) => http.get<App[]>(base(projectId)),
  get: (projectId: number, appId: number) => http.get<App>(`${base(projectId)}/${appId}`),
  create: (projectId: number, body: NewWebApp) => http.post<App>(base(projectId), { kind: "web", ...body }),
  remove: (projectId: number, appId: number) => http.del(`${base(projectId)}/${appId}`),
  approve: (projectId: number, envId: number, note: string) =>
    http.post<Environment>(`${base(projectId)}/environments/${envId}/approve`, { note }),
  cases: (projectId: number, appId: number) => http.get<TestCase[]>(`${base(projectId)}/${appId}/cases`),
  createCase: (projectId: number, appId: number, body: Required<Pick<CaseEdit, "title" | "steps">> & CaseEdit) =>
    http.post<TestCase>(`${base(projectId)}/${appId}/cases`, body),
  updateCase: (projectId: number, appId: number, caseId: number, body: CaseEdit) =>
    http.patch<TestCase>(`${base(projectId)}/${appId}/cases/${caseId}`, body),
  model: (projectId: number, appId: number) => http.get<AppModel>(`${base(projectId)}/${appId}/model`),
};
