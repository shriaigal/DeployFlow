import { useState } from "react";
import { Eye, EyeOff, Plus, Trash2 } from "lucide-react";
import { projectsApi } from "../../services/endpoints";
import { toApiError } from "../../services/api";
import { useFetch } from "../../hooks/useFetch";
import { useToast } from "../../context/ToastContext";
import { Button, ConfirmDialog, DataState, EmptyState, Table, TextInput } from "../common/ui";

/** Values are write-only: the API never returns them. Inputs are masked by default with a local reveal toggle. */
export default function EnvVarsEditor({ projectId }: { projectId: string }) {
  const toast = useToast();
  const { data, loading, error, reload } = useFetch(() => projectsApi.env(projectId), [projectId]);
  const [name, setName] = useState(""); const [value, setValue] = useState(""); const [show, setShow] = useState(false);
  const [saving, setSaving] = useState(false); const [del, setDel] = useState<string | null>(null);

  const save = async (e: React.FormEvent) => {
    e.preventDefault(); setSaving(true);
    try { await projectsApi.setEnv(projectId, name.trim(), value); toast("success", `${name.trim()} saved`); setName(""); setValue(""); reload(); }
    catch (err) { toast("error", toApiError(err).message); } finally { setSaving(false); }
  };
  const remove = async () => {
    if (!del) return;
    try { await projectsApi.deleteEnv(projectId, del); toast("success", `${del} deleted`); setDel(null); reload(); }
    catch (err) { toast("error", toApiError(err).message); }
  };

  return (
    <div className="space-y-4">
      <form onSubmit={save} className="grid gap-3 sm:grid-cols-[1fr,1.4fr,auto] sm:items-end">
        <TextInput label="Name" value={name} onChange={(e) => setName(e.target.value)} placeholder="DATABASE_URL" required pattern="[A-Za-z_][A-Za-z0-9_]*" maxLength={64} autoComplete="off" />
        <div className="relative">
          <TextInput label="Value" type={show ? "text" : "password"} value={value} onChange={(e) => setValue(e.target.value)} required autoComplete="new-password" maxLength={4096} />
          <button type="button" className="absolute right-2 top-[30px] text-slate-400 hover:text-slate-600" onClick={() => setShow(!show)} aria-label={show ? "Hide value" : "Show value"}>{show ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}</button>
        </div>
        <Button type="submit" loading={saving}><Plus className="h-4 w-4" />Set variable</Button>
      </form>
      <p className="text-xs text-slate-500">Values are encrypted at rest and never shown again after saving. Setting an existing name overwrites it.</p>
      <DataState loading={loading} error={error} onRetry={reload}>
        {data && data.variables.length === 0 ? <EmptyState title="No variables" message={`No environment variables are set for the ${data.environment} environment.`} /> : (
          <Table head={["Name", "Value", ""]}>
            {data?.variables.map((v) => (
              <tr key={v.name}><td className="td font-mono">{v.name}</td><td className="td font-mono text-slate-400">{v.masked_value}</td>
                <td className="td text-right"><Button variant="ghost" onClick={() => setDel(v.name)} aria-label={`Delete ${v.name}`}><Trash2 className="h-4 w-4 text-red-500" /></Button></td></tr>
            ))}
          </Table>
        )}
      </DataState>
      <ConfirmDialog open={!!del} danger title="Delete variable" confirmLabel="Delete" message={<>Delete <code className="font-mono">{del}</code>? Running deployments keep their current value until redeployed.</>} onConfirm={remove} onCancel={() => setDel(null)} />
    </div>
  );
}
