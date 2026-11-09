import { FormEvent, useEffect, useState } from "react";
import { Github, LogOut } from "lucide-react";
import { useNavigate } from "react-router-dom";
import { authApi, projectsApi, settingsApi } from "../../services/endpoints";
import { tokenStore, toApiError } from "../../services/api";
import { useAuth } from "../../context/AuthContext";
import { useToast } from "../../context/ToastContext";
import { useFetch } from "../../hooks/useFetch";
import { Button, Card, DataState, EmptyState, PageHeader, Pill, Select, Tabs, TextInput } from "../../components/common/ui";
import EnvVarsEditor from "../../components/applications/EnvVarsEditor";
import type { NotificationPrefs } from "../../types";
import { passwordProblem } from "../../utils/format";

type Tab = "profile" | "account" | "github" | "environment" | "notifications" | "security";

function Profile() {
  const { user, setUser } = useAuth(); const toast = useToast();
  const [name, setName] = useState(user?.full_name ?? ""); const [busy, setBusy] = useState(false);
  const save = async (e: FormEvent) => { e.preventDefault(); setBusy(true); try { setUser(await authApi.updateMe(name.trim())); toast("success", "Profile updated"); } catch (err) { toast("error", toApiError(err).message); } finally { setBusy(false); } };
  return (
    <Card title="Profile" className="max-w-xl"><form onSubmit={save} className="space-y-4">
      <TextInput label="Full name" value={name} onChange={(e) => setName(e.target.value)} required minLength={2} />
      <TextInput label="Email" value={user?.email ?? ""} disabled hint="E-mail cannot be changed in this version" /><TextInput label="Role" value={user?.role ?? ""} disabled />
      <Button type="submit" loading={busy}>Save profile</Button></form></Card>
  );
}
function Account() {
  const toast = useToast(); const [cur, setCur] = useState(""); const [pw, setPw] = useState(""); const [pw2, setPw2] = useState(""); const [busy, setBusy] = useState(false);
  const err = pw ? passwordProblem(pw) : null; const mismatch = pw2 && pw !== pw2 ? "Passwords do not match" : null;
  const save = async (e: FormEvent) => {
    e.preventDefault(); if (err || mismatch) return; setBusy(true);
    try { const t = await authApi.changePassword({ current_password: cur, new_password: pw }); tokenStore.set(t.access_token, t.refresh_token); toast("success", "Password changed. Other sessions were signed out."); setCur(""); setPw(""); setPw2(""); }
    catch (e2) { toast("error", toApiError(e2).message); } finally { setBusy(false); }
  };
  return (
    <Card title="Change password" className="max-w-xl"><form onSubmit={save} className="space-y-4">
      <TextInput label="Current password" type="password" value={cur} onChange={(e) => setCur(e.target.value)} required autoComplete="current-password" />
      <TextInput label="New password" type="password" value={pw} onChange={(e) => setPw(e.target.value)} required autoComplete="new-password" error={err} />
      <TextInput label="Confirm new password" type="password" value={pw2} onChange={(e) => setPw2(e.target.value)} required autoComplete="new-password" error={mismatch} />
      <Button type="submit" loading={busy}>Change password</Button></form></Card>
  );
}
function GithubTab() {
  const { data, loading, error, reload } = useFetch(settingsApi.github, []);
  return (
    <Card title="GitHub connection" className="max-w-xl"><DataState loading={loading} error={error} onRetry={reload}>
      {data && <div className="space-y-3 text-sm">
        <div className="flex items-center gap-2"><Github className="h-5 w-5" />{data.connections.length ? data.connections.map((c) => <Pill key={c.id} color="green">{c.account_login}</Pill>) : <Pill color="yellow">Not connected</Pill>}</div>
        <dl className="grid grid-cols-[auto,1fr] gap-x-6 gap-y-2"><dt className="text-slate-500">GitHub App configured on server</dt><dd>{data.github_app_configured ? "Yes" : "No"}</dd>
          <dt className="text-slate-500">Webhook secret configured</dt><dd>{data.webhook_secret_configured ? "Yes" : "No"}</dd>
          <dt className="text-slate-500">App install flow</dt><dd>{data.install_flow_implemented ? "Available" : "Not implemented yet"}</dd></dl>
        {!data.install_flow_implemented && <p className="rounded-lg bg-amber-50 p-3 text-xs text-amber-800 dark:bg-amber-950 dark:text-amber-200">Connecting a GitHub account (installing the GitHub App) is not implemented in this version, so no Connect button is offered. Push webhooks can still be received once a webhook secret is configured.</p>}
      </div>}</DataState></Card>
  );
}
function EnvTab() {
  const projects = useFetch(() => projectsApi.list({ limit: 100 }), []); const [id, setId] = useState("");
  useEffect(() => { if (!id && projects.data?.items[0]) setId(projects.data.items[0].id); }, [projects.data, id]);
  return (
    <Card title="Application environment variables"><DataState loading={projects.loading} error={projects.error} onRetry={projects.reload}>
      {projects.data && projects.data.items.length === 0 ? <EmptyState title="No applications" message="Create an application to manage its variables." /> : (
        <div className="space-y-4"><div className="max-w-xs"><Select label="Application" value={id} onChange={(e) => setId(e.target.value)} options={(projects.data?.items ?? []).map((p) => ({ value: p.id, label: `${p.name} (${p.environment})` }))} /></div>{id && <EnvVarsEditor projectId={id} />}</div>)}
    </DataState></Card>
  );
}
function NotificationsTab() {
  const toast = useToast(); const { data, loading, error, reload } = useFetch(settingsApi.prefs, []);
  const [p, setP] = useState<NotificationPrefs | null>(null); const [busy, setBusy] = useState(false);
  useEffect(() => { if (data) setP(data); }, [data]);
  const save = async (e: FormEvent) => { e.preventDefault(); if (!p) return; setBusy(true); try { setP(await settingsApi.savePrefs(p)); toast("success", "Preferences saved"); } catch (err) { toast("error", toApiError(err).message); } finally { setBusy(false); } };
  const toggles: [keyof NotificationPrefs, string][] = [["deployment_failure", "Deployment failure"], ["deployment_success", "Deployment success"], ["application_down", "Application unavailable"], ["high_cpu", "High CPU usage"], ["high_memory", "High memory usage"], ["security_findings", "Security findings"]];
  return (
    <Card title="Notification settings" className="max-w-xl"><DataState loading={loading} error={error} onRetry={reload}>{p && (
      <form onSubmit={save} className="space-y-4">
        {toggles.map(([k, label]) => <label key={k} className="flex items-center justify-between text-sm">{label}<input type="checkbox" checked={p[k] as boolean} onChange={(e) => setP({ ...p, [k]: e.target.checked })} /></label>)}
        <div className="grid gap-4 sm:grid-cols-2">
          <TextInput label="CPU threshold (%)" type="number" min={1} max={100} value={p.cpu_threshold_percent} onChange={(e) => setP({ ...p, cpu_threshold_percent: Number(e.target.value) })} />
          <TextInput label="Memory threshold (%)" type="number" min={1} max={100} value={p.memory_threshold_percent} onChange={(e) => setP({ ...p, memory_threshold_percent: Number(e.target.value) })} /></div>
        <label className="flex items-center justify-between text-sm">E-mail notifications<input type="checkbox" checked={p.email_enabled} onChange={(e) => setP({ ...p, email_enabled: e.target.checked })} /></label>
        <p className="text-xs text-slate-500">Preferences are stored now. Alert generation and e-mail delivery are not implemented yet, so these settings have no effect until they are.</p>
        <Button type="submit" loading={busy}>Save preferences</Button></form>)}</DataState></Card>
  );
}
function SecurityTab() {
  const { logout } = useAuth(); const nav = useNavigate();
  return (
    <Card title="Security" className="max-w-xl"><div className="space-y-4 text-sm">
      <p>Your session uses a short-lived access token held in memory and a refresh token held for this browser tab only. Changing your password signs out every other session.</p>
      <Button variant="secondary" onClick={async () => { await logout(); nav("/login"); }}><LogOut className="h-4 w-4" />Sign out of this session</Button></div></Card>
  );
}

export default function SettingsPage() {
  const [tab, setTab] = useState<Tab>("profile");
  return (
    <>
      <PageHeader title="Settings" />
      <Tabs value={tab} onChange={setTab} tabs={[{ id: "profile", label: "Profile" }, { id: "account", label: "Account" }, { id: "github", label: "GitHub" }, { id: "environment", label: "Environment variables" }, { id: "notifications", label: "Notifications" }, { id: "security", label: "Security" }]} />
      {tab === "profile" && <Profile />}{tab === "account" && <Account />}{tab === "github" && <GithubTab />}
      {tab === "environment" && <EnvTab />}{tab === "notifications" && <NotificationsTab />}{tab === "security" && <SecurityTab />}
    </>
  );
}
