import { Link, useParams } from "react-router-dom";
import { securityApi } from "../../services/endpoints";
import { useFetch } from "../../hooks/useFetch";
import { Card, DataState, EmptyState, PageHeader, Pill, Table } from "../../components/common/ui";
import SeverityCounts from "../../components/security/SeverityBar";
import { fmtDate } from "../../utils/format";

const COLOR: Record<string, "red" | "yellow" | "blue" | "gray"> = { CRITICAL: "red", HIGH: "red", MEDIUM: "yellow", LOW: "blue" };
const ORDER = ["CRITICAL", "HIGH", "MEDIUM", "LOW", "UNKNOWN"];

export default function SecurityReportPage() {
  const { id = "" } = useParams();
  const { data: r, loading, error, reload } = useFetch(() => securityApi.get(id), [id]);
  const vulns = (r?.report?.Results ?? []).flatMap((res) => (res.Vulnerabilities ?? []).map((v) => ({ ...v, target: res.Target ?? "" })))
    .sort((a, b) => ORDER.indexOf(a.Severity ?? "UNKNOWN") - ORDER.indexOf(b.Severity ?? "UNKNOWN"));
  return (
    <DataState loading={loading} error={error} onRetry={reload}>
      {r && (<>
        <PageHeader title={`${r.project_name} · v${r.version}`} subtitle={`Scanned ${fmtDate(r.created_at)}`} actions={<Link to="/security" className="btn-secondary">Back to reports</Link>} />
        <div className="mb-5 flex flex-wrap items-center gap-3"><SeverityCounts {...r} /><Pill color={r.policy_passed ? "green" : "red"}>policy {r.policy_passed ? "passed" : "failed"}</Pill></div>
        <Card title={`Vulnerabilities (${vulns.length})`} padded={false}>
          {vulns.length === 0 ? <EmptyState title="No vulnerability details" message="The stored report contains no vulnerability entries." /> : (
            <Table head={["Severity", "ID", "Package", "Installed", "Fixed in", "Title"]}>{vulns.slice(0, 300).map((v, i) => (
              <tr key={i}><td className="td"><Pill color={COLOR[v.Severity ?? ""] ?? "gray"}>{v.Severity ?? "UNKNOWN"}</Pill></td><td className="td font-mono">{v.VulnerabilityID}</td><td className="td">{v.PkgName}</td><td className="td font-mono">{v.InstalledVersion}</td><td className="td font-mono">{v.FixedVersion || "—"}</td><td className="td max-w-xs truncate" title={v.Title}>{v.Title}</td></tr>))}</Table>)}
          {vulns.length > 300 && <p className="px-4 py-3 text-xs text-slate-500">Showing the first 300 of {vulns.length}.</p>}
        </Card>
      </>)}
    </DataState>
  );
}
