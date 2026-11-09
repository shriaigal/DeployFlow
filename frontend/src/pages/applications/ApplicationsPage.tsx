import { useState } from "react";
import { Link } from "react-router-dom";
import { Boxes, Github, FileArchive, Plus } from "lucide-react";
import { projectsApi } from "../../services/endpoints";
import { useFetch } from "../../hooks/useFetch";
import { Button, Card, DataState, EmptyState, PageHeader, Pagination, Pill, StatusBadge, Table } from "../../components/common/ui";
import { timeAgo } from "../../utils/format";

export default function ApplicationsPage() {
  const [offset, setOffset] = useState(0); const limit = 20;
  const { data, loading, error, reload } = useFetch(() => projectsApi.list({ limit, offset }), [offset], 15000);
  return (
    <>
      <PageHeader title="Applications" subtitle="Applications you own." actions={<Link to="/applications/new"><Button><Plus className="h-4 w-4" />New application</Button></Link>} />
      <Card padded={false}>
        <DataState loading={loading && !data} error={error && !data ? error : null} onRetry={reload}>
          {data && data.items.length === 0 ? (
            <EmptyState icon={<Boxes className="h-9 w-9" />} title="No applications yet" message="Import a GitHub repository or upload a ZIP of your source code."
              action={<Link to="/applications/new"><Button>Create application</Button></Link>} />
          ) : data && (
            <>
              <Table head={["Name", "Status", "Framework", "Source", "Env", "Created"]}>
                {data.items.map((p) => (
                  <tr key={p.id} className="hover:bg-slate-50 dark:hover:bg-slate-800/50">
                    <td className="td"><Link to={`/applications/${p.id}`} className="font-medium text-indigo-600 hover:underline">{p.name}</Link></td>
                    <td className="td"><StatusBadge status={p.app_status} />{p.status === "needs_configuration" && <div className="mt-1"><StatusBadge status="needs_configuration" /></div>}</td>
                    <td className="td">{p.detected_framework ?? <span className="text-slate-400">undetected</span>}</td>
                    <td className="td"><span className="inline-flex items-center gap-1.5">{p.source_type === "github" ? <Github className="h-4 w-4" /> : <FileArchive className="h-4 w-4" />}{p.source_type === "github" ? p.repository?.name ?? "GitHub" : "ZIP upload"}</span></td>
                    <td className="td"><Pill color={p.environment === "prod" ? "yellow" : "gray"}>{p.environment}</Pill></td>
                    <td className="td text-slate-500">{timeAgo(p.created_at)}</td>
                  </tr>
                ))}
              </Table>
              <Pagination total={data.total} limit={limit} offset={offset} onChange={setOffset} />
            </>
          )}
        </DataState>
      </Card>
    </>
  );
}
