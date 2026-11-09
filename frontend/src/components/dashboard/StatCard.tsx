import { ReactNode } from "react";

/** value === null renders an explicit "no data" state instead of a fake zero. */
export default function StatCard({ label, value, icon, hint, unavailable }: { label: string; value?: ReactNode; icon: ReactNode; hint?: string; unavailable?: string }) {
  return (
    <div className="card p-4">
      <div className="flex items-center justify-between text-slate-500"><span className="text-sm">{label}</span>{icon}</div>
      {unavailable ? <div className="mt-2"><div className="text-xl font-semibold text-slate-400">N/A</div><p className="text-xs text-slate-500">{unavailable}</p></div>
        : <div className="mt-2 text-2xl font-semibold">{value}{hint && <span className="ml-2 text-xs font-normal text-slate-500">{hint}</span>}</div>}
    </div>
  );
}
