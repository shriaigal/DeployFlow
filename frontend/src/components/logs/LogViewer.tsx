import { useState } from "react";
import { Pill } from "../common/ui";
import { fmtDate } from "../../utils/format";

export interface Line { created_at: string; level: string; source: string; stage: string | null; message: string; project_name?: string; version?: number }
const COLOR: Record<string, "red" | "yellow" | "blue" | "gray"> = { ERROR: "red", CRITICAL: "red", WARN: "yellow", WARNING: "yellow", INFO: "blue", DEBUG: "gray" };

export default function LogViewer({ lines, showProject }: { lines: Line[]; showProject?: boolean }) {
  const [open, setOpen] = useState<number | null>(null);
  return (
    <div className="overflow-x-auto rounded-lg bg-slate-950 font-mono text-xs text-slate-200">
      {lines.map((l, i) => (
        <div key={i} className="border-b border-slate-800/70 last:border-0">
          <button className="flex w-full items-start gap-3 px-3 py-1.5 text-left hover:bg-slate-900" onClick={() => setOpen(open === i ? null : i)} aria-expanded={open === i}>
            <span className="shrink-0 text-slate-500">{new Date(l.created_at).toLocaleTimeString()}</span>
            <span className="w-14 shrink-0"><Pill color={COLOR[l.level] ?? "gray"}>{l.level}</Pill></span>
            {showProject && l.project_name && <span className="hidden shrink-0 text-slate-400 sm:inline">{l.project_name}{l.version ? ` v${l.version}` : ""}</span>}
            <span className={open === i ? "whitespace-pre-wrap break-all" : "truncate"}>{l.message}</span>
          </button>
          {open === i && (
            <dl className="grid grid-cols-[auto,1fr] gap-x-4 gap-y-1 bg-slate-900 px-3 py-2 text-slate-400">
              <dt>Timestamp</dt><dd>{fmtDate(l.created_at)}</dd><dt>Source</dt><dd>{l.source}</dd><dt>Stage</dt><dd>{l.stage ?? "—"}</dd>
            </dl>
          )}
        </div>
      ))}
    </div>
  );
}
