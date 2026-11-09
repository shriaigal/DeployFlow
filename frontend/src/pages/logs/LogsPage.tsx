import { useState } from "react";
import { FileText } from "lucide-react";
import { logsApi, projectsApi } from "../../services/endpoints";
import { useFetch } from "../../hooks/useFetch";
import { useDebounce } from "../../hooks/useDebounce";
import { Card, DataState, EmptyState, PageHeader, Pagination, Select, Table, Tabs, TextInput } from "../../components/common/ui";
import LogViewer from "../../components/logs/LogViewer";
import { fmtDate } from "../../utils/format";

type Tab = "application" | "build" | "deployment" | "system";
const SOURCES: Record<Exclude<Tab, "system">, string> = { application: "app", build: "build,jenkins,docker", deployment: "deploy" };

export default function LogsPage() {
  const [tab, setTab] = useState<Tab>("build"); const [project, setProject] = useState(""); const [level, setLevel] = useState("");
  const [q, setQ] = useState(""); const dq = useDebounce(q); const [offset, setOffset] = useState(0); const limit = 50;
  const projects = useFetch(() => projectsApi.list({ limit: 100 }), []);
  const logs = useFetch(() => (tab === "system" ? Promise.resolve(null) : logsApi.list({ source: SOURCES[tab], level: level || undefined, q: dq, project_id: project || undefined, limit, offset })), [tab, level, dq, project, offset], 15000);
  const sys = useFetch(() => (tab === "system" ? logsApi.system({ limit, offset }) : Promise.resolve(null)), [tab, offset], 15000);
  const reset = () => setOffset(0);
  const cur = tab === "system" ? sys : logs;

  return (
    <>
      <PageHeader title="Logs" subtitle="Search and filter logs from your deployments." />
      <Tabs value={tab} onChange={(t) => { setTab(t); reset(); }} tabs={[{ id: "build", label: "Build logs" }, { id: "deployment", label: "Deployment logs" }, { id: "application", label: "Application logs" }, { id: "system", label: "System logs" }]} />
      {tab !== "system" && (
        <div className="mb-4 grid gap-3 sm:grid-cols-3">
          <TextInput label="" aria-label="Search" placeholder="Search messages…" value={q} onChange={(e) => { setQ(e.target.value); reset(); }} />
          <Select aria-label="Application" value={project} onChange={(e) => { setProject(e.target.value); reset(); }} options={[{ value: "", label: "All applications" }, ...(projects.data?.items ?? []).map((p) => ({ value: p.id, label: p.name }))]} />
          <Select aria-label="Severity" value={level} onChange={(e) => { setLevel(e.target.value); reset(); }} options={[{ value: "", label: "All severities" }, ...["DEBUG", "INFO", "WARN", "ERROR"].map((l) => ({ value: l, label: l }))]} />
        </div>
      )}
      <Card padded={false}>
        <DataState loading={cur.loading && !cur.data} error={cur.error && !cur.data ? cur.error : null} onRetry={cur.reload}>
          {tab === "system" ? (
            sys.data && sys.data.items.length === 0 ? <EmptyState icon={<FileText className="h-9 w-9" />} title="No system events" /> : sys.data && (
              <><Table head={["Time", "Action", "Resource", "IP address"]}>{sys.data.items.map((a) => (
                <tr key={a.id}><td className="td whitespace-nowrap">{fmtDate(a.created_at)}</td><td className="td font-mono">{a.action}</td><td className="td">{a.resource_type ?? "—"}</td><td className="td">{a.ip_address ?? "—"}</td></tr>))}</Table>
                <Pagination total={sys.data.total} limit={limit} offset={offset} onChange={setOffset} /></>)
          ) : logs.data && logs.data.items.length === 0 ? (
            <EmptyState icon={<FileText className="h-9 w-9" />} title="No log lines" message={dq || level || project ? "No lines match these filters." : "No logs of this kind have been recorded yet."} />
          ) : logs.data && (
            <div className="p-3"><LogViewer showProject lines={logs.data.items} /><Pagination total={logs.data.total} limit={limit} offset={offset} onChange={setOffset} /></div>
          )}
        </DataState>
      </Card>
    </>
  );
}
