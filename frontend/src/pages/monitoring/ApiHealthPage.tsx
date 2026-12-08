import { FormEvent, useEffect, useState } from "react";
import { CheckCircle2, Globe, Pencil, Plus, RefreshCw, Trash2, XCircle } from "lucide-react";
import { monitoringApi, projectsApi } from "../../services/endpoints";
import { toApiError } from "../../services/api";
import { useFetch } from "../../hooks/useFetch";
import { useToast } from "../../context/ToastContext";
import { Button, Card, ConfirmDialog, DataState, EmptyState, Modal, PageHeader, Pill, Select, Table, TextInput } from "../../components/common/ui";
import MetricChart from "../../components/monitoring/MetricChart";
import { fmtDate, ms, pct } from "../../utils/format";
import type { ApiEndpoint } from "../../types";

const PATH_RE = /^\/[A-Za-z0-9\-._~%/:@!$&'()*+,;=?]*$/;
const RANGES = [
  { value: "1", label: "Last hour" },
  { value: "6", label: "Last 6 hours" },
  { value: "24", label: "Last 24 hours" },
  { value: "168", label: "Last 7 days" },
];

interface Form { id?: string; method: string; path: string; interval_seconds: number; enabled: boolean }
const blank: Form = { method: "GET", path: "/health", interval_seconds: 60, enabled: true };

export default function ApiHealthPage() {
  const toast = useToast();
  const projects = useFetch(() => projectsApi.list({ limit: 100 }), []);
  const [project, setProject] = useState("");
  const [hours, setHours] = useState("24");

  useEffect(() => {
    if (!project && projects.data?.items[0]) {
      setProject(projects.data.items[0].id);
    }
  }, [projects.data, project]);

  const target = useFetch(
    () => (project ? monitoringApi.target(project) : Promise.resolve(null)),
    [project],
    30000
  );

  const eps = useFetch(
    () => (project ? monitoringApi.endpoints(project) : Promise.resolve([] as ApiEndpoint[])),
    [project],
    30000
  );

  const [selected, setSelected] = useState<string>("");
  const checks = useFetch(
    () => (project && selected ? monitoringApi.checks(project, selected, +hours) : Promise.resolve(null)),
    [project, selected, hours],
    30000
  );

  const [form, setForm] = useState<Form | null>(null);
  const [del, setDel] = useState<ApiEndpoint | null>(null);
  const [busy, setBusy] = useState(false);

  // Target URL configuration state
  const [editingTarget, setEditingTarget] = useState(false);
  const [targetUrlInput, setTargetUrlInput] = useState("");
  const [savingTarget, setSavingTarget] = useState(false);

  useEffect(() => {
    if (target.data?.public_url) {
      setTargetUrlInput(target.data.public_url);
    } else {
      setTargetUrlInput("");
    }
  }, [target.data]);

  const pathErr = form && form.path && (!PATH_RE.test(form.path) || form.path.includes(".."))
    ? "Path must start with / and use URL-safe characters"
    : null;

  const save = async (e: FormEvent) => {
    e.preventDefault();
    if (!form || pathErr) return;
    setBusy(true);
    const body = { method: form.method, path: form.path, interval_seconds: form.interval_seconds, enabled: form.enabled };
    try {
      if (form.id) {
        await monitoringApi.editEndpoint(project, form.id, body);
      } else {
        await monitoringApi.addEndpoint(project, body);
      }
      toast("success", form.id ? "Endpoint updated" : "Endpoint added");
      setForm(null);
      eps.reload();
    } catch (err) {
      toast("error", toApiError(err).message);
    } finally {
      setBusy(false);
    }
  };

  const remove = async () => {
    if (!del) return;
    setBusy(true);
    try {
      await monitoringApi.deleteEndpoint(project, del.id);
      toast("success", "Endpoint deleted");
      if (selected === del.id) setSelected("");
      setDel(null);
      eps.reload();
    } catch (err) {
      toast("error", toApiError(err).message);
    } finally {
      setBusy(false);
    }
  };

  const handleSaveTarget = async (e: FormEvent) => {
    e.preventDefault();
    if (!project || !targetUrlInput.trim()) return;
    setSavingTarget(true);
    try {
      await monitoringApi.setTarget(project, targetUrlInput.trim());
      toast("success", "Monitoring target URL updated");
      setEditingTarget(false);
      target.reload();
    } catch (err) {
      toast("error", toApiError(err).message);
    } finally {
      setSavingTarget(false);
    }
  };

  const reloadAll = () => {
    target.reload();
    eps.reload();
    if (selected) checks.reload();
  };

  return (
    <>
      <PageHeader
        title="API Health"
        subtitle="Register and monitor HTTP endpoints. GET and HEAD health checks are executed periodically."
        actions={
          <>
            <Select
              aria-label="Application"
              value={project}
              onChange={(e) => {
                setProject(e.target.value);
                setSelected("");
              }}
              options={(projects.data?.items ?? []).map((p) => ({ value: p.id, label: p.name }))}
            />
            <Button variant="secondary" onClick={reloadAll} title="Refresh health data">
              <RefreshCw className="h-4 w-4" />
            </Button>
            <Button onClick={() => setForm({ ...blank })} disabled={!project}>
              <Plus className="h-4 w-4" />
              Add endpoint
            </Button>
          </>
        }
      />

      <div className="space-y-6">
        {/* Target URL Configuration Card */}
        {project && (
          <Card title="Monitoring Target Configuration" padded>
            <div className="flex flex-col gap-4 sm:flex-row sm:items-center sm:justify-between">
              <div>
                <div className="flex items-center gap-2">
                  <Globe className="h-4 w-4 text-slate-500" />
                  <span className="text-sm font-medium text-slate-700 dark:text-slate-300">Target Base URL:</span>
                  {target.data?.configured && target.data.public_url ? (
                    <span className="font-mono text-sm font-semibold text-indigo-600 dark:text-indigo-400">
                      {target.data.public_url}
                    </span>
                  ) : (
                    <span className="text-sm italic text-amber-600 dark:text-amber-400">
                      Not configured (deploy the application or enter URL below)
                    </span>
                  )}
                </div>
                <p className="mt-1 text-xs text-slate-500">
                  Health check requests are sent to: <code className="font-mono">{target.data?.public_url || "http://localhost:PORT"} + path</code>
                </p>
              </div>

              {!editingTarget ? (
                <Button variant="secondary" onClick={() => setEditingTarget(true)}>
                  <Pencil className="h-3.5 w-3.5" />
                  Configure URL
                </Button>
              ) : (
                <form onSubmit={handleSaveTarget} className="flex items-center gap-2">
                  <input
                    type="url"
                    value={targetUrlInput}
                    onChange={(e) => setTargetUrlInput(e.target.value)}
                    placeholder="http://localhost:9100"
                    required
                    className="input-text text-sm font-mono w-64"
                  />
                  <Button type="submit" loading={savingTarget} className="text-xs">
                    Save
                  </Button>
                  <Button variant="ghost" type="button" onClick={() => setEditingTarget(false)} className="text-xs">
                    Cancel
                  </Button>
                </form>
              )}
            </div>
          </Card>
        )}

        {/* Endpoints Table Card */}
        <Card padded={false} title="Monitored Endpoints">
          <DataState
            loading={(projects.loading || eps.loading) && !eps.data}
            error={projects.error ?? eps.error}
            onRetry={eps.reload}
          >
            {!project ? (
              <EmptyState title="No applications" message="Create an application first." />
            ) : eps.data && eps.data.length === 0 ? (
              <EmptyState
                title="No endpoints registered"
                message="Add an endpoint such as GET / or GET /health to monitor availability."
                action={
                  <Button onClick={() => setForm({ ...blank })}>
                    <Plus className="h-4 w-4" />
                    Add first endpoint
                  </Button>
                }
              />
            ) : (
              <Table head={["Endpoint", "Interval", "Availability", "Checks (Pass / Fail)", "Avg Response", "Latest Result", ""]}>
                {eps.data?.map((e) => {
                  const isSel = selected === e.id;
                  const total = e.stats?.checks ?? 0;
                  const passes = e.stats?.successful_checks ?? (total - (e.stats?.failures ?? 0));
                  const fails = e.stats?.failed_checks ?? (e.stats?.failures ?? 0);

                  return (
                    <tr
                      key={e.id}
                      className={isSel ? "bg-indigo-50/60 dark:bg-indigo-950/30" : "hover:bg-slate-50 dark:hover:bg-slate-800/50"}
                    >
                      <td className="td">
                        <button
                          className="text-left font-mono text-indigo-600 dark:text-indigo-400 hover:underline flex items-center gap-2"
                          onClick={() => setSelected(e.id)}
                        >
                          <Pill>{e.method}</Pill>
                          <span>{e.path}</span>
                        </button>
                        {!e.enabled && <Pill color="yellow">paused</Pill>}
                      </td>
                      <td className="td text-slate-600 dark:text-slate-400">{e.interval_seconds}s</td>
                      <td className="td font-medium">{pct(e.stats?.uptime_percent)}</td>
                      <td className="td text-xs">
                        <span className="text-emerald-600 dark:text-emerald-400 font-medium">{passes} pass</span>
                        {" / "}
                        <span className="text-red-500 font-medium">{fails} fail</span>
                      </td>
                      <td className="td text-slate-600 dark:text-slate-400">{ms(e.stats?.avg_response_ms)}</td>
                      <td className="td">
                        {e.stats?.last_checked_at ? (
                          <div className="flex items-center gap-1.5">
                            {e.stats.last_ok ? (
                              <CheckCircle2 className="h-4 w-4 text-emerald-500" />
                            ) : (
                              <XCircle className="h-4 w-4 text-red-500" />
                            )}
                            <Pill color={e.stats.last_ok ? "green" : "red"}>
                              {e.stats.last_status_code ?? "error"}
                            </Pill>
                            <span className="text-xs text-slate-500">
                              {fmtDate(e.stats.last_checked_at)}
                            </span>
                          </div>
                        ) : (
                          <span className="text-slate-400 text-xs italic">Pending first check</span>
                        )}
                      </td>
                      <td className="td text-right whitespace-nowrap">
                        <Button
                          variant="ghost"
                          aria-label="Edit endpoint"
                          onClick={() =>
                            setForm({
                              id: e.id,
                              method: e.method,
                              path: e.path,
                              interval_seconds: e.interval_seconds,
                              enabled: e.enabled,
                            })
                          }
                        >
                          <Pencil className="h-4 w-4" />
                        </Button>
                        <Button variant="ghost" aria-label="Delete endpoint" onClick={() => setDel(e)}>
                          <Trash2 className="h-4 w-4 text-red-500" />
                        </Button>
                      </td>
                    </tr>
                  );
                })}
              </Table>
            )}
          </DataState>
        </Card>

        {/* Selected Endpoint Details & History */}
        {selected && (
          <div className="space-y-4">
            <div className="flex items-center justify-between">
              <h3 className="text-base font-semibold text-slate-900 dark:text-slate-100">
                Endpoint Check History & Metrics
              </h3>
              <div className="w-44">
                <Select
                  aria-label="Time range"
                  value={hours}
                  onChange={(e) => setHours(e.target.value)}
                  options={RANGES}
                />
              </div>
            </div>

            <div className="grid gap-6 lg:grid-cols-2">
              <MetricChart
                title={`Response Time (${hours}h)`}
                unit=" ms"
                data={checks.data?.checks
                  .filter((c) => c.response_ms !== null)
                  .map((c) => ({ t: c.t, value: c.response_ms as number }))}
                emptyHint="No check response times recorded in this time range."
              />

              <Card title="Health-Check History" padded={false}>
                {!checks.data || checks.data.checks.length === 0 ? (
                  <EmptyState title="No history" message={`No health checks recorded in the last ${hours} hour(s).`} />
                ) : (
                  <div className="max-h-72 overflow-y-auto">
                    <Table head={["Timestamp", "Result", "HTTP Status", "Response Time", "Error"]}>
                      {[...checks.data.checks].reverse().slice(0, 100).map((c, i) => (
                        <tr key={i}>
                          <td className="td text-xs text-slate-500">{fmtDate(c.t)}</td>
                          <td className="td">
                            <Pill color={c.ok ? "green" : "red"}>{c.ok ? "healthy" : "failed"}</Pill>
                          </td>
                          <td className="td font-mono text-xs">{c.status_code ?? "—"}</td>
                          <td className="td font-mono text-xs">{ms(c.response_ms)}</td>
                          <td className="td text-xs text-red-500 truncate max-w-xs">{c.error ?? "—"}</td>
                        </tr>
                      ))}
                    </Table>
                  </div>
                )}
              </Card>
            </div>
          </div>
        )}
      </div>

      {/* Modal Add / Edit Endpoint */}
      <Modal open={!!form} onClose={() => setForm(null)} title={form?.id ? "Edit endpoint" : "Add endpoint"}>
        {form && (
          <form onSubmit={save} className="space-y-4">
            <Select
              label="Method"
              value={form.method}
              onChange={(e) => setForm({ ...form, method: e.target.value })}
              options={[
                { value: "GET", label: "GET" },
                { value: "HEAD", label: "HEAD" },
              ]}
            />
            <TextInput
              label="Path"
              value={form.path}
              onChange={(e) => setForm({ ...form, path: e.target.value })}
              required
              error={pathErr}
              placeholder="/health or /"
            />
            <TextInput
              label="Interval (seconds)"
              type="number"
              min={15}
              max={3600}
              value={form.interval_seconds}
              onChange={(e) => setForm({ ...form, interval_seconds: Number(e.target.value) })}
              required
            />
            <label className="flex items-center gap-2 text-sm text-slate-700 dark:text-slate-300">
              <input
                type="checkbox"
                checked={form.enabled}
                onChange={(e) => setForm({ ...form, enabled: e.target.checked })}
              />
              Enable scheduled health checks
            </label>
            <div className="flex justify-end gap-2 pt-2">
              <Button variant="secondary" type="button" onClick={() => setForm(null)}>
                Cancel
              </Button>
              <Button type="submit" loading={busy}>
                Save Endpoint
              </Button>
            </div>
          </form>
        )}
      </Modal>

      {/* Confirm Delete Dialog */}
      <ConfirmDialog
        open={!!del}
        danger
        loading={busy}
        title="Delete endpoint"
        confirmLabel="Delete"
        onCancel={() => setDel(null)}
        onConfirm={remove}
        message={
          <>
            Delete endpoint <code className="font-mono">{del?.method} {del?.path}</code> and all associated health check history?
          </>
        }
      />
    </>
  );
}
