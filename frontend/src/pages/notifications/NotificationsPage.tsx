import { useState } from "react";
import { Bell } from "lucide-react";
import { notificationsApi } from "../../services/endpoints";
import { toApiError } from "../../services/api";
import { useFetch } from "../../hooks/useFetch";
import { useToast } from "../../context/ToastContext";
import { Button, Card, DataState, EmptyState, PageHeader, Pagination } from "../../components/common/ui";
import { timeAgo } from "../../utils/format";

export default function NotificationsPage() {
  const toast = useToast(); const [offset, setOffset] = useState(0); const limit = 20;
  const { data, loading, error, reload } = useFetch(() => notificationsApi.list({ limit, offset }), [offset], 30000);
  const mark = async (id: string) => { try { await notificationsApi.markRead(id); reload(); } catch (e) { toast("error", toApiError(e).message); } };
  return (
    <>
      <PageHeader title="Notifications" />
      <Card padded={false}>
        <DataState loading={loading && !data} error={error && !data ? error : null} onRetry={reload}>
          {data && data.items.length === 0 ? <EmptyState icon={<Bell className="h-9 w-9" />} title="No notifications" message="You will be notified here about deployments and incidents." /> : data && (
            <><ul className="divide-y divide-slate-100 dark:divide-slate-800">{data.items.map((n) => (
              <li key={n.id} className="flex items-start justify-between gap-4 px-5 py-4">
                <div><div className={n.is_read ? "text-sm text-slate-500" : "text-sm font-semibold"}>{n.title}</div><p className="text-sm text-slate-500">{n.message}</p><div className="mt-1 text-xs text-slate-400">{timeAgo(n.created_at)}</div></div>
                {!n.is_read && <Button variant="secondary" onClick={() => mark(n.id)}>Mark read</Button>}</li>))}</ul>
              <Pagination total={data.total} limit={limit} offset={offset} onChange={setOffset} /></>)}
        </DataState>
      </Card>
    </>
  );
}
