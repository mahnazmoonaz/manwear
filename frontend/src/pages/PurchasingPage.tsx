import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api, ApiError, errorMessage } from "../api/client";
import type { Page, PurchaseOrder, PurchaseOrderRow, PurchaseRequest, Party } from "../api/types";
import { useServerList } from "../api/useServerList";
import { useCan } from "../auth/AuthContext";
import { Button } from "../components/Button";
import { DataTable, type Column } from "../components/DataTable";
import { Form, SelectField, TextField } from "../components/Form";
import { FormDialog } from "../components/FormDialog";
import { PurchaseStatusBadge } from "../components/PurchaseStatusBadge";
import { toFaDigits } from "../i18n/digits";
import { formatNumber, formatRial } from "../i18n/format";
import { parseQty, parseWhole } from "../lib/number";

function RequestsTab() {
  const list = useServerList<PurchaseRequest>("/purchase-requests");
  const canRequest = useCan("purchase:request");
  const navigate = useNavigate();
  const [target, setTarget] = useState<PurchaseRequest | null>(null);
  const [suppliers, setSuppliers] = useState<Party[]>([]);
  const [supplierId, setSupplierId] = useState("");
  const [qtys, setQtys] = useState<Record<number, string>>({});
  const [prices, setPrices] = useState<Record<number, string>>({});
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const openForm = async (req: PurchaseRequest) => {
    setTarget(req);
    setSupplierId("");
    setQtys(Object.fromEntries(req.items.map((i) => [i.material_id, String(i.qty)])));
    setPrices(Object.fromEntries(req.items.map((i) => [i.material_id, ""])));
    setErrors({});
    setFormError(null);
    try {
      setSuppliers((await api<Page<Party>>("/suppliers", { query: { is_active: "true", limit: 200 } })).items);
    } catch (e) {
      setFormError(errorMessage(e));
    }
  };

  const submit = async () => {
    if (!target) return;
    const e: Record<string, string> = {};
    if (!supplierId) e.supplier = "تأمین‌کننده را انتخاب کنید.";
    const items = target.items.map((i) => {
      const qty = parseQty(qtys[i.material_id] ?? "");
      const price = parseWhole(prices[i.material_id] ?? "");
      if (qty === null || qty < i.qty) e[`qty${i.material_id}`] = `حداقل ${formatNumber(i.qty)} ${i.unit} (مقدار درخواست).`;
      if (!price || price < 1) e[`price${i.material_id}`] = "قیمت واحد (ریال) را وارد کنید.";
      return { material_id: i.material_id, qty, unit_price: price };
    });
    setErrors(e);
    if (Object.keys(e).length) return;
    setBusy(true);
    setFormError(null);
    try {
      const po = await api<PurchaseOrder>("/purchase-orders", { method: "POST", body: { request_id: target.id, supplier_id: Number(supplierId), items } });
      navigate(`/purchasing/orders/${po.id}`);
    } catch (err) {
      if (err instanceof ApiError) setErrors(err.fieldErrors);
      setFormError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  const columns: Column<PurchaseRequest>[] = [
    { key: "id", header: "شماره", render: (r) => toFaDigits(r.id) },
    { key: "order_id", header: "سفارش", render: (r) => (r.order_id ? <Link className="link" to={`/orders/${r.order_id}`}>سفارش {toFaDigits(r.order_id)}</Link> : "—"), searchText: () => "" },
    { key: "status", header: "وضعیت", render: (r) => <PurchaseStatusBadge status={r.status} /> },
    { key: "items", header: "مواد", render: (r) => r.items.map((i) => `${i.material_name} ${formatNumber(i.qty)} ${i.unit}`).join("، ") },
    {
      key: "po", header: "سفارش خرید",
      render: (r) =>
        r.purchase_order_id ? (
          <Link className="link" to={`/purchasing/orders/${r.purchase_order_id}`}>سفارش خرید {toFaDigits(r.purchase_order_id)}</Link>
        ) : canRequest ? (
          <Button onClick={() => void openForm(r)}>ثبت سفارش خرید</Button>
        ) : "—",
    },
  ];

  return (
    <>
      {list.error && <div className="form-error page-error" role="alert">{list.error}</div>}
      <DataTable
        columns={columns} rows={list.rows} rowKey={(r) => r.id} loading={list.loading} searchable={false}
        emptyText="درخواست خریدی ثبت نشده است. درخواست از صفحهٔ سفارشِ «در انتظار خرید» ساخته می‌شود."
        server={{ total: list.total, page: list.page, pageSize: list.pageSize, onPageChange: list.setPage, onSearch: () => {} }}
      />
      <FormDialog open={target !== null} title={target ? `سفارش خرید برای درخواست ${toFaDigits(target.id)}` : ""} onClose={() => !busy && setTarget(null)}>
        {target && (
          <Form onSubmit={submit} submitting={busy} error={formError} submitLabel="ثبت سفارش خرید" onCancel={() => setTarget(null)}>
            <SelectField label="تأمین‌کننده" required value={supplierId} onChange={setSupplierId} error={errors.supplier} placeholder="انتخاب کنید…"
              options={suppliers.map((s) => ({ value: String(s.id), label: s.name }))} />
            {target.items.map((i) => (
              <div className="form-grid" key={i.material_id}>
                <TextField label={`${i.material_name}: مقدار (${i.unit})`} numeric value={qtys[i.material_id] ?? ""} onChange={(v) => setQtys((q) => ({ ...q, [i.material_id]: v }))} error={errors[`qty${i.material_id}`]} />
                <TextField label="قیمت واحد (ریال)" numeric value={prices[i.material_id] ?? ""} onChange={(v) => setPrices((p) => ({ ...p, [i.material_id]: v }))} error={errors[`price${i.material_id}`]} />
              </div>
            ))}
            <p className="muted">سفارش خرید بعد از ثبت، با مجوز «تأیید خرید» تأیید می‌شود.</p>
          </Form>
        )}
      </FormDialog>
    </>
  );
}

function OrdersTab() {
  const list = useServerList<PurchaseOrderRow>("/purchase-orders");
  const navigate = useNavigate();
  const columns: Column<PurchaseOrderRow>[] = [
    { key: "id", header: "شماره", render: (r) => <Link className="link" to={`/purchasing/orders/${r.id}`}>{toFaDigits(r.id)}</Link> },
    { key: "supplier_name", header: "تأمین‌کننده" },
    { key: "status", header: "وضعیت", render: (r) => <PurchaseStatusBadge status={r.status} /> },
    { key: "total_amount", header: "مبلغ کل", render: (r) => formatRial(r.total_amount) },
    { key: "items", header: "اقلام دریافت‌شده", render: (r) => `${toFaDigits(r.received_items_count)} از ${toFaDigits(r.items_count)}` },
    { key: "order_id", header: "سفارش فروش", render: (r) => (r.order_id ? <Link className="link" to={`/orders/${r.order_id}`}>{toFaDigits(r.order_id)}</Link> : "—") },
  ];
  return (
    <>
      {list.error && <div className="form-error page-error" role="alert">{list.error}</div>}
      <DataTable
        columns={columns} rows={list.rows} rowKey={(r) => r.id} loading={list.loading} searchable={false}
        emptyText="سفارش خریدی ثبت نشده است." onRowClick={(r) => navigate(`/purchasing/orders/${r.id}`)}
        server={{ total: list.total, page: list.page, pageSize: list.pageSize, onPageChange: list.setPage, onSearch: () => {} }}
      />
    </>
  );
}

export function PurchasingPage() {
  const [tab, setTab] = useState<"requests" | "orders">("requests");
  return (
    <>
      <div className="page-head">
        <h1 className="page-title">خرید</h1>
        <div className="row-actions" role="tablist" aria-label="بخش‌های خرید">
          <Button role="tab" aria-selected={tab === "requests"} variant={tab === "requests" ? "primary" : "default"} onClick={() => setTab("requests")}>درخواست‌ها</Button>
          <Button role="tab" aria-selected={tab === "orders"} variant={tab === "orders" ? "primary" : "default"} onClick={() => setTab("orders")}>سفارش‌های خرید</Button>
        </div>
      </div>
      {tab === "requests" ? <RequestsTab /> : <OrdersTab />}
    </>
  );
}
