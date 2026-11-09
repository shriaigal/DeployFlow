import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { Pencil, Rocket, Trash2 } from "lucide-react";
import { deploymentsApi, projectsApi } from "../../services/endpoints";
import { toApiError } from "../../services/api";
import { useFetch } from "../../hooks/useFetch";
import { useToast } from "../../context/ToastContext";
import { Button, Card, ConfirmDialog, DataState, EmptyState, PageHeader, Pill, StatusBadge, Table, Tabs } from "../../components/common/ui";
import EnvVarsEditor from "../../components/applications/EnvVarsEditor";
import { fmtDate } from "../../utils/format";

type Tab = "overview" | "deployments" | "environment";

export default function ApplicationDetailsPage() {
  const { id = "" } = useParams(); const nav = useNavigate(); const toast = useToast();
  const [tab, setTab] = useState<Tab>("overview");
  const { data: p, loading, error, reload } = useFetch(() => projectsApi.get(id), [id], 10000);
  const deps = useFetch(() => deploymentsApi.list({ project_id: id, limit: 20 }), [id, p?.latest_deployment_id], 10000);
  const [confirmDel, setConfirmDel] = useState(false); const [busy, setBusy] = useState(false);

  const deploy = async () => {
    setBusy(true);
    try { const d = await deploymentsApi.create(id); toast("success", `Deployment v${d.version} queued`); nav(`/deployments/${d.id}`); }
    catch (e) { toast("error", toApiError(e).message); } finally { setBusy(false); }
  };
  const remove = async () => {
    setBusy(true);
    try { await projectsApi.remove(id); toast("success", "Application deleted"); nav("/applications"); }
    catch (e) { toast("error", toApiError(e).message); setBusy(false); setConfirmDel(false); }
  };
  const blocked = p?.status === "needs_configuration";

  return (
    <DataState loading={loading && !p} error={error && !p ? error : null} onRetry={reload}>
      {p && (
        <>
          <PageHeader title={p.name} subtitle={p.description ?? undefined} actions={<>
            <Button onClick={deploy} loading={busy} disabled={blocked} title={blocked ? "Framework could not be detected. Set it in Edit first." : undefined}><Rocket className="h-4 w-4" />Deploy</Button>
            <Link to={`/applications/${id}/edit`}><Button variant="secondary"><Pencil className="h-4 w-4" />Edit</Button></Link>
            <Button variant="danger" onClick={() => setConfirmDel(true)}><Trash2 className="h-4 w-4" />Delete</Button></>} />
          <div className="mb-5 flex flex-wrap items-center gap-2"><StatusBadge status={p.app_status} /><Pill color={p.environment === "prod" ? "yellow" : "gray"}>{p.environment}</Pill>{blocked && <StatusBadge status="needs_configuration" />}</div>
          <Tabs value={tab} onChange={setTab} tabs={[{ id: "overview", label: "Overview" }, { id: "deployments", label: "Deployments" }, { id: "environment", label: "Environment variables" }]} />

          {tab === "overview" && (
            <div className="grid gap-6 lg:grid-cols-2">
              <Card title="Source">
                <dl className="grid grid-cols-[auto,1fr] gap-x-6 gap-y-2 text-sm">
                  <dt className="text-slate-500">Type</dt><dd>{p.source_type === "github" ? "GitHub repository" : "ZIP upload"}</dd>
                  {p.repository && <><dt className="text-slate-500">Repository</dt><dd className="break-all">{p.repository.url}</dd><dt className="text-slate-500">Branch</dt><dd>{p.repository.branch}</dd>
                    <dt className="text-slate-500">Connection</dt><dd><Pill color={p.repository.connection_status === "unlinked" ? "yellow" : "green"}>{p.repository.connection_status}</Pill></dd>
                    <dt className="text-slate-500">Last commit</dt><dd className="font-mono">{p.repository.last_commit_sha?.slice(0, 8) ?? "—"}</dd></>}
                  <dt className="text-slate-500">Created</dt><dd>{fmtDate(p.created_at)}</dd>
                </dl>
              </Card>
              <Card title="Detected configuration">
                {!p.detected_config || !p.detected_config.template ? (
                  <EmptyState title="Not detected" message={p.detected_config?.notes?.join(" ") || (p.detected_framework ? `Framework set manually to ${p.detected_framework}.` : "Source analysis has not run for this application.")} />
                ) : (
                  <dl className="grid grid-cols-[auto,1fr] gap-x-6 gap-y-2 text-sm">
                    <dt className="text-slate-500">Language</dt><dd>{p.detected_language}</dd><dt className="text-slate-500">Framework</dt><dd>{p.detected_framework}</dd>
                    <dt className="text-slate-500">Confidence</dt><dd>{p.detected_config.confidence}</dd><dt className="text-slate-500">Entry point</dt><dd className="font-mono">{p.detected_config.entry_point ?? "—"}</dd>
                    <dt className="text-slate-500">Build</dt><dd className="font-mono">{p.detected_config.build_command}</dd><dt className="text-slate-500">Start</dt><dd className="font-mono">{p.detected_config.start_command}</dd>
                    <dt className="text-slate-500">Port</dt><dd>{p.detected_config.port}</dd>
                  </dl>
                )}
              </Card>
            </div>
          )}
          {tab === "deployments" && (
            <Card padded={false}>
              <DataState loading={deps.loading && !deps.data} error={deps.error} onRetry={deps.reload}>
                {deps.data && deps.data.items.length === 0 ? <EmptyState title="No deployments" message="Click Deploy to create the first deployment." /> : (
                  <Table head={["Version", "Status", "Trigger", "Created"]}>{deps.data?.items.map((d) => (
                    <tr key={d.id}><td className="td"><Link className="font-medium text-indigo-600" to={`/deployments/${d.id}`}>v{d.version}</Link></td><td className="td"><StatusBadge status={d.status} /></td><td className="td">{d.trigger}</td><td className="td text-slate-500">{fmtDate(d.created_at)}</td></tr>))}</Table>
                )}
              </DataState>
            </Card>
          )}
          {tab === "environment" && <Card title={`Environment variables (${p.environment})`}><EnvVarsEditor projectId={id} /></Card>}
          <ConfirmDialog open={confirmDel} danger loading={busy} title="Delete application" confirmLabel="Delete application" onCancel={() => setConfirmDel(false)} onConfirm={remove}
            message={<>This permanently deletes <b>{p.name}</b>, its deployments, logs, monitoring data and environment variables. This cannot be undone.</>} />
        </>
      )}
    </DataState>
  );
}
