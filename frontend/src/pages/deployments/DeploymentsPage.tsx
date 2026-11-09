import { useState } from "react";
import { Link } from "react-router-dom";
import { Rocket } from "lucide-react";
import { deploymentsApi, projectsApi } from "../../services/endpoints";
import { useFetch } from "../../hooks/useFetch";
import { Card, DataState, EmptyState, PageHeader, Pagination, Pill, Select, StatusBadge, Table } from "../../components/common/ui";
import { fmtDate } from "../../utils/format";

export default function DeploymentsPage() {
  const [project, setProject] = useState(""); const [offset, setOffset] = useState(0); const limit = 20;
  const projects = useFetch(() => projectsApi.list({ limit: 100 }), []);
  const { data, loading, error, reload } = useFetch(() => deploymentsApi.list({ project_id: project || undefined, limit, offset }), [project, offset], 10000);
  const names = Object.fromEntries((projects.data?.items ?? []).map((p) => [p.id, p.name]));
  return (
    <>
      <PageHeader title="Deployments" subtitle="History of every deployment across your applications." />
      <div className="mb-4 max-w-xs"><Select value={project} onChange={(e) => { setProject(e.target.value); setOffset(0); }} aria-label="Filter by application"
        options={[{ value: "", label: "All applications" }, ...(projects.data?.items ?? []).map((p) => ({ value: p.id, label: p.name }))]} /></div>
      <Card padded={false}>
        <DataState loading={loading && !data} error={error && !data ? error : null} onRetry={reload}>
          {data && data.items.length === 0 ? <EmptyState icon={<Rocket className="h-9 w-9" />} title="No deployments" message="Open an application and click Deploy." /> : data && (
            <><Table head={["Application", "Version", "Status", "Trigger", "Mode", "Commit", "Created"]}>{data.items.map((d) => (
              <tr key={d.id} className="hover:bg-slate-50 dark:hover:bg-slate-800/50">
                <td className="td">{names[d.project_id] ?? "—"}</td>
                <td className="td"><Link to={`/deployments/${d.id}`} className="font-medium text-indigo-600">v{d.version}</Link></td>
                <td className="td"><StatusBadge status={d.status} /></td><td className="td">{d.trigger}</td>
                <td className="td"><Pill color={d.mode === "aws" ? "blue" : "gray"}>{d.mode}</Pill></td>
                <td className="td font-mono">{d.commit_sha?.slice(0, 8) ?? "—"}</td><td className="td text-slate-500">{fmtDate(d.created_at)}</td></tr>))}</Table>
              <Pagination total={data.total} limit={limit} offset={offset} onChange={setOffset} /></>
          )}
        </DataState>
      </Card>
    </>
  );
}
