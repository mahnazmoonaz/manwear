import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api, errorMessage } from "../api/client";
import type { OrderRow, Page, RunDetail, RunRow } from "../api/types";
import { useServerList } from "../api/useServerList";
import { useCan } from "../auth/AuthContext";
import { Button } from "../components/Button";
import { DataTable, type Column } from "../components/DataTable";
import { RunStatusBadge } from "../components/RunStatusBadge";
import { toFaDigits } from "../i18n/digits";
import { formatDate, formatDateTime } from "../i18n/format";
import { percent } from "../i18n/production";

export function ProductionPage() {
  const list = useServerList<RunRow>("/runs");
  const canStart = useCan("production:log");
  const navigate = useNavigate();
  const [ready, setReady] = useState<OrderRow[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<number | null>(null);

  useEffect(() => {
    if (!canStart) return;
    api<Page<OrderRow>>("/orders", { query: { status: "materials_allocated", limit: 50 } })
      .then((p) => setReady(p.items))
      .catch((e) => setError(errorMessage(e)));
  }, [canStart, list.rows]);

  const start = async (orderId: number) => {
    setBusyId(orderId);
    setError(null);
    try {
      const run = await api<RunDetail>("/runs", { method: "POST", body: { order_id: orderId } });
      navigate(`/production/${run.id}`);
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusyId(null);
    }
  };

  const columns: Column<RunRow>[] = [
    { key: "id", header: "شمارهٔ تولید", render: (r) => <Link className="link" to={`/production/${r.id}`}>{toFaDigits(r.id)}</Link> },
    { key: "order_id", header: "سفارش", render: (r) => <Link className="link" to={`/orders/${r.order_id}`}>{toFaDigits(r.order_id)}</Link> },
    { key: "customer_name", header: "مشتری" },
    { key: "status", header: "وضعیت", render: (r) => <RunStatusBadge status={r.status} /> },
    { key: "ordered_qty", header: "تعداد سفارش", render: (r) => toFaDigits(r.ordered_qty) },
    { key: "final_good", header: "سالمِ نهایی", render: (r) => toFaDigits(r.final_good) },
    { key: "waste_rate", header: "نرخ ضایعات", render: (r) => percent(r.waste_rate) },
    { key: "created_at", header: "شروع", render: (r) => formatDateTime(r.created_at) },
  ];

  return (
    <>
      <div className="page-head"><h1 className="page-title">تولید</h1></div>
      {error && <div className="form-error page-error" role="alert">{error}</div>}
      {canStart && (
        <section className="section" aria-labelledby="ready-h" style={{ marginTop: 0, marginBottom: 24 }}>
          <h2 id="ready-h">آمادهٔ شروع تولید</h2>
          {ready.length === 0 ? (
            <p className="muted">سفارشی با مواد تخصیص‌یافته منتظر شروع تولید نیست.</p>
          ) : (
            <div className="step-grid">
              {ready.map((o) => (
                <div className="stage-card" key={o.id}>
                  <h3>سفارش {toFaDigits(o.id)}</h3>
                  <span>{o.customer_name} — موعد {formatDate(o.due_date)}</span>
                  <Button className="big" variant="primary" disabled={busyId === o.id} onClick={() => void start(o.id)}>شروع تولید</Button>
                </div>
              ))}
            </div>
          )}
        </section>
      )}
      <DataTable
        columns={columns} rows={list.rows} rowKey={(r) => r.id} loading={list.loading} searchable={false}
        emptyText="هنوز تولیدی شروع نشده است." onRowClick={(r) => navigate(`/production/${r.id}`)}
        server={{ total: list.total, page: list.page, pageSize: list.pageSize, onPageChange: list.setPage, onSearch: () => {} }}
      />
    </>
  );
}
