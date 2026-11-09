import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Activity, Gauge, Timer, TriangleAlert } from "lucide-react";
import { monitoringApi } from "../../services/endpoints";
import { useFetch } from "../../hooks/useFetch";
import { Card, DataState, EmptyState, PageHeader, Select, StatusBadge } from "../../components/common/ui";
import StatCard from "../../components/dashboard/StatCard";
import MetricChart from "../../components/monitoring/MetricChart";
import { ms, pct } from "../../utils/format";

const RANGES = [{ value: "1", label: "Last hour" }, { value: "6", label: "Last 6 hours" }, { value: "24", label: "Last 24 hours" }, { value: "72", label: "Last 3 days" }, { value: "168", label: "Last 7 days" }];
const CHARTS: [string, string, string, string][] = [
  ["cpu_percent", "CPU usage", "%", "#6366f1"], ["memory_percent", "Memory usage", "%", "#8b5cf6"], ["disk_percent", "Disk usage", "%", "#0ea5e9"],
  ["network_rx_bytes", "Network received (bytes)", "", "#14b8a6"], ["network_tx_bytes", "Network sent (bytes)", "", "#f59e0b"],
  ["container_restarts", "Container restart count", "", "#ef4444"], ["container_up", "Container health (1 = up)", "", "#10b981"],
  ["requests_per_minute", "Requests per minute", "", "#6366f1"], ["error_rate_percent", "Application error rate", "%", "#ef4444"],
];
const NOCOL = "The metric collector that fills this chart is not implemented yet.";

export default function MonitoringPage() {
  const [project, setProject] = useState(""); const [hours, setHours] = useState("24");
  const ov = useFetch(monitoringApi.overview, [], 30000);
  useEffect(() => { if (!project && ov.data?.projects[0]) setProject(ov.data.projects[0].project_id); }, [ov.data, project]);
  const h = useFetch(() => (project ? monitoringApi.health(project, +hours) : Promise.resolve(null)), [project, hours], 30000);
  const m = useFetch(() => (project ? monitoringApi.metrics(project, +hours) : Promise.resolve(null)), [project, hours], 30000);
  const sel = ov.data?.projects.find((p) => p.project_id === project);
  const respSeries = (h.data?.recent ?? []).filter((r) => r.response_ms !== null).map((r) => ({ t: r.t, value: r.response_ms as number })).reverse();
  const codes = Object.entries(h.data?.status_codes ?? {}).map(([code, count]) => ({ code, count }));

  return (
    <>
      <PageHeader title="Monitoring" subtitle="Health-check results and collected metrics." actions={<>
        <Select aria-label="Application" value={project} onChange={(e) => setProject(e.target.value)} options={(ov.data?.projects ?? []).map((p) => ({ value: p.project_id, label: p.name }))} />
        <Select aria-label="Time range" value={hours} onChange={(e) => setHours(e.target.value)} options={RANGES} /></>} />
      <DataState loading={ov.loading && !ov.data} error={ov.error} onRetry={ov.reload}>
        {ov.data && ov.data.projects.length === 0 ? <Card><EmptyState title="No applications" message="Create an application to monitor it." action={<Link to="/applications/new" className="btn-primary">Create application</Link>} /></Card> : (
          <div className="space-y-6">
            <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
              <StatCard label="Application status" value={sel ? <StatusBadge status={sel.app_status} /> : "—"} icon={<Activity className="h-4 w-4" />} />
              <StatCard label="Availability" value={pct(h.data?.uptime_percent)} unavailable={h.data && h.data.uptime_percent === null ? "No health checks in range" : undefined} icon={<Gauge className="h-4 w-4" />} />
              <StatCard label="Avg response time" value={ms(h.data?.avg_response_ms)} unavailable={h.data && h.data.avg_response_ms === null ? "No health checks in range" : undefined} icon={<Timer className="h-4 w-4" />} />
              <StatCard label="Error rate" value={pct(h.data?.error_rate_percent)} unavailable={h.data && h.data.error_rate_percent === null ? "No health checks in range" : undefined} icon={<TriangleAlert className="h-4 w-4" />} />
            </div>
            <p className="text-xs text-slate-500">{ov.data?.collectors.note}</p>
            <div className="grid gap-6 lg:grid-cols-2">
              <MetricChart title="Response time (ms)" unit=" ms" data={respSeries} emptyHint="No health-check results in this time range." />
              <Card title="HTTP status codes">
                {codes.length === 0 ? <EmptyState title="No data" message="No health-check results in this time range." /> : (
                  <div className="h-56"><ResponsiveContainer><BarChart data={codes} margin={{ left: -20 }}><CartesianGrid strokeDasharray="3 3" stroke="#94a3b8" strokeOpacity={0.25} />
                    <XAxis dataKey="code" tick={{ fontSize: 11, fill: "#94a3b8" }} /><YAxis allowDecimals={false} tick={{ fontSize: 11, fill: "#94a3b8" }} /><Tooltip contentStyle={{ borderRadius: 8, fontSize: 12 }} />
                    <Bar dataKey="count" fill="#6366f1" isAnimationActive={false} /></BarChart></ResponsiveContainer></div>)}
              </Card>
              {CHARTS.map(([key, title, unit, color]) => <MetricChart key={key} title={title} unit={unit} color={color} data={m.data?.series[key]} emptyHint={NOCOL} />)}
            </div>
          </div>
        )}
      </DataState>
    </>
  );
}
