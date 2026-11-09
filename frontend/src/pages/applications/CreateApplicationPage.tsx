import { FormEvent, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { FileArchive, Github } from "lucide-react";
import { projectsApi } from "../../services/endpoints";
import { toApiError } from "../../services/api";
import { useToast } from "../../context/ToastContext";
import { Button, Card, PageHeader, Select, Tabs, TextArea, TextInput } from "../../components/common/ui";
import { FRAMEWORKS, type Environment } from "../../types";
import { NAME_RE, parseGithubUrl } from "../../utils/format";

const MAX_MB = 50; // mirrors the backend default MAX_UPLOAD_MB; the backend remains the authority

export default function CreateApplicationPage() {
  const nav = useNavigate(); const toast = useToast();
  const [mode, setMode] = useState<"github" | "zip">("github");
  const [name, setName] = useState(""); const [description, setDescription] = useState("");
  const [environment, setEnvironment] = useState<Environment>("dev");
  const [framework, setFramework] = useState(""); const [url, setUrl] = useState(""); const [branch, setBranch] = useState("main");
  const [file, setFile] = useState<File | null>(null); const [busy, setBusy] = useState(false);
  const fileRef = useRef<HTMLInputElement>(null);

  const nameErr = name && !NAME_RE.test(name) ? "Use lowercase letters, digits and hyphens (e.g. student-app)" : null;
  const gh = url ? parseGithubUrl(url) : null;
  const urlErr = url && !gh ? "Enter a URL like https://github.com/owner/repository" : null;
  const fileErr = file && !file.name.toLowerCase().endsWith(".zip") ? "Only .zip files are accepted" : file && file.size > MAX_MB * 1048576 ? `File exceeds ${MAX_MB} MB` : null;

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (nameErr || !name) return;
    setBusy(true);
    try {
      let id: string;
      if (mode === "github") {
        if (!gh) return setBusy(false);
        id = (await projectsApi.createGithub({ name, description, environment, framework: framework || undefined, owner: gh.owner, repo: gh.repo, branch: branch.trim() || "main" })).id;
      } else {
        if (!file || fileErr) return setBusy(false);
        const r = await projectsApi.uploadZip(name, environment, file);
        id = r.project_id;
        toast(r.status === "ready" ? "success" : "info", r.status === "ready" ? `Detected ${r.analysis.framework}` : "Upload accepted, but the framework could not be detected. Review it on the application page.");
      }
      toast("success", "Application created");
      nav(`/applications/${id}`);
    } catch (err) { toast("error", toApiError(err).message); } finally { setBusy(false); }
  };

  return (
    <>
      <PageHeader title="Create application" subtitle="Import source code from GitHub or upload a ZIP archive." />
      <Card className="max-w-2xl">
        <Tabs value={mode} onChange={setMode} tabs={[{ id: "github", label: "GitHub repository" }, { id: "zip", label: "ZIP upload" }]} />
        <form onSubmit={submit} className="space-y-4">
          <TextInput label="Application name" value={name} onChange={(e) => setName(e.target.value)} required error={nameErr} hint="Becomes part of the app's hostname" maxLength={63} />
          <TextArea label="Description (optional)" value={description} onChange={(e) => setDescription(e.target.value)} maxLength={500} />
          {mode === "github" ? (
            <>
              <TextInput label="GitHub repository URL" value={url} onChange={(e) => setUrl(e.target.value)} required error={urlErr} placeholder="https://github.com/owner/repository" type="url" />
              <TextInput label="Branch" value={branch} onChange={(e) => setBranch(e.target.value)} required pattern="[\w./\-]+" />
              <p className="flex items-start gap-2 rounded-lg bg-amber-50 p-3 text-xs text-amber-800 dark:bg-amber-950 dark:text-amber-200"><Github className="mt-0.5 h-4 w-4 shrink-0" />The repository is recorded as <b>unlinked</b>. The GitHub App connection that verifies access and registers the push webhook is not implemented yet.</p>
            </>
          ) : (
            <div>
              <label className="label" htmlFor="zip">Source code (.zip, max {MAX_MB} MB)</label>
              <input id="zip" ref={fileRef} type="file" accept=".zip,application/zip" className="hidden" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
              <button type="button" onClick={() => fileRef.current?.click()} className="flex w-full items-center gap-3 rounded-lg border-2 border-dashed border-slate-300 p-4 text-left text-sm hover:border-indigo-400 dark:border-slate-700">
                <FileArchive className="h-6 w-6 text-slate-400" /><span>{file ? `${file.name} (${(file.size / 1048576).toFixed(1)} MB)` : "Choose a ZIP file"}</span>
              </button>
              {fileErr && <p className="mt-1 text-xs text-red-600" role="alert">{fileErr}</p>}
            </div>
          )}
          <div className="grid gap-4 sm:grid-cols-2">
            <Select label="Environment" value={environment} onChange={(e) => setEnvironment(e.target.value as Environment)} options={[{ value: "dev", label: "Development" }, { value: "prod", label: "Production" }]} />
            {mode === "github"
              ? <Select label="Framework" value={framework} onChange={(e) => setFramework(e.target.value)} options={[{ value: "", label: "Auto-detect later" }, ...FRAMEWORKS.map((f) => ({ value: f, label: f }))]} />
              : <Select label="Framework" disabled value="" onChange={() => undefined} options={[{ value: "", label: "Auto-detected from archive" }]} />}
          </div>
          <div className="flex justify-end gap-2 pt-2"><Button variant="secondary" type="button" onClick={() => nav("/applications")}>Cancel</Button><Button type="submit" loading={busy} disabled={mode === "zip" && !file}>{mode === "zip" ? "Upload & analyze" : "Create application"}</Button></div>
        </form>
      </Card>
    </>
  );
}
