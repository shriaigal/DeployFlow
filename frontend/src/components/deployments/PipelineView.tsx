import { CheckCircle2, Circle, Loader2, MinusCircle, XCircle } from "lucide-react";
import type { Stage } from "../../types";
import { fmtDate } from "../../utils/format";
import { cx } from "../common/ui";

const LABELS: Record<string, string> = {
  source_checkout: "Source checkout", source_analysis: "Source code analysis", dependency_install: "Dependency installation",
  testing: "Testing", build: "Application build", docker_image: "Docker image build", security_scan: "Security scanning",
  ecr_push: "ECR image push", deploy: "AWS deployment", health_verification: "Health verification",
  live_url: "Live URL", monitoring_registration: "Monitoring registration",
};
const ICON = {
  pending: <Circle className="h-5 w-5 text-slate-300 dark:text-slate-600" />,
  running: <Loader2 className="h-5 w-5 animate-spin text-sky-500" />,
  successful: <CheckCircle2 className="h-5 w-5 text-emerald-500" />,
  failed: <XCircle className="h-5 w-5 text-red-500" />,
  skipped: <MinusCircle className="h-5 w-5 text-slate-400" />,
};

/** Renders stage state exactly as stored by the backend; nothing here advances stages on its own. */
export default function PipelineView({ stages }: { stages: Stage[] }) {
  return (
    <ol className="space-y-0">
      {[...stages].sort((a, b) => a.position - b.position).map((s, i, arr) => (
        <li key={s.name} className="relative flex gap-3 pb-4 last:pb-0">
          {i < arr.length - 1 && <span className="absolute left-[9px] top-6 h-full w-px bg-slate-200 dark:bg-slate-700" aria-hidden />}
          <span className="relative z-10 bg-white dark:bg-slate-900">{ICON[s.status]}</span>
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-x-3">
              <span className={cx("text-sm font-medium", s.status === "pending" && "text-slate-500")}>{LABELS[s.name] ?? s.name}</span>
              <span className="text-xs capitalize text-slate-500">{s.status}</span>
            </div>
            {(s.started_at || s.message) && <p className="text-xs text-slate-500">{s.message ?? ""}{s.started_at ? ` Started ${fmtDate(s.started_at)}` : ""}{s.finished_at ? ` · finished ${fmtDate(s.finished_at)}` : ""}</p>}
          </div>
        </li>
      ))}
    </ol>
  );
}
