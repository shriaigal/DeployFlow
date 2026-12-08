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
  target: (id: string) => d<T.MonitoringTarget>(api.get(`/monitoring/projects/${id}/target`)),
  setTarget: (id: string, public_url: string) => d<T.MonitoringTarget>(api.put(`/monitoring/projects/${id}/target`, { public_url })),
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

export const workspaceApi = {
  projects: () => d<T.WorkspaceProject[]>(api.get("/workspace/projects")),
  tree: (projectId: string, maxDepth = 6) =>
    d<{ project_id: string; project_name: string; workspace_root: string; tree: T.FileNode }>(
      api.get(`/workspace/${projectId}/tree`, { params: { max_depth: maxDepth } })
    ),
  file: (projectId: string, path: string) =>
    d<T.FileContent>(api.get(`/workspace/${projectId}/file`, { params: { path } })),
  saveFile: (
    projectId: string,
    b: { path: string; content: string; last_known_mtime?: number | null; force?: boolean }
  ) => d<T.SaveFileResult>(api.put(`/workspace/${projectId}/file`, b)),
  createFile: (projectId: string, b: { path: string; content?: string }) =>
    d<{ success: boolean; path: string; name: string }>(api.post(`/workspace/${projectId}/file`, b)),
  createDirectory: (projectId: string, b: { path: string }) =>
    d<{ success: boolean; path: string; name: string }>(api.post(`/workspace/${projectId}/directory`, b)),
  rename: (projectId: string, b: { old_path: string; new_path: string }) =>
    d<{ success: boolean; old_path: string; new_path: string }>(api.post(`/workspace/${projectId}/rename`, b)),
  deleteItem: (projectId: string, path: string) =>
    d<{ success: boolean; path: string }>(api.delete(`/workspace/${projectId}/item`, { params: { path } })),
  search: (projectId: string, q: string, type: "name" | "content" | "all" = "all") =>
    d<{ query: string; total: number; results: T.SearchResult[] }>(
      api.get(`/workspace/${projectId}/search`, { params: { q, type } })
    ),
};

export const terminalApi = {
  createSession: (projectId: string) =>
    d<T.TerminalSessionInfo>(api.post("/terminal/sessions", { project_id: projectId })),
  listSessions: (projectId?: string) =>
    d<T.TerminalSessionInfo[]>(api.get("/terminal/sessions", { params: qs({ project_id: projectId }) })),
  getSession: (sessionId: string) =>
    d<T.TerminalSessionInfo>(api.get(`/terminal/sessions/${sessionId}`)),
  resize: (sessionId: string, cols: number, rows: number) =>
    d<{ status: string }>(api.post(`/terminal/sessions/${sessionId}/resize`, { cols, rows })),
  stop: (sessionId: string) =>
    d<{ status: string }>(api.post(`/terminal/sessions/${sessionId}/stop`)),
  close: (sessionId: string) =>
    d<{ status: string }>(api.delete(`/terminal/sessions/${sessionId}`)),
};

export const envConfigApi = {
  list: (projectId: string, env?: string) =>
    d<{ environment: string; available_environments: string[]; variables: T.EnvVariableItem[] }>(
      api.get(`/projects/${projectId}/env`, { params: qs({ environment: env }) })
    ),
  set: (
    projectId: string,
    b: { name: string; value: string; enabled?: boolean; environment?: string }
  ) => api.put(`/projects/${projectId}/env`, b),
  reveal: (projectId: string, name: string, env?: string) =>
    d<{ name: string; value: string; enabled: boolean }>(
      api.post(`/projects/${projectId}/env/reveal`, { name, environment: env })
    ),
  delete: (projectId: string, name: string, env?: string) =>
    api.delete(`/projects/${projectId}/env/${name}`, { params: qs({ environment: env }) }),
  template: (projectId: string, env?: string) =>
    d<T.TemplateComparison>(api.get(`/projects/${projectId}/env/template`, { params: qs({ environment: env }) })),
  applyToWorkspace: (projectId: string, env?: string, overwrite = true) =>
    d<{ success: boolean; message: string; file_path: string }>(
      api.post(`/projects/${projectId}/env/apply-to-workspace`, { environment: env, overwrite })
    ),
  importFromWorkspace: (projectId: string, env?: string) =>
    d<{ success: boolean; imported_count: number; total_variables: number; environment: string }>(
      api.post(`/projects/${projectId}/env/import-from-workspace`, null, { params: qs({ environment: env }) })
    ),
};
