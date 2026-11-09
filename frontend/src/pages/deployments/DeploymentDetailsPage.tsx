import { useMemo, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { RefreshCw, Undo2 } from "lucide-react";
import { deploymentsApi } from "../../services/endpoints";
import { toApiError } from "../../services/api";
import { useFetch } from "../../hooks/useFetch";
import { useToast } from "../../context/ToastContext";
import { Button, Card, ConfirmDialog, DataState, EmptyState, PageHeader, Pill, Select, StatusBadge, TextInput } from "../../components/common/ui";
import PipelineView from "../../components/deployments/PipelineView";
import LogViewer from "../../components/logs/LogViewer";
import { fmtDate } from "../../utils/format";

const active = (s?: string) => s === "queued" || s === "running";

export default function DeploymentDetailsPage() {
  const { id = "" } = useParams(); const nav = useNavigate(); const toast = useToast();
  const dep = useFetch(() => deploymentsApi.get(id), [id], (d) => (!d || active(d.status) ? 4000 : false));
  const logs = useFetch(() => deploymentsApi.logs(id), [id], () => (active(dep.data?.status) ? 4000 : false));
  const [level, setLevel] = useState(""); const [q, setQ] = useState("");
  const [confirmRb, setConfirmRb] = useState(false); const [busy, setBusy] = useState(false);

  const shown = useMemo(() => (logs.data ?? []).filter((l) => (!level || l.level === level) && (!q || l.message.toLowerCase().includes(q.toLowerCase()))), [logs.data, level, q]);

  const redeploy = async () => {
    if (!dep.data) return; setBusy(true);
    try { const d = await deploymentsApi.create(dep.data.project_id); toast("success", `Deployment v${d.version} queued`); nav(`/deployments/${d.id}`); }
    catch (e) { toast("error", toApiError(e).message); } finally { setBusy(false); }
  };
  const rollback = async () => {
    setBusy(true);
    try { await deploymentsApi.rollback(id); toast("success", "Rollback started"); dep.reload(); }
    catch (e) { toast("error", toApiError(e).message); } finally { setBusy(false); setConfirmRb(false); }
  };

  return (
    <DataState loading={dep.loading && !dep.data} error={dep.error && !dep.data ? dep.error : null} onRetry={dep.reload}>
      {dep.data && (
        <>
          <PageHeader title={`Deployment v${dep.data.version}`} subtitle={`Created ${fmtDate(dep.data.created_at)}`} actions={<>
            <Button variant="secondary" onClick={redeploy} loading={busy}><RefreshCw className="h-4 w-4" />Redeploy</Button>
            <Button variant="secondary" onClick={() => setConfirmRb(true)} disabled={dep.data.status !== "successful"} title={dep.data.status !== "successful" ? "Only a successful deployment can be rolled back" : undefined}><Undo2 className="h-4 w-4" />Rollback</Button></>} />
          <div className="mb-5 flex flex-wrap items-center gap-2">
            <StatusBadge status={dep.data.status} /><Pill color={dep.data.mode === "aws" ? "blue" : "gray"}>{dep.data.mode} mode</Pill><Pill>{dep.data.trigger}</Pill>
            {dep.data.commit_sha && <Pill>commit {dep.data.commit_sha.slice(0, 8)}</Pill>}
            <Link to={`/applications/${dep.data.project_id}`} className="text-sm text-indigo-600">View application</Link>
          </div>
          <div className="grid gap-6 lg:grid-cols-3">
            <Card title="Pipeline"><PipelineView stages={dep.data.stages} /></Card>
            <Card title="Logs" className="lg:col-span-2" actions={<div className="flex gap-2">
              <div className="w-32"><Select aria-label="Level" value={level} onChange={(e) => setLevel(e.target.value)} options={[{ value: "", label: "All levels" }, ...["DEBUG", "INFO", "WARN", "ERROR"].map((l) => ({ value: l, label: l }))]} /></div>
              <div className="w-40"><TextInput label="" aria-label="Search logs" placeholder="Search…" value={q} onChange={(e) => setQ(e.target.value)} /></div></div>}>
              <DataState loading={logs.loading && !logs.data} error={logs.error} onRetry={logs.reload}>
                {shown.length === 0 ? <EmptyState title={logs.data?.length ? "No matching lines" : "No log output"} message={logs.data?.length ? "Adjust the filters." : "No log lines have been recorded for this deployment."} /> : <LogViewer lines={shown} />}
              </DataState>
            </Card>
          </div>
          <ConfirmDialog open={confirmRb} loading={busy} title="Roll back deployment" confirmLabel="Roll back" onCancel={() => setConfirmRb(false)} onConfirm={rollback}
            message="Restore the previous known-good deployment for this application? If rollback is not available the server will say so." />
        </>
      )}
    </DataState>
  );
}
