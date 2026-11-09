import { FormEvent, useState } from "react";
import { Link, Navigate, useNavigate } from "react-router-dom";
import AuthShell from "../../components/layout/AuthShell";
import { Button, TextInput } from "../../components/common/ui";
import { useAuth } from "../../context/AuthContext";
import { toApiError } from "../../services/api";
import { passwordProblem } from "../../utils/format";

export default function RegisterPage() {
  const { user, register } = useAuth();
  const nav = useNavigate();
  const [f, setF] = useState({ full_name: "", email: "", password: "", confirm_password: "" });
  const [error, setError] = useState<string | null>(null); const [busy, setBusy] = useState(false);
  if (user) return <Navigate to="/" replace />;
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement>) => setF({ ...f, [k]: e.target.value });
  const pwErr = f.password ? passwordProblem(f.password) : null;
  const mismatch = f.confirm_password && f.confirm_password !== f.password ? "Passwords do not match" : null;

  const submit = async (e: FormEvent) => {
    e.preventDefault(); setError(null);
    if (pwErr || mismatch) return;
    setBusy(true);
    try { await register({ ...f, email: f.email.trim() }); nav("/", { replace: true }); }
    catch (err) { setError(toApiError(err).message); } finally { setBusy(false); }
  };
  return (
    <AuthShell title="Create your account" subtitle="Deploy and monitor your applications from one place."
      footer={<>Already registered? <Link to="/login" className="font-medium text-indigo-600">Sign in</Link></>}>
      <form onSubmit={submit} className="space-y-4">
        {error && <div role="alert" className="rounded-lg bg-red-50 p-3 text-sm text-red-700 dark:bg-red-950 dark:text-red-300">{error}</div>}
        <TextInput label="Full name" value={f.full_name} onChange={set("full_name")} required minLength={2} autoComplete="name" />
        <TextInput label="Email" type="email" value={f.email} onChange={set("email")} required autoComplete="email" />
        <TextInput label="Password" type="password" value={f.password} onChange={set("password")} required autoComplete="new-password" error={pwErr} hint="At least 10 characters with upper-case, lower-case and a digit" />
        <TextInput label="Confirm password" type="password" value={f.confirm_password} onChange={set("confirm_password")} required autoComplete="new-password" error={mismatch} />
        <Button type="submit" loading={busy} className="w-full">Create account</Button>
      </form>
    </AuthShell>
  );
}
