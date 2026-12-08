import { useState } from "react";
import { Link } from "react-router-dom";
import { ExternalLink, Rocket } from "lucide-react";
import { deploymentsApi, projectsApi } from "../../services/endpoints";
import { useFetch } from "../../hooks/useFetch";
import { Card, DataState, EmptyState, PageHeader, Pagination, Pill, Select, StatusBadge, Table } from "../../components/common/ui";
import { fmtDate } from "../../utils/format";

export default function DeploymentsPage() {
  const [project, setProject] = useState(""); const [offset, setOffset] = useState(0); const limit = 20;
  const projects = useFetch(() => projectsApi.list({ limit: 100 }), []);
  const { data, loading, error, reload } = useFetch(() => deploymentsApi.list({ project_id: project || undefined, limit, offset }), [project, offset], 10000);
  const projectMap = Object.fromEntries((projects.data?.items ?? []).map((p) => [p.id, p]));
  return (
    <>
      <PageHeader title="Deployments" subtitle="History of every deployment across your applications." />
      <div className="mb-4 max-w-xs"><Select value={project} onChange={(e) => { setProject(e.target.value); setOffset(0); }} aria-label="Filter by application"
        options={[{ value: "", label: "All applications" }, ...(projects.data?.items ?? []).map((p) => ({ value: p.id, label: p.name }))]} /></div>
      <Card padded={false}>
        <DataState loading={loading && !data} error={error && !data ? error : null} onRetry={reload}>
          {data && data.items.length === 0 ? <EmptyState icon={<Rocket className="h-9 w-9" />} title="No deployments" message="Open an application and click Deploy." /> : data && (
            <><Table head={["Application", "Stack", "Version", "Status", "Trigger", "Mode", "Live URL", "Created"]}>{data.items.map((d) => {
              const proj = projectMap[d.project_id];
              const failedStage = d.status === "failed" ? d.stages?.find((s) => s.status === "failed") : null;
              return (
                <tr key={d.id} className="hover:bg-slate-50 dark:hover:bg-slate-800/50">
                  <td className="td font-medium">{proj?.name ?? "—"}</td>
                  <td className="td text-xs text-slate-500">
                    {proj?.detected_language ? `${proj.detected_language} / ${proj.detected_framework ?? "auto"}` : "—"}
                  </td>
                  <td className="td"><Link to={`/deployments/${d.id}`} className="font-medium text-indigo-600">v{d.version}</Link></td>
                  <td className="td">
                    <StatusBadge status={d.status} />
                    {failedStage?.message && (
                      <div className="mt-1 max-w-xs truncate text-xs text-rose-500" title={failedStage.message}>
                        {failedStage.name}: {failedStage.message}
                      </div>
                    )}
                  </td>
                  <td className="td">{d.trigger}</td>
                  <td className="td">
                    <Pill color={d.mode === "docker" ? "green" : d.mode === "aws" ? "blue" : "gray"}>
                      {d.mode}
                    </Pill>
                  </td>
                  <td className="td">
                    {d.public_url ? (
                      <a href={d.public_url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-xs font-medium text-indigo-600 hover:underline">
                        {d.public_url} <ExternalLink className="h-3 w-3" />
                      </a>
                    ) : "—"}
                  </td>
                  <td className="td text-slate-500">{fmtDate(d.created_at)}</td>
                </tr>
              );
            })}</Table>
              <Pagination total={data.total} limit={limit} offset={offset} onChange={setOffset} /></>
          )}
        </DataState>
      </Card>
    </>
  );
}
