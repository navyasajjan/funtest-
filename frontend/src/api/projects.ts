import { http } from "./http";
import type { Project, ProjectCreate, ProjectSettings } from "./types";

const BASE = "/api/projects";

export const projectsApi = {
  list: () => http.get<Project[]>(BASE),
  get: (id: number) => http.get<Project>(`${BASE}/${id}`),
  create: (body: ProjectCreate) => http.post<Project>(BASE, body),
  update: (id: number, body: Partial<Pick<Project, "name" | "description">> & { settings?: ProjectSettings }) =>
    http.patch<Project>(`${BASE}/${id}`, body),
  remove: (id: number) => http.del(`${BASE}/${id}`),
};
