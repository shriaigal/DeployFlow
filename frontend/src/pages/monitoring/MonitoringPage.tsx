import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import {
  Activity,
  Boxes,
  Clock,
  Cpu,
  Database,
  ExternalLink,
  Gauge,
  Globe,
  HardDrive,
  Network,
  RefreshCw,
  Server,
  ShieldCheck,
  Timer,
  TriangleAlert,
} from "lucide-react";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { monitoringApi } from "../../services/endpoints";
import { useFetch } from "../../hooks/useFetch";
import { Card, DataState, EmptyState, PageHeader, Pill, Select, StatusBadge } from "../../components/common/ui";
import StatCard from "../../components/dashboard/StatCard";
import MetricChart from "../../components/monitoring/MetricChart";
import { fmtDate, ms, pct } from "../../utils/format";

const RANGES = [
  { value: "1", label: "Last 1 hour" },
  { value: "6", label: "Last 6 hours" },
  { value: "24", label: "Last 24 hours" },
  { value: "168", label: "Last 7 days" },
];

export default function MonitoringPage() {
  const [project, setProject] = useState("");
  const [hours, setHours] = useState("24");

  const ov = useFetch(monitoringApi.overview, [], 15000);

  useEffect(() => {
    if (!project && ov.data?.projects[0]) {
      setProject(ov.data.projects[0].project_id);
    }
  }, [ov.data, project]);

  const h = useFetch(
    () => (project ? monitoringApi.health(project, +hours) : Promise.resolve(null)),
    [project, hours],
    15000
  );

  const m = useFetch(
    () => (project ? monitoringApi.metrics(project, +hours) : Promise.resolve(null)),
    [project, hours],
    15000
  );

  const sel = ov.data?.projects.find((p) => p.project_id === project);

  // Health check response series & status codes
  const respSeries = (h.data?.recent ?? [])
    .filter((r) => r.response_ms !== null)
    .map((r) => ({ t: r.t, value: r.response_ms as number }))
    .reverse();

  // Availability history (100 for ok, 0 for failed)
  const availSeries = (h.data?.recent ?? [])
    .map((r) => ({ t: r.t, value: r.ok ? 100 : 0 }))
    .reverse();

  // Error rate trend (100 if error, 0 if ok)
  const errorSeries = (h.data?.recent ?? [])
    .map((r) => ({ t: r.t, value: r.ok ? 0 : 100 }))
    .reverse();

  const codes = Object.entries(h.data?.status_codes ?? {}).map(([code, count]) => ({
    code,
    count,
  }));

  // Status code breakdown by class (2xx, 3xx, 4xx, 5xx)
  const statusCodes = h.data?.status_codes ?? {};
  let count2xx = 0;
  let count3xx = 0;
  let count4xx = 0;
  let count5xx = 0;
  for (const [codeStr, count] of Object.entries(statusCodes)) {
    const num = parseInt(codeStr, 10);
    if (num >= 200 && num < 300) count2xx += count;
    else if (num >= 300 && num < 400) count3xx += count;
    else if (num >= 400 && num < 500) count4xx += count;
    else if (num >= 500 && num < 600) count5xx += count;
  }

  // Calculate metrics derived values
  const latestCpu = m.data?.series["cpu_percent"]?.slice(-1)[0]?.value;
  const latestMem = m.data?.series["memory_percent"]?.slice(-1)[0]?.value;
  const latestDisk = m.data?.series["disk_percent"]?.slice(-1)[0]?.value;
  const latestRx = m.data?.series["network_rx_bytes"]?.slice(-1)[0]?.value;
  const latestTx = m.data?.series["network_tx_bytes"]?.slice(-1)[0]?.value;
  const latestRestarts = m.data?.series["container_restarts"]?.slice(-1)[0]?.value;

  const totalChecks = h.data?.checks ?? 0;
  const successChecks = h.data?.successful_checks ?? (h.data ? h.data.checks - h.data.failures : 0);
  const failChecks = h.data?.failed_checks ?? (h.data?.failures ?? 0);

  const container = sel?.container;
  const containerStatus = container?.container_status ?? (sel?.app_status === "running" ? "running" : "stopped");

  const handleManualRefresh = () => {
    ov.reload();
    h.reload();
    m.reload();
  };

  return (
    <>
      <PageHeader
        title="Monitoring"
        subtitle="Real-time health verification, infrastructure metrics, and application performance."
        actions={
          <>
            <Select
              aria-label="Application"
              value={project}
              onChange={(e) => setProject(e.target.value)}
              options={(ov.data?.projects ?? []).map((p) => ({ value: p.project_id, label: p.name }))}
            />
            <Select
              aria-label="Time range"
              value={hours}
              onChange={(e) => setHours(e.target.value)}
              options={RANGES}
            />
            <button
              onClick={handleManualRefresh}
              className="btn-secondary inline-flex items-center gap-1.5"
              title="Refresh monitoring data"
            >
              <RefreshCw className="h-4 w-4" />
              Refresh
            </button>
          </>
        }
      />

      <DataState loading={ov.loading && !ov.data} error={ov.error} onRetry={ov.reload}>
        {ov.data && ov.data.projects.length === 0 ? (
          <Card>
            <EmptyState
              title="No applications"
              message="Create and deploy an application to monitor its metrics."
              action={
                <Link to="/applications/new" className="btn-primary">
                  Create application
                </Link>
              }
            />
          </Card>
        ) : (
          <div className="space-y-6">
            {/* Live Target Banner if Deployed */}
            {container?.public_url && (
              <div className="flex flex-wrap items-center justify-between gap-3 rounded-lg border border-indigo-200 bg-indigo-50/80 px-4 py-3 dark:border-indigo-900/50 dark:bg-indigo-950/30">
                <div className="flex items-center gap-3">
                  <Globe className="h-5 w-5 text-indigo-600 dark:text-indigo-400" />
                  <div>
                    <span className="text-xs font-semibold uppercase tracking-wider text-indigo-900 dark:text-indigo-200">
                      Live Monitored Application:
                    </span>{" "}
                    <a
                      href={container.public_url}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="font-mono text-sm font-semibold text-indigo-700 underline dark:text-indigo-300"
                    >
                      {container.public_url}
                    </a>
                  </div>
                </div>
                <div className="flex items-center gap-2">
                  <Pill color="green">Port {container.host_port ?? 80}</Pill>
                  <a
                    href={container.public_url}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="btn-primary flex items-center gap-1 text-xs"
                  >
                    <ExternalLink className="h-3 w-3" /> Open App
                  </a>
                </div>
              </div>
            )}

            {/* SECTION A: APPLICATION OVERVIEW */}
            <div>
              <h3 className="mb-3 text-sm font-semibold uppercase tracking-wider text-slate-500">
                Application Overview
              </h3>
              <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-5">
                <StatCard
                  label="Application"
                  value={sel?.name ?? "—"}
                  icon={<Server className="h-4 w-4" />}
                />
                <StatCard
                  label="Environment"
                  value={sel?.environment ?? "dev"}
                  icon={<Globe className="h-4 w-4" />}
                />
                <StatCard
                  label="App Status"
                  value={sel ? <StatusBadge status={sel.app_status} /> : "—"}
                  icon={<Activity className="h-4 w-4" />}
                />
                <StatCard
                  label="Container Status"
                  value={
                    containerStatus === "running" ? (
                      <Pill color="green">Running</Pill>
                    ) : (
                      <Pill color="gray">{containerStatus}</Pill>
                    )
                  }
                  icon={<Boxes className="h-4 w-4" />}
                />
                <StatCard
                  label="Availability"
                  value={pct(h.data?.uptime_percent)}
                  unavailable={h.data && h.data.uptime_percent === null ? "No checks" : undefined}
                  icon={<Gauge className="h-4 w-4" />}
                />
                <StatCard
                  label="Avg Response Time"
                  value={ms(h.data?.avg_response_ms)}
                  unavailable={h.data && h.data.avg_response_ms === null ? "No checks" : undefined}
                  icon={<Timer className="h-4 w-4" />}
                />
                <StatCard
                  label="Error Rate"
                  value={pct(h.data?.error_rate_percent)}
                  unavailable={h.data && h.data.error_rate_percent === null ? "No checks" : undefined}
                  icon={<TriangleAlert className="h-4 w-4 text-amber-500" />}
                />
                <StatCard
                  label="Total Checks"
                  value={totalChecks}
                  icon={<ShieldCheck className="h-4 w-4" />}
                />
                <StatCard
                  label="Pass / Fail Checks"
                  value={`${successChecks} / ${failChecks}`}
                  icon={<Activity className="h-4 w-4" />}
                />
                <StatCard
                  label="Last Status Code"
                  value={h.data?.last_status_code ? `HTTP ${h.data.last_status_code}` : "N/A"}
                  hint={h.data?.last_checked_at ? fmtDate(h.data.last_checked_at) : undefined}
                  icon={<Clock className="h-4 w-4" />}
                />
              </div>
            </div>

            {/* SECTION B: INFRASTRUCTURE & CONTAINER METRICS */}
            <div>
              <h3 className="mb-3 text-sm font-semibold uppercase tracking-wider text-slate-500">
                Infrastructure & Container Metrics
              </h3>
              <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-6">
                <StatCard
                  label="CPU Utilization"
                  value={latestCpu !== undefined ? `${latestCpu}%` : undefined}
                  unavailable={latestCpu === undefined ? "Collecting..." : undefined}
                  icon={<Cpu className="h-4 w-4 text-indigo-500" />}
                />
                <StatCard
                  label="Memory Utilization"
                  value={latestMem !== undefined ? `${latestMem}%` : undefined}
                  unavailable={latestMem === undefined ? "Collecting..." : undefined}
                  icon={<Database className="h-4 w-4 text-purple-500" />}
                />
                <StatCard
                  label="Disk Utilization"
                  value={latestDisk !== undefined ? `${latestDisk}%` : "N/A"}
                  unavailable={latestDisk === undefined ? "Not collected" : undefined}
                  icon={<HardDrive className="h-4 w-4 text-sky-500" />}
                />
                <StatCard
                  label="Network In (Rx)"
                  value={latestRx !== undefined ? `${Math.round(latestRx)} B` : undefined}
                  unavailable={latestRx === undefined ? "Collecting..." : undefined}
                  icon={<Network className="h-4 w-4 text-teal-500" />}
                />
                <StatCard
                  label="Network Out (Tx)"
                  value={latestTx !== undefined ? `${Math.round(latestTx)} B` : undefined}
                  unavailable={latestTx === undefined ? "Collecting..." : undefined}
                  icon={<Network className="h-4 w-4 text-amber-500" />}
                />
                <StatCard
                  label="Container Restarts"
                  value={latestRestarts !== undefined ? latestRestarts : 0}
                  icon={<RefreshCw className="h-4 w-4 text-red-500" />}
                />
              </div>

              {/* Container Details Card */}
              <div className="mt-4 rounded-lg border border-slate-200 bg-white p-4 dark:border-slate-800 dark:bg-slate-900">
                <div className="grid grid-cols-2 gap-4 text-xs sm:grid-cols-3 lg:grid-cols-6">
                  <div>
                    <span className="text-slate-500">Container ID:</span>
                    <p className="font-mono font-medium text-slate-900 dark:text-slate-100">
                      {container?.container_id ? container.container_id.slice(0, 12) : "N/A"}
                    </p>
                  </div>
                  <div>
                    <span className="text-slate-500">Container Name:</span>
                    <p className="font-mono font-medium text-slate-900 dark:text-slate-100 truncate">
                      {container?.container_name || "N/A"}
                    </p>
                  </div>
                  <div>
                    <span className="text-slate-500">Container Status:</span>
                    <p className="font-medium text-slate-900 dark:text-slate-100">
                      {containerStatus}
                    </p>
                  </div>
                  <div>
                    <span className="text-slate-500">Port Mapping:</span>
                    <p className="font-mono font-medium text-slate-900 dark:text-slate-100">
                      {container?.host_port ? `${container.host_port}:80` : "N/A"}
                    </p>
                  </div>
                  <div>
                    <span className="text-slate-500">Restart Policy:</span>
                    <p className="font-medium text-slate-900 dark:text-slate-100">
                      unless-stopped
                    </p>
                  </div>
                  <div>
                    <span className="text-slate-500">Health Check Status:</span>
                    <p className="font-medium">
                      {h.data?.last_ok ? (
                        <span className="text-emerald-600 dark:text-emerald-400">Healthy</span>
                      ) : h.data?.last_ok === false ? (
                        <span className="text-red-500">Unhealthy</span>
                      ) : (
                        <span className="text-slate-400">Pending</span>
                      )}
                    </p>
                  </div>
                </div>
              </div>
            </div>

            {/* SECTION C: APPLICATION PERFORMANCE & RESPONSE METRICS */}
            <div>
              <h3 className="mb-3 text-sm font-semibold uppercase tracking-wider text-slate-500">
                Application Performance
              </h3>
              <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-6">
                <StatCard
                  label="Total Requests"
                  value={totalChecks}
                  icon={<Activity className="h-4 w-4 text-indigo-500" />}
                />
                <StatCard
                  label="HTTP 2xx (Success)"
                  value={count2xx}
                  icon={<ShieldCheck className="h-4 w-4 text-emerald-500" />}
                />
                <StatCard
                  label="HTTP 3xx (Redirect)"
                  value={count3xx}
                  icon={<Globe className="h-4 w-4 text-sky-500" />}
                />
                <StatCard
                  label="HTTP 4xx (Client Err)"
                  value={count4xx}
                  icon={<TriangleAlert className="h-4 w-4 text-amber-500" />}
                />
                <StatCard
                  label="HTTP 5xx (Server Err)"
                  value={count5xx}
                  icon={<TriangleAlert className="h-4 w-4 text-red-500" />}
                />
                <StatCard
                  label="P95 Response"
                  value={ms(h.data?.p95_response_ms)}
                  unavailable={h.data && h.data.p95_response_ms === null ? "No data" : undefined}
                  icon={<Timer className="h-4 w-4 text-purple-500" />}
                />
              </div>

              <div className="mt-4 grid grid-cols-2 gap-4 sm:grid-cols-4">
                <div className="card p-3">
                  <span className="text-xs text-slate-500">Min Response Time</span>
                  <p className="text-lg font-semibold">{ms(h.data?.min_response_ms)}</p>
                </div>
                <div className="card p-3">
                  <span className="text-xs text-slate-500">Max Response Time</span>
                  <p className="text-lg font-semibold">{ms(h.data?.max_response_ms)}</p>
                </div>
                <div className="card p-3">
                  <span className="text-xs text-slate-500">P99 Response Time</span>
                  <p className="text-lg font-semibold">{ms(h.data?.p99_response_ms)}</p>
                </div>
                <div className="card p-3">
                  <span className="text-xs text-slate-500">Average Response Time</span>
                  <p className="text-lg font-semibold">{ms(h.data?.avg_response_ms)}</p>
                </div>
              </div>
            </div>

            <p className="text-xs text-slate-500">{ov.data?.collectors.note}</p>

            {/* SECTION D: MONITORING CHARTS (10 CHARTS) */}
            <div className="grid gap-6 lg:grid-cols-2">
              {/* 1. Response Time Over Time */}
              <MetricChart
                title="1. Application Response Time (ms)"
                unit=" ms"
                color="#6366f1"
                data={respSeries}
                emptyHint="No health-check results in this time range."
              />

              {/* 2. HTTP Status Code Distribution */}
              <Card title="2. HTTP Status Code Distribution">
                {codes.length === 0 ? (
                  <EmptyState title="No data" message="No health-check results in this time range." />
                ) : (
                  <div className="h-56">
                    <ResponsiveContainer>
                      <BarChart data={codes} margin={{ left: -20 }}>
                        <CartesianGrid strokeDasharray="3 3" stroke="#94a3b8" strokeOpacity={0.25} />
                        <XAxis dataKey="code" tick={{ fontSize: 11, fill: "#94a3b8" }} />
                        <YAxis allowDecimals={false} tick={{ fontSize: 11, fill: "#94a3b8" }} />
                        <Tooltip contentStyle={{ borderRadius: 8, fontSize: 12 }} />
                        <Bar dataKey="count" fill="#6366f1" isAnimationActive={false} />
                      </BarChart>
                    </ResponsiveContainer>
                  </div>
                )}
              </Card>

              {/* 3. CPU Utilization Over Time */}
              <MetricChart
                title="3. CPU Utilization Over Time"
                unit="%"
                color="#6366f1"
                data={m.data?.series["cpu_percent"]}
                emptyHint="Collecting container CPU metrics periodically..."
              />

              {/* 4. Memory Utilization Over Time */}
              <MetricChart
                title="4. Memory Utilization Over Time"
                unit="%"
                color="#8b5cf6"
                data={m.data?.series["memory_percent"]}
                emptyHint="Collecting container memory metrics periodically..."
              />

              {/* 5. Disk Utilization Over Time */}
              <MetricChart
                title="5. Disk Utilization Over Time"
                unit="%"
                color="#0ea5e9"
                data={m.data?.series["disk_percent"]}
                emptyHint="Disk metric is recorded when host storage inspection is enabled."
              />

              {/* 6. Network Incoming Traffic */}
              <MetricChart
                title="6. Network Incoming Traffic (Bytes)"
                unit=" B"
                color="#14b8a6"
                data={m.data?.series["network_rx_bytes"]}
                emptyHint="Collecting container network received traffic..."
              />

              {/* 7. Network Outgoing Traffic */}
              <MetricChart
                title="7. Network Outgoing Traffic (Bytes)"
                unit=" B"
                color="#f59e0b"
                data={m.data?.series["network_tx_bytes"]}
                emptyHint="Collecting container network transmitted traffic..."
              />

              {/* 8. Application Error-Rate Trends */}
              <MetricChart
                title="8. Application Error-Rate Trend (0% = Healthy, 100% = Error)"
                unit="%"
                color="#ef4444"
                data={errorSeries}
                emptyHint="No health-check data available to compute error trends."
              />

              {/* 9. Application Availability History */}
              <MetricChart
                title="9. Application Availability History (100% = Up, 0% = Down)"
                unit="%"
                color="#10b981"
                data={availSeries}
                emptyHint="No health-check history available."
              />

              {/* 10. Container Restart History */}
              <MetricChart
                title="10. Container Restart History"
                unit=""
                color="#ef4444"
                data={m.data?.series["container_restarts"]}
                emptyHint="Container has 0 restarts or metric collection is starting."
              />
            </div>
          </div>
        )}
      </DataState>
    </>
  );
}
