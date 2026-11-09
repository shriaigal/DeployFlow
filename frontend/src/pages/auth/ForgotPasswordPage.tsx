import { FormEvent, useState } from "react";
import { Link } from "react-router-dom";
import AuthShell from "../../components/layout/AuthShell";
import { Button, TextInput } from "../../components/common/ui";
import { authApi } from "../../services/endpoints";
import { toApiError } from "../../services/api";

export default function ForgotPasswordPage() {
  const [email, setEmail] = useState(""); const [sent, setSent] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null); const [busy, setBusy] = useState(false);
  const submit = async (e: FormEvent) => {
    e.preventDefault(); setBusy(true); setError(null);
    try { setSent((await authApi.forgot(email.trim())).message); } catch (err) { setError(toApiError(err).message); } finally { setBusy(false); }
  };
  return (
    <AuthShell title="Reset your password" subtitle="Enter your account e-mail and we will issue a reset link." footer={<Link to="/login" className="font-medium text-indigo-600">Back to sign in</Link>}>
      {sent ? (
        <div className="space-y-3 text-sm">
          <div role="status" className="rounded-lg bg-emerald-50 p-3 text-emerald-700 dark:bg-emerald-950 dark:text-emerald-300">{sent}</div>
          <p className="text-slate-500">E-mail delivery is not integrated in this version. On a self-hosted install the administrator can find the link in the backend log when <code>LOG_RESET_LINKS=true</code>.</p>
        </div>
      ) : (
        <form onSubmit={submit} className="space-y-4">
          {error && <div role="alert" className="rounded-lg bg-red-50 p-3 text-sm text-red-700 dark:bg-red-950 dark:text-red-300">{error}</div>}
          <TextInput label="Email" type="email" value={email} onChange={(e) => setEmail(e.target.value)} required autoComplete="email" />
          <Button type="submit" loading={busy} className="w-full">Send reset link</Button>
        </form>
      )}
    </AuthShell>
  );
}
