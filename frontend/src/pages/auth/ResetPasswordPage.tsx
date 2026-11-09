import { FormEvent, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import AuthShell from "../../components/layout/AuthShell";
import { Button, TextInput } from "../../components/common/ui";
import { authApi } from "../../services/endpoints";
import { toApiError } from "../../services/api";
import { useToast } from "../../context/ToastContext";
import { passwordProblem } from "../../utils/format";

export default function ResetPasswordPage() {
  const [params] = useSearchParams(); const nav = useNavigate(); const toast = useToast();
  const [token, setToken] = useState(params.get("token") ?? "");
  const [pw, setPw] = useState(""); const [pw2, setPw2] = useState("");
  const [error, setError] = useState<string | null>(null); const [busy, setBusy] = useState(false);
  const pwErr = pw ? passwordProblem(pw) : null; const mismatch = pw2 && pw !== pw2 ? "Passwords do not match" : null;
  const submit = async (e: FormEvent) => {
    e.preventDefault(); if (pwErr || mismatch) return; setBusy(true); setError(null);
    try { await authApi.reset({ token: token.trim(), new_password: pw, confirm_password: pw2 }); toast("success", "Password updated. Please sign in."); nav("/login"); }
    catch (err) { setError(toApiError(err).message); } finally { setBusy(false); }
  };
  return (
    <AuthShell title="Choose a new password" footer={<Link to="/login" className="font-medium text-indigo-600">Back to sign in</Link>}>
      <form onSubmit={submit} className="space-y-4">
        {error && <div role="alert" className="rounded-lg bg-red-50 p-3 text-sm text-red-700 dark:bg-red-950 dark:text-red-300">{error}</div>}
        {!params.get("token") && <TextInput label="Reset token" value={token} onChange={(e) => setToken(e.target.value)} required />}
        <TextInput label="New password" type="password" value={pw} onChange={(e) => setPw(e.target.value)} required autoComplete="new-password" error={pwErr} />
        <TextInput label="Confirm new password" type="password" value={pw2} onChange={(e) => setPw2(e.target.value)} required autoComplete="new-password" error={mismatch} />
        <Button type="submit" loading={busy} className="w-full">Update password</Button>
      </form>
    </AuthShell>
  );
}
