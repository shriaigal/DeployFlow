import { Link } from "react-router-dom";
import { Activity, AlertOctagon, Boxes, Cpu, HardDrive, Rocket, ShieldAlert, CheckCircle2, XCircle } from "lucide-react";
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { dashboardApi } from "../../services/endpoints";
import { useFetch } from "../../hooks/useFetch";
import { Button, Card, DataState, EmptyState, PageHeader, StatusBadge } from "../../components/common/ui";
import StatCard from "../../components/dashboard/StatCard";
import { timeAgo } from "../../utils/format";

export default function DashboardPage() {
  const { data: d, loading, error, reload } = useFetch(dashboardApi.summary, [], 15000);
  const noCollect = "No metrics collected yet";
  return (
    <>
      <PageHeader title="Dashboard" subtitle="Live data from your account." actions={<Link to="/applications/new"><Button>New application</Button></Link>} />
      <DataState loading={loading && !d} error={error && !d ? error : null} onRetry={reload}>
        {d && (
          <div className="space-y-6">
            <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
              <StatCard label="Applications" value={d.applications.total} icon={<Boxes className="h-4 w-4" />} />
              <StatCard label="Running" value={d.applications.running} icon={<Activity className="h-4 w-4" />} />
              <StatCard label="Total deployments" value={d.deployments.total} icon={<Rocket className="h-4 w-4" />} />
              <StatCard label="Successful" value={d.deployments.successful} icon={<CheckCircle2 className="h-4 w-4" />} />
              <StatCard label="Failed" value={d.deployments.failed} icon={<XCircle className="h-4 w-4" />} />
              <StatCard label="Uptime (24h)" value={d.uptime_percent_24h === null ? undefined : `${d.uptime_percent_24h}%`} unavailable={d.uptime_percent_24h === null ? "No health checks recorded" : undefined} icon={<AlertOctagon className="h-4 w-4" />} />
              <StatCard label="CPU usage" value={d.cpu_percent === null ? undefined : `${d.cpu_percent}%`} unavailable={d.cpu_percent === null ? noCollect : undefined} icon={<Cpu className="h-4 w-4" />} />
              <StatCard label="Memory usage" value={d.memory_percent === null ? undefined : `${d.memory_percent}%`} unavailable={d.memory_percent === null ? noCollect : undefined} icon={<HardDrive className="h-4 w-4" />} />
            </div>

            <div className="grid gap-6 lg:grid-cols-3">
              <Card title="Deployments, last 14 days" className="lg:col-span-2">
                {d.deployments_per_day.length === 0 ? <EmptyState title="No deployments yet" message="Deployment activity will be charted here." /> : (
                  <div className="h-64"><ResponsiveContainer>
                    <BarChart data={d.deployments_per_day} margin={{ left: -20 }}>
                      <CartesianGrid strokeDasharray="3 3" stroke="#94a3b8" strokeOpacity={0.25} />
                      <XAxis dataKey="date" tick={{ fontSize: 11, fill: "#94a3b8" }} /><YAxis allowDecimals={false} tick={{ fontSize: 11, fill: "#94a3b8" }} />
                      <Tooltip contentStyle={{ borderRadius: 8, fontSize: 12 }} /><Legend />
                      <Bar dataKey="successful" stackId="a" fill="#10b981" isAnimationActive={false} />
                      <Bar dataKey="failed" stackId="a" fill="#ef4444" isAnimationActive={false} />
                      <Bar dataKey="other" name="queued/other" stackId="a" fill="#94a3b8" isAnimationActive={false} />
                    </BarChart></ResponsiveContainer></div>
                )}
              </Card>
              <Card title="Security findings" actions={<Link to="/security" className="text-xs text-indigo-600">Reports</Link>}>
                {d.security.scanned_projects === 0 ? <EmptyState icon={<ShieldAlert className="h-8 w-8" />} title="No scans yet" message="Vulnerability totals appear after a scan result is recorded." /> : (
                  <dl className="grid grid-cols-2 gap-3 text-sm">{(["critical", "high", "medium", "low"] as const).map((k) => <div key={k} className="rounded-lg bg-slate-50 p-3 dark:bg-slate-800"><dt className="capitalize text-slate-500">{k}</dt><dd className="text-xl font-semibold">{d.security[k]}</dd></div>)}
                    <p className="col-span-2 text-xs text-slate-500">Latest scan of {d.security.scanned_projects} application(s).</p></dl>
                )}
              </Card>
            </div>

            <div className="grid gap-6 lg:grid-cols-2">
              <Card title="Recent deployment activity" padded={false} actions={<Link to="/deployments" className="text-xs text-indigo-600">View all</Link>}>
                {d.recent_deployments.length === 0 ? <EmptyState title="No deployments" message="Create an application and trigger a deployment." /> : (
                  <ul className="divide-y divide-slate-100 dark:divide-slate-800">{d.recent_deployments.map((x) => (
                    <li key={x.id}><Link to={`/deployments/${x.id}`} className="flex items-center justify-between gap-3 px-5 py-3 hover:bg-slate-50 dark:hover:bg-slate-800/50">
                      <div className="min-w-0"><div className="truncate text-sm font-medium">{x.project_name} <span className="text-slate-500">v{x.version}</span></div><div className="text-xs text-slate-500">{x.trigger} · {timeAgo(x.created_at)}</div></div>
                      <StatusBadge status={x.status} /></Link></li>))}</ul>
                )}
              </Card>
              <Card title="Recent application activity" padded={false} actions={<Link to="/notifications" className="text-xs text-indigo-600">View all</Link>}>
                {d.recent_notifications.length === 0 ? <EmptyState title="No activity" message="Notifications about your applications will appear here." /> : (
                  <ul className="divide-y divide-slate-100 dark:divide-slate-800">{d.recent_notifications.map((n) => (
                    <li key={n.id} className="flex items-center justify-between gap-3 px-5 py-3"><span className={n.is_read ? "text-sm text-slate-500" : "text-sm font-medium"}>{n.title}</span><span className="shrink-0 text-xs text-slate-500">{timeAgo(n.created_at)}</span></li>))}</ul>
                )}
              </Card>
            </div>
          </div>
        )}
      </DataState>
    </>
  );
}
