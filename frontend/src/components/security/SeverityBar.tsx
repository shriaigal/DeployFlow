const C = { critical: "bg-red-600", high: "bg-orange-500", medium: "bg-amber-400", low: "bg-sky-400" } as const;
export default function SeverityCounts({ critical, high, medium, low }: { critical: number; high: number; medium: number; low: number }) {
  return (
    <div className="flex flex-wrap gap-2 text-xs">
      {(["critical", "high", "medium", "low"] as const).map((k) => {
        const n = { critical, high, medium, low }[k];
        return <span key={k} className="inline-flex items-center gap-1.5 rounded-md bg-slate-100 px-2 py-1 font-medium capitalize dark:bg-slate-800"><span className={`h-2 w-2 rounded-full ${C[k]}`} />{k} {n}</span>;
      })}
    </div>
  );
}
