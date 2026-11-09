import { FormEvent, useState } from "react";
import { Link, Navigate, useLocation, useNavigate } from "react-router-dom";
import AuthShell from "../../components/layout/AuthShell";
import { Button, TextInput } from "../../components/common/ui";
import { useAuth } from "../../context/AuthContext";
import { toApiError } from "../../services/api";

export default function LoginPage() {
  const { user, login } = useAuth();
  const nav = useNavigate();
  const from = (useLocation().state as { from?: string } | null)?.from ?? "/";
  const [email, setEmail] = useState(""); const [password, setPassword] = useState("");
  const [error, setError] = useState<string | null>(null); const [busy, setBusy] = useState(false);
  if (user) return <Navigate to={from} replace />;

  const submit = async (e: FormEvent) => {
    e.preventDefault(); setError(null); setBusy(true);
    try { await login(email.trim(), password); nav(from, { replace: true }); }
    catch (err) { setError(toApiError(err).message); } finally { setBusy(false); }
  };
  return (
    <AuthShell title="Sign in" subtitle="Welcome back. Sign in to manage your deployments."
      footer={<>New to DeployFlow? <Link to="/register" className="font-medium text-indigo-600">Create an account</Link></>}>
      <form onSubmit={submit} className="space-y-4" noValidate={false}>
        {error && <div role="alert" className="rounded-lg bg-red-50 p-3 text-sm text-red-700 dark:bg-red-950 dark:text-red-300">{error}</div>}
        <TextInput label="Email" type="email" value={email} onChange={(e) => setEmail(e.target.value)} required autoComplete="email" />
        <TextInput label="Password" type="password" value={password} onChange={(e) => setPassword(e.target.value)} required autoComplete="current-password" />
        <div className="text-right text-sm"><Link to="/forgot-password" className="text-indigo-600">Forgot password?</Link></div>
        <Button type="submit" loading={busy} className="w-full">Sign in</Button>
      </form>
    </AuthShell>
  );
}
