import { FormEvent, useEffect, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { projectsApi } from "../../services/endpoints";
import { toApiError } from "../../services/api";
import { useFetch } from "../../hooks/useFetch";
import { useToast } from "../../context/ToastContext";
import { Button, Card, DataState, PageHeader, Select, TextArea, TextInput } from "../../components/common/ui";
import { FRAMEWORKS, type Environment } from "../../types";
import { NAME_RE } from "../../utils/format";

export default function EditApplicationPage() {
  const { id = "" } = useParams(); const nav = useNavigate(); const toast = useToast();
  const { data: p, loading, error, reload } = useFetch(() => projectsApi.get(id), [id]);
  const [name, setName] = useState(""); const [description, setDescription] = useState(""); const [environment, setEnvironment] = useState<Environment>("dev"); const [framework, setFramework] = useState("");
  const [busy, setBusy] = useState(false);
  useEffect(() => { if (p) { setName(p.name); setDescription(p.description ?? ""); setEnvironment(p.environment); setFramework(p.detected_framework ?? ""); } }, [p]);
  const nameErr = name && !NAME_RE.test(name) ? "Use lowercase letters, digits and hyphens" : null;

  const submit = async (e: FormEvent) => {
    e.preventDefault(); if (nameErr) return; setBusy(true);
    try { await projectsApi.update(id, { name, description, environment, ...(framework ? { framework } : {}) }); toast("success", "Application updated"); nav(`/applications/${id}`); }
    catch (err) { toast("error", toApiError(err).message); } finally { setBusy(false); }
  };
  return (
    <DataState loading={loading} error={error} onRetry={reload}>
      <PageHeader title="Edit application" subtitle={p?.name} />
      <Card className="max-w-2xl">
        <form onSubmit={submit} className="space-y-4">
          <TextInput label="Application name" value={name} onChange={(e) => setName(e.target.value)} required error={nameErr} maxLength={63} />
          <TextArea label="Description" value={description} onChange={(e) => setDescription(e.target.value)} maxLength={500} />
          <div className="grid gap-4 sm:grid-cols-2">
            <Select label="Environment" value={environment} onChange={(e) => setEnvironment(e.target.value as Environment)} options={[{ value: "dev", label: "Development" }, { value: "prod", label: "Production" }]} />
            <Select label="Framework" value={framework} onChange={(e) => setFramework(e.target.value)} options={[{ value: "", label: "Keep current" }, ...FRAMEWORKS.map((f) => ({ value: f, label: f }))]} />
          </div>
          <p className="text-xs text-slate-500">Environment variables are stored per environment. Changing the environment switches which set is used.</p>
          <div className="flex justify-end gap-2"><Button variant="secondary" type="button" onClick={() => nav(-1)}>Cancel</Button><Button type="submit" loading={busy}>Save changes</Button></div>
        </form>
      </Card>
    </DataState>
  );
}
