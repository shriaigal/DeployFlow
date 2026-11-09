export const fmtDate = (s: string | null | undefined) => (s ? new Date(s).toLocaleString() : "—");
export const fmtTime = (s: string) => new Date(s).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
export function timeAgo(s: string) {
  const sec = Math.max(0, (Date.now() - new Date(s).getTime()) / 1000);
  if (sec < 60) return "just now";
  if (sec < 3600) return `${Math.floor(sec / 60)}m ago`;
  if (sec < 86400) return `${Math.floor(sec / 3600)}h ago`;
  return `${Math.floor(sec / 86400)}d ago`;
}
export const pct = (v: number | null | undefined) => (v === null || v === undefined ? "N/A" : `${v}%`);
export const ms = (v: number | null | undefined) => (v === null || v === undefined ? "N/A" : `${Math.round(v)} ms`);
export const NAME_RE = /^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?$/;
export const GITHUB_RE = /^https:\/\/github\.com\/([\w.-]+)\/([\w.-]+?)(?:\.git)?\/?$/;
export function parseGithubUrl(url: string) { const m = GITHUB_RE.exec(url.trim()); return m ? { owner: m[1], repo: m[2] } : null; }
export function passwordProblem(p: string) {
  if (p.length < 10) return "Password must be at least 10 characters";
  if (!/[a-z]/.test(p) || !/[A-Z]/.test(p) || !/\d/.test(p)) return "Password needs upper-case, lower-case and a digit";
  return null;
}
