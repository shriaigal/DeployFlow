export interface User { id: string; email: string; full_name: string; role: string }
export interface Tokens { access_token: string; refresh_token: string; token_type: string }
export interface Page<T> { items: T[]; total: number; limit: number; offset: number }

export type AppStatus = "running" | "building" | "deploying" | "failed" | "stopped" | "queued" | "not_deployed";
export type Environment = "dev" | "prod";
export const FRAMEWORKS = ["fastapi", "flask", "django", "node", "react-vite", "maven", "gradle"] as const;

export interface Repository { owner: string; name: string; url: string; branch: string; connection_status: string; last_commit_sha: string | null }
export interface Analysis {
  template?: string | null; language?: string | null; framework?: string | null; confidence?: string;
  dependency_files?: string[]; entry_point?: string | null; build_command?: string; start_command?: string;
  port?: number; notes?: string[]; components?: { role: string; framework: string }[];
}
export interface Project {
  id: string; name: string; description: string | null; source_type: "github" | "zip"; status: string;
  detected_language: string | null; detected_framework: string | null; detected_config: Analysis | null;
  environment: Environment; created_at: string; repository: Repository | null;
  app_status: AppStatus; latest_deployment_id: string | null; latest_deployment_version: number | null;
}
export type StageStatus = "pending" | "running" | "successful" | "failed" | "skipped";
export interface Stage { position: number; name: string; status: StageStatus; message: string | null; started_at: string | null; finished_at: string | null }
export interface Deployment {
  id: string; project_id: string; version: number; status: string; trigger: string; mode: string;
  commit_sha: string | null; created_at: string; finished_at: string | null; stages: Stage[];
  public_url?: string | null;
}
export interface LogLine { id: string; created_at: string; deployment_id: string; project_id: string; project_name: string; version: number; stage: string | null; source: string; level: string; message: string }
export interface DeploymentLog { created_at: string; stage: string | null; source: string; level: string; message: string }
export interface AuditEntry { id: string; created_at: string; action: string; resource_type: string | null; resource_id: string | null; ip_address: string | null; meta: Record<string, unknown> | null }
export interface Notification { id: string; type: string; title: string; message: string; project_id: string | null; is_read: boolean; created_at: string }

export interface DashboardSummary {
  applications: { total: number; running: number; by_status: Record<string, number> };

  deployments: {
    total: number;
    built: number;
    successful: number;
    failed: number;
    queued: number;
    running: number;
  };

  deployments_per_day: {
    date: string;
    built: number;
    successful: number;
    failed: number;
    other: number;
  }[];
  recent_deployments: { id: string; project_id: string; project_name: string; version: number; status: string; trigger: string; created_at: string }[];
  recent_notifications: { id: string; title: string; type: string; created_at: string; is_read: boolean }[];
  uptime_percent_24h: number | null; cpu_percent: number | null; memory_percent: number | null;
  security: { critical: number; high: number; medium: number; low: number; scanned_projects: number };
}
export interface HealthStats {
  checks: number; failures: number; uptime_percent: number | null; avg_response_ms: number | null;
  min_response_ms?: number | null; max_response_ms?: number | null;
  p95_response_ms?: number | null; p99_response_ms?: number | null;
  successful_checks?: number; failed_checks?: number;
  last_checked_at: string | null; last_ok: boolean | null; last_status_code: number | null;
}
export interface ContainerInfo {
  container_id: string | null;
  container_name: string | null;
  container_status: string | null;
  host_port: number | null;
  public_url: string | null;
}
export interface MonitoringProject extends HealthStats {
  project_id: string;
  name: string;
  environment?: string;
  app_status: AppStatus;
  container?: ContainerInfo | null;
}
export interface MonitoringOverview { projects: MonitoringProject[]; collectors: { note: string } }
export interface HealthDetail extends HealthStats {
  hours: number; status_codes: Record<string, number>; error_rate_percent: number | null;
  recent: { t: string; ok: boolean; status_code: number | null; response_ms: number | null; endpoint_id: string | null; error: string | null }[];
}
export interface MetricSeries { hours: number; series: Record<string, { t: string; value: number }[]> }
export interface ApiEndpoint { id: string; method: string; path: string; interval_seconds: number; enabled: boolean; stats: HealthStats | null }
export interface EndpointChecks { endpoint: ApiEndpoint; checks: { t: string; ok: boolean; status_code: number | null; response_ms: number | null; error: string | null }[] }
export interface SecurityReport { id: string; deployment_id: string; project_id: string; project_name: string; version: number; created_at: string; critical: number; high: number; medium: number; low: number; policy_passed: boolean; report?: { Results?: TrivyResult[] } | null }
export interface TrivyResult { Target?: string; Vulnerabilities?: { VulnerabilityID: string; PkgName?: string; InstalledVersion?: string; FixedVersion?: string; Severity?: string; Title?: string }[] }
export interface NotificationPrefs { email_enabled: boolean; deployment_failure: boolean; deployment_success: boolean; application_down: boolean; high_cpu: boolean; high_memory: boolean; security_findings: boolean; cpu_threshold_percent: number; memory_threshold_percent: number }
export interface GithubStatus { github_app_configured: boolean; webhook_secret_configured: boolean; install_flow_implemented: boolean; connections: { id: string; account_login: string; status: string }[] }
export interface EnvList { environment: string; variables: { name: string; masked_value: string }[] }
export interface MonitoringTarget { project_id: string; environment: string; public_url: string | null; configured: boolean }

export * from "./development";
