import { useState } from "react";
import { Link } from "react-router-dom";
import { ShieldCheck } from "lucide-react";
import { projectsApi, securityApi } from "../../services/endpoints";
import { useFetch } from "../../hooks/useFetch";
import { Card, DataState, EmptyState, PageHeader, Pagination, Pill, Select, Table } from "../../components/common/ui";
import SeverityCounts from "../../components/security/SeverityBar";
import { fmtDate } from "../../utils/format";

export default function SecurityPage() {
  const [project, setProject] = useState(""); const [offset, setOffset] = useState(0); const limit = 20;
  const projects = useFetch(() => projectsApi.list({ limit: 100 }), []);
  const { data, loading, error, reload } = useFetch(() => securityApi.list({ project_id: project || undefined, limit, offset }), [project, offset]);
  return (
    <>
      <PageHeader title="Security reports" subtitle="Image scan results recorded for your deployments." />
      <div className="mb-4 max-w-xs"><Select aria-label="Application" value={project} onChange={(e) => { setProject(e.target.value); setOffset(0); }} options={[{ value: "", label: "All applications" }, ...(projects.data?.items ?? []).map((p) => ({ value: p.id, label: p.name }))]} /></div>
      <Card padded={false}>
        <DataState loading={loading} error={error} onRetry={reload}>
          {data && data.items.length === 0 ? <EmptyState icon={<ShieldCheck className="h-9 w-9" />} title="No scan results" message="Scan reports appear here once a deployment's image has been scanned. Nothing has been scanned yet." /> : data && (
            <><Table head={["Application", "Deployment", "Findings", "Policy", "Scanned"]}>{data.items.map((r) => (
              <tr key={r.id} className="hover:bg-slate-50 dark:hover:bg-slate-800/50"><td className="td">{r.project_name}</td>
                <td className="td"><Link to={`/security/${r.id}`} className="font-medium text-indigo-600">v{r.version}</Link></td>
                <td className="td"><SeverityCounts {...r} /></td><td className="td"><Pill color={r.policy_passed ? "green" : "red"}>{r.policy_passed ? "passed" : "failed"}</Pill></td>
                <td className="td text-slate-500">{fmtDate(r.created_at)}</td></tr>))}</Table>
              <Pagination total={data.total} limit={limit} offset={offset} onChange={setOffset} /></>)}
        </DataState>
      </Card>
    </>
  );
}
