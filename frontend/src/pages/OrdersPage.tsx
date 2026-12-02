import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import type { OrderRow } from "../api/types";
import { useServerList } from "../api/useServerList";
import { useCan } from "../auth/AuthContext";
import { Button } from "../components/Button";
import { DataTable, type Column } from "../components/DataTable";
import { toFaDigits } from "../i18n/digits";
import { formatDate, formatRial } from "../i18n/format";
import { ORDER_STATUS_LABELS } from "../i18n/orders";

export function OrderStatusBadge({ status }: { status: string }) {
  const tone = status === "cancelled" ? "off" : status === "closed" || status === "delivered" ? "ok" : "warn";
  return <span className={`badge ${tone}`}>{ORDER_STATUS_LABELS[status] ?? status}</span>;
}

export function OrdersPage() {
  const [status, setStatus] = useState("");
  const list = useServerList<OrderRow>("/orders", 10, { status });
  const canCreate = useCan("order:create");
  const navigate = useNavigate();

  const columns: Column<OrderRow>[] = [
    { key: "id", header: "شماره", render: (r) => <Link className="link" to={`/orders/${r.id}`}>{toFaDigits(r.id)}</Link> },
    { key: "customer_name", header: "مشتری" },
    { key: "status", header: "وضعیت", render: (r) => <OrderStatusBadge status={r.status} /> },
    { key: "due_date", header: "موعد تحویل", render: (r) => formatDate(r.due_date) },
    { key: "total_price", header: "مبلغ کل", render: (r) => formatRial(r.total_price) },
    { key: "items_count", header: "تعداد اقلام", render: (r) => toFaDigits(r.items_count) },
  ];

  return (
    <>
      <div className="page-head">
        <h1 className="page-title">سفارش‌ها</h1>
        {canCreate && <Button variant="primary" onClick={() => navigate("/orders/new")}>سفارش جدید</Button>}
      </div>
      {list.error && <div className="form-error page-error" role="alert">{list.error}</div>}
      <DataTable
        columns={columns}
        rows={list.rows}
        rowKey={(r) => r.id}
        loading={list.loading}
        searchPlaceholder="جستجو در شماره سفارش یا نام مشتری…"
        onRowClick={(r) => navigate(`/orders/${r.id}`)}
        toolbar={
          <select className="input filter" aria-label="وضعیت سفارش" value={status} onChange={(e) => setStatus(e.target.value)}>
            <option value="">همهٔ وضعیت‌ها</option>
            {Object.entries(ORDER_STATUS_LABELS).map(([k, label]) => (
              <option key={k} value={k}>{label}</option>
            ))}
          </select>
        }
        server={{ total: list.total, page: list.page, pageSize: list.pageSize, onPageChange: list.setPage, onSearch: list.setQ }}
      />
    </>
  );
}
