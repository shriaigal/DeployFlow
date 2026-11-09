import { FormEvent, useEffect, useState } from "react";
import { Pencil, Plus, Trash2 } from "lucide-react";
import { monitoringApi } from "../../services/endpoints";
import { toApiError } from "../../services/api";
import { useFetch } from "../../hooks/useFetch";
import { useToast } from "../../context/ToastContext";
import { Button, Card, ConfirmDialog, DataState, EmptyState, Modal, PageHeader, Pill, Select, Table, TextInput } from "../../components/common/ui";
import MetricChart from "../../components/monitoring/MetricChart";
import { fmtDate, ms, pct } from "../../utils/format";
import { projectsApi } from "../../services/endpoints";
import type { ApiEndpoint } from "../../types";

const PATH_RE = /^\/[A-Za-z0-9\-._~%/:@!$&'()*+,;=?]*$/;
interface Form { id?: string; method: string; path: string; interval_seconds: number; enabled: boolean }
const blank: Form = { method: "GET", path: "/health", interval_seconds: 60, enabled: true };

export default function ApiHealthPage() {
  const toast = useToast();
  const projects = useFetch(() => projectsApi.list({ limit: 100 }), []);
  const [project, setProject] = useState("");
  useEffect(() => { if (!project && projects.data?.items[0]) setProject(projects.data.items[0].id); }, [projects.data, project]);
  const eps = useFetch(() => (project ? monitoringApi.endpoints(project) : Promise.resolve([] as ApiEndpoint[])), [project], 30000);
  const [selected, setSelected] = useState<string>("");
  const checks = useFetch(() => (project && selected ? monitoringApi.checks(project, selected, 24) : Promise.resolve(null)), [project, selected], 30000);
  const [form, setForm] = useState<Form | null>(null); const [del, setDel] = useState<ApiEndpoint | null>(null); const [busy, setBusy] = useState(false);
  const pathErr = form && form.path && (!PATH_RE.test(form.path) || form.path.includes("..")) ? "Path must start with / and use URL-safe characters" : null;

  const save = async (e: FormEvent) => {
    e.preventDefault(); if (!form || pathErr) return; setBusy(true);
    const body = { method: form.method, path: form.path, interval_seconds: form.interval_seconds, enabled: form.enabled };
    try {
      if (form.id) await monitoringApi.editEndpoint(project, form.id, body); else await monitoringApi.addEndpoint(project, body);
      toast("success", form.id ? "Endpoint updated" : "Endpoint added"); setForm(null); eps.reload();
    } catch (err) { toast("error", toApiError(err).message); } finally { setBusy(false); }
  };
  const remove = async () => {
    if (!del) return; setBusy(true);
    try { await monitoringApi.deleteEndpoint(project, del.id); toast("success", "Endpoint deleted"); if (selected === del.id) setSelected(""); setDel(null); eps.reload(); }
    catch (err) { toast("error", toApiError(err).message); } finally { setBusy(false); }
  };

  return (
    <>
      <PageHeader title="API health" subtitle="Register endpoints to check. Only GET and HEAD requests are allowed." actions={<>
        <Select aria-label="Application" value={project} onChange={(e) => { setProject(e.target.value); setSelected(""); }} options={(projects.data?.items ?? []).map((p) => ({ value: p.id, label: p.name }))} />
        <Button onClick={() => setForm({ ...blank })} disabled={!project}><Plus className="h-4 w-4" />Add endpoint</Button></>} />
      <div className="space-y-6">
        <Card padded={false}>
          <DataState loading={(projects.loading || eps.loading) && !eps.data} error={projects.error ?? eps.error} onRetry={eps.reload}>
            {!project ? <EmptyState title="No applications" message="Create an application first." /> : eps.data && eps.data.length === 0 ? <EmptyState title="No endpoints registered" message="Add an endpoint such as GET /health." /> : (
              <Table head={["Endpoint", "Interval", "Availability (24h)", "Avg response", "Last result", ""]}>{eps.data?.map((e) => (
                <tr key={e.id} className={selected === e.id ? "bg-indigo-50/60 dark:bg-indigo-950/30" : "hover:bg-slate-50 dark:hover:bg-slate-800/50"}>
                  <td className="td"><button className="text-left font-mono text-indigo-600" onClick={() => setSelected(e.id)}><Pill>{e.method}</Pill> {e.path}</button>{!e.enabled && <Pill color="yellow">paused</Pill>}</td>
                  <td className="td">{e.interval_seconds}s</td><td className="td">{pct(e.stats?.uptime_percent)}</td><td className="td">{ms(e.stats?.avg_response_ms)}</td>
                  <td className="td">{e.stats?.last_checked_at ? <><Pill color={e.stats.last_ok ? "green" : "red"}>{e.stats.last_status_code ?? "error"}</Pill> <span className="text-xs text-slate-500">{fmtDate(e.stats.last_checked_at)}</span></> : <span className="text-slate-400">never checked</span>}</td>
                  <td className="td text-right whitespace-nowrap">
                    <Button variant="ghost" aria-label="Edit endpoint" onClick={() => setForm({ id: e.id, method: e.method, path: e.path, interval_seconds: e.interval_seconds, enabled: e.enabled })}><Pencil className="h-4 w-4" /></Button>
                    <Button variant="ghost" aria-label="Delete endpoint" onClick={() => setDel(e)}><Trash2 className="h-4 w-4 text-red-500" /></Button></td></tr>))}</Table>
            )}
          </DataState>
        </Card>
        {selected && (
          <div className="grid gap-6 lg:grid-cols-2">
            <MetricChart title="Response time (last 24h)" unit=" ms" data={checks.data?.checks.filter((c) => c.response_ms !== null).map((c) => ({ t: c.t, value: c.response_ms as number }))} emptyHint="No checks recorded for this endpoint." />
            <Card title="Health-check history" padded={false}>
              {!checks.data || checks.data.checks.length === 0 ? <EmptyState title="No history" message="No checks recorded for this endpoint in the last 24 hours." /> : (
                <div className="max-h-56 overflow-y-auto"><Table head={["Time", "Result", "Status", "Response"]}>{[...checks.data.checks].reverse().slice(0, 100).map((c, i) => (
                  <tr key={i}><td className="td">{fmtDate(c.t)}</td><td className="td"><Pill color={c.ok ? "green" : "red"}>{c.ok ? "ok" : "failed"}</Pill></td><td className="td">{c.status_code ?? c.error ?? "—"}</td><td className="td">{ms(c.response_ms)}</td></tr>))}</Table></div>)}
            </Card>
          </div>
        )}
      </div>
      <Modal open={!!form} onClose={() => setForm(null)} title={form?.id ? "Edit endpoint" : "Add endpoint"}>
        {form && (
          <form onSubmit={save} className="space-y-4">
            <Select label="Method" value={form.method} onChange={(e) => setForm({ ...form, method: e.target.value })} options={[{ value: "GET", label: "GET" }, { value: "HEAD", label: "HEAD" }]} />
            <TextInput label="Path" value={form.path} onChange={(e) => setForm({ ...form, path: e.target.value })} required error={pathErr} placeholder="/health" />
            <TextInput label="Interval (seconds)" type="number" min={15} max={3600} value={form.interval_seconds} onChange={(e) => setForm({ ...form, interval_seconds: Number(e.target.value) })} required />
            <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={form.enabled} onChange={(e) => setForm({ ...form, enabled: e.target.checked })} />Enabled</label>
            <div className="flex justify-end gap-2"><Button variant="secondary" type="button" onClick={() => setForm(null)}>Cancel</Button><Button type="submit" loading={busy}>Save</Button></div>
          </form>)}
      </Modal>
      <ConfirmDialog open={!!del} danger loading={busy} title="Delete endpoint" confirmLabel="Delete" onCancel={() => setDel(null)} onConfirm={remove} message={<>Delete <code className="font-mono">{del?.method} {del?.path}</code> and its check history?</>} />
    </>
  );
}
