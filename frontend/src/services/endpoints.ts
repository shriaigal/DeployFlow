import { api } from "./api";
import type * as T from "../types";

const d = <R,>(p: Promise<{ data: R }>) => p.then((r) => r.data);
const qs = (o: Record<string, unknown>) => Object.fromEntries(Object.entries(o).filter(([, v]) => v !== undefined && v !== "" && v !== null));

export const authApi = {
  register: (b: { full_name: string; email: string; password: string; confirm_password: string }) => d<T.User>(api.post("/auth/register", b)),
  login: (b: { email: string; password: string }) => d<T.Tokens>(api.post("/auth/login", b)),
  logout: (refresh_token: string) => api.post("/auth/logout", { refresh_token }),
  me: () => d<T.User>(api.get("/auth/me")),
  updateMe: (full_name: string) => d<T.User>(api.put("/auth/me", { full_name })),
  changePassword: (b: { current_password: string; new_password: string }) => d<T.Tokens>(api.post("/auth/change-password", b)),
  forgot: (email: string) => d<{ message: string }>(api.post("/auth/forgot-password", { email })),
  reset: (b: { token: string; new_password: string; confirm_password: string }) => api.post("/auth/reset-password", b),
};

export interface ProjectInput { name: string; description?: string; environment: T.Environment; framework?: string }
export const projectsApi = {
  list: (p: { limit?: number; offset?: number } = {}) => d<T.Page<T.Project>>(api.get("/projects", { params: qs(p) })),
  get: (id: string) => d<T.Project>(api.get(`/projects/${id}`)),
  createGithub: (b: ProjectInput & { owner: string; repo: string; branch: string }) =>
    d<T.Project>(api.post("/projects", { name: b.name, description: b.description || null, environment: b.environment,
      framework: b.framework || null, source_type: "github", repository: { owner: b.owner, name: b.repo, branch: b.branch } })),
  uploadZip: (name: string, environment: T.Environment, file: File) => {
    const f = new FormData(); f.append("project_name", name); f.append("environment", environment); f.append("file", file);
    return d<{ project_id: string; status: string; analysis: T.Analysis }>(api.post("/uploads/zip", f, { timeout: 120000 }));
  },
  update: (id: string, b: Partial<{ name: string; description: string; environment: T.Environment; framework: string }>) => d<T.Project>(api.put(`/projects/${id}`, b)),
  remove: (id: string) => api.delete(`/projects/${id}`),
  env: (id: string) => d<T.EnvList>(api.get(`/projects/${id}/env`)),
  setEnv: (id: string, name: string, value: string) => api.put(`/projects/${id}/env`, { name, value }),
  deleteEnv: (id: string, name: string) => api.delete(`/projects/${id}/env/${encodeURIComponent(name)}`),
};

export const deploymentsApi = {
  list: (p: { project_id?: string; limit?: number; offset?: number } = {}) => d<T.Page<T.Deployment>>(api.get("/deployments", { params: qs(p) })),
  get: (id: string) => d<T.Deployment>(api.get(`/deployments/${id}`)),
  create: (project_id: string) => d<T.Deployment>(api.post("/deployments", { project_id })),
  logs: (id: string) => d<T.DeploymentLog[]>(api.get(`/deployments/${id}/logs`)),
  rollback: (id: string) => d<unknown>(api.post(`/deployments/${id}/rollback`)),
};

export const dashboardApi = { summary: () => d<T.DashboardSummary>(api.get("/dashboard/summary")) };

export const monitoringApi = {
  overview: () => d<T.MonitoringOverview>(api.get("/monitoring/overview")),
  health: (id: string, hours: number) => d<T.HealthDetail>(api.get(`/monitoring/projects/${id}/health`, { params: { hours } })),
  metrics: (id: string, hours: number) => d<T.MetricSeries>(api.get(`/monitoring/projects/${id}/metrics`, { params: { hours } })),
  endpoints: (id: string) => d<T.ApiEndpoint[]>(api.get(`/monitoring/projects/${id}/endpoints`)),
  addEndpoint: (id: string, b: { method: string; path: string; interval_seconds: number; enabled: boolean }) => d<T.ApiEndpoint>(api.post(`/monitoring/projects/${id}/endpoints`, b)),
  editEndpoint: (id: string, eid: string, b: { method: string; path: string; interval_seconds: number; enabled: boolean }) => d<T.ApiEndpoint>(api.put(`/monitoring/projects/${id}/endpoints/${eid}`, b)),
  deleteEndpoint: (id: string, eid: string) => api.delete(`/monitoring/projects/${id}/endpoints/${eid}`),
  checks: (id: string, eid: string, hours: number) => d<T.EndpointChecks>(api.get(`/monitoring/projects/${id}/endpoints/${eid}/checks`, { params: { hours } })),
};

export const logsApi = {
  list: (p: { source?: string; level?: string; q?: string; project_id?: string; limit?: number; offset?: number }) => d<T.Page<T.LogLine>>(api.get("/logs", { params: qs(p) })),
  system: (p: { limit?: number; offset?: number }) => d<T.Page<T.AuditEntry>>(api.get("/logs/system", { params: qs(p) })),
};
export const securityApi = {
  list: (p: { project_id?: string; limit?: number; offset?: number }) => d<T.Page<T.SecurityReport>>(api.get("/security/reports", { params: qs(p) })),
  get: (id: string) => d<T.SecurityReport>(api.get(`/security/reports/${id}`)),
};
export const notificationsApi = {
  list: (p: { unread_only?: boolean; limit?: number; offset?: number } = {}) => d<T.Page<T.Notification>>(api.get("/notifications", { params: qs(p) })),
  markRead: (id: string) => d<T.Notification>(api.patch(`/notifications/${id}/read`)),
};
export const settingsApi = {
  prefs: () => d<T.NotificationPrefs>(api.get("/settings/notifications")),
  savePrefs: (b: T.NotificationPrefs) => d<T.NotificationPrefs>(api.put("/settings/notifications", b)),
  github: () => d<T.GithubStatus>(api.get("/github/status")),
};
