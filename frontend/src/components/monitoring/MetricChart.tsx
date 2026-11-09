import { CartesianGrid, Line, LineChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { Card, EmptyState } from "../common/ui";
import { BarChart3 } from "lucide-react";

export interface Point { t: string; value: number }
const fmt = (t: string) => new Date(t).toLocaleString([], { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });

/** Line chart that shows a clear "no data" state when the backend has no series for this metric. */
export default function MetricChart({ title, data, unit = "", color = "#6366f1", emptyHint = "No data has been collected for this metric." }: { title: string; data: Point[] | undefined; unit?: string; color?: string; emptyHint?: string }) {
  return (
    <Card title={title}>
      {!data || data.length === 0 ? <EmptyState icon={<BarChart3 className="h-8 w-8" />} title="No data" message={emptyHint} /> : (
        <div className="h-56">
          <ResponsiveContainer>
            <LineChart data={data} margin={{ left: -10, right: 8, top: 4 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#94a3b8" strokeOpacity={0.25} />
              <XAxis dataKey="t" tickFormatter={(t: string) => new Date(t).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })} tick={{ fontSize: 11, fill: "#94a3b8" }} minTickGap={32} />
              <YAxis tick={{ fontSize: 11, fill: "#94a3b8" }} unit={unit} />
              <Tooltip labelFormatter={(t) => fmt(String(t))} formatter={(v) => [`${v}${unit}`, title]} contentStyle={{ borderRadius: 8, fontSize: 12 }} />
              <Line type="monotone" dataKey="value" stroke={color} strokeWidth={2} dot={false} isAnimationActive={false} />
            </LineChart>
          </ResponsiveContainer>
        </div>
      )}
    </Card>
  );
}
