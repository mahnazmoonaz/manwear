import { useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api, ApiError, errorMessage } from "../api/client";
import type { OrderDetail, OrderItem } from "../api/types";
import { Button } from "../components/Button";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { DataTable, type Column } from "../components/DataTable";
import { Form, TextAreaField, TextField } from "../components/Form";
import { MaterialNeeds } from "../components/MaterialNeeds";
import { DeliverySection } from "../components/DeliverySection";
import { ProductionSection } from "../components/ProductionSection";
import { FormDialog } from "../components/FormDialog";
import { JalaliDatePicker } from "../components/JalaliDatePicker";
import { Stepper } from "../components/Stepper";
import { toFaDigits } from "../i18n/digits";
import { formatDate, formatDateTime, formatNumber, formatRial } from "../i18n/format";
import { orderSteps } from "../i18n/orders";
import { parseWhole } from "../lib/number";
import { OrderStatusBadge } from "./OrdersPage";

export function OrderDetailPage() {
  const { id } = useParams();
  const oid = Number(id);
  const [order, setOrder] = useState<OrderDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [dialog, setDialog] = useState<"submit" | "approve" | "cancel" | null>(null);

  // تأیید
  const [dueDate, setDueDate] = useState("");
  const [prices, setPrices] = useState<Record<number, string>>({});
  const [approveError, setApproveError] = useState<string | null>(null);
  // لغو
  const [reason, setReason] = useState("");
  const [reasonError, setReasonError] = useState<string | null>(null);
  const [cancelError, setCancelError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setOrder(await api<OrderDetail>(`/orders/${oid}`));
      setLoadError(null);
    } catch (e) {
      setLoadError(errorMessage(e));
    } finally {
      setLoading(false);
    }
  }, [oid]);

  useEffect(() => {
    void load();
  }, [load]);

  const act = async (fn: () => Promise<OrderDetail>, onError: (m: string) => void) => {
    setBusy(true);
    try {
      setOrder(await fn());
      setActionError(null);
      setDialog(null);
    } catch (e) {
      onError(errorMessage(e));
      if (e instanceof ApiError && e.status === 409) void load(); // وضعیت عوض شده؛ تازه‌سازی
    } finally {
      setBusy(false);
    }
  };

  const openApprove = () => {
    if (!order) return;
    setDueDate(order.due_date ?? "");
    setPrices(Object.fromEntries(order.items.map((i) => [i.id, String(i.unit_price)])));
    setApproveError(null);
    setDialog("approve");
  };
  const approvePreviewTotal = order ? order.items.reduce((s, i) => s + i.qty * (parseWhole(prices[i.id] ?? "") ?? 0), 0) : 0;
  const submitApprove = () => {
    if (!order) return;
    const parsed = order.items.map((i) => ({ item_id: i.id, unit_price: parseWhole(prices[i.id] ?? "") }));
    if (parsed.some((p) => !p.unit_price || p.unit_price < 1)) return setApproveError("قیمت همهٔ اقلام باید عددی بزرگ‌تر از صفر باشد.");
    if (!dueDate) return setApproveError("موعد تحویل را انتخاب کنید.");
    return act(() => api<OrderDetail>(`/orders/${oid}/approve`, { method: "POST", body: { due_date: dueDate, items: parsed } }), setApproveError);
  };
  const submitCancel = () => {
    if (reason.trim().length < 3) return setReasonError("علت لغو را بنویسید (حداقل ۳ نویسه).");
    setReasonError(null);
    return act(() => api<OrderDetail>(`/orders/${oid}/cancel`, { method: "POST", body: { reason } }), setCancelError);
  };

  if (loading) return <div role="status">در حال بارگذاری…</div>;
  if (loadError || !order) {
    return (
      <>
        <div className="form-error" role="alert">{loadError ?? "سفارش پیدا نشد."}</div>
        <p><Link className="link" to="/orders">بازگشت به فهرست سفارش‌ها</Link></p>
      </>
    );
  }

  const has = (a: OrderDetail["actions"][number]) => order.actions.includes(a);
  const columns: Column<OrderItem>[] = [
    { key: "product_name", header: "محصول" },
    { key: "variant", header: "سایز / رنگ", render: (r) => `${r.size} / ${r.color}`, searchText: (r) => `${r.size} ${r.color}` },
    { key: "sku", header: "sku", render: (r) => <span dir="ltr">{r.sku}</span> },
    { key: "qty", header: "تعداد", render: (r) => formatNumber(r.qty), searchText: () => "" },
    { key: "unit_price", header: "قیمت واحد", render: (r) => formatRial(r.unit_price), searchText: () => "" },
    { key: "line_total", header: "جمع", render: (r) => formatRial(r.line_total), searchText: () => "" },
  ];

  return (
    <>
      <p className="muted"><Link className="link" to="/orders">سفارش‌ها</Link> / سفارش {toFaDigits(order.id)}</p>
      <div className="page-head">
        <h1 className="page-title">سفارش شمارهٔ {toFaDigits(order.id)} <OrderStatusBadge status={order.status} /></h1>
        <div className="row-actions">
          {has("edit") && <Link className="btn" to={`/orders/${order.id}/edit`}>ویرایش</Link>}
          {has("submit") && <Button variant="primary" onClick={() => { setActionError(null); setDialog("submit"); }}>ارسال برای تأیید</Button>}
          {has("approve") && <Button variant="primary" onClick={openApprove}>تأیید سفارش</Button>}
          {has("cancel") && <Button variant="danger" onClick={() => { setReason(""); setReasonError(null); setCancelError(null); setDialog("cancel"); }}>لغو سفارش</Button>}
        </div>
      </div>

      {actionError && <div className="form-error page-error" role="alert">{actionError}</div>}
      {order.status === "cancelled" ? (
        <div className="banner-cancelled" role="status">این سفارش لغو شده است (علت در لاگ ممیزی ثبت است).</div>
      ) : (
        <div className="card" style={{ marginBottom: 16 }}>
          <Stepper steps={orderSteps(order.status)} current={order.status} ariaLabel="وضعیت سفارش" />
        </div>
      )}

      <div className="card">
        <dl className="info-grid">
          <div><dt>مشتری</dt><dd>{order.customer_name}</dd></div>
          <div><dt>موعد تحویل</dt><dd>{formatDate(order.due_date)}</dd></div>
          <div><dt>مبلغ کل</dt><dd>{formatRial(order.total_price)}</dd></div>
          <div><dt>تأیید قیمت</dt><dd>{order.price_approved_at ? formatDateTime(order.price_approved_at) : "—"}</dd></div>
          <div><dt>ثبت در</dt><dd>{formatDateTime(order.created_at)}</dd></div>
          {order.note && <div><dt>یادداشت</dt><dd>{order.note}</dd></div>}
        </dl>
      </div>

      <section className="section" aria-labelledby="items-h">
        <h2 id="items-h">اقلام سفارش</h2>
        <DataTable columns={columns} rows={order.items} rowKey={(r) => r.id} searchable={false} pageSize={50} />
      </section>

      <MaterialNeeds order={order} onOrderChanged={setOrder} />
      <ProductionSection order={order} onOrderChanged={setOrder} />
      <DeliverySection order={order} onOrderChanged={setOrder} />

      <ConfirmDialog
        open={dialog === "submit"} title="ارسال سفارش برای تأیید" busy={busy} confirmLabel="ارسال"
        onConfirm={() => act(() => api<OrderDetail>(`/orders/${oid}/submit`, { method: "POST" }), setActionError)}
        onCancel={() => setDialog(null)}
      >
        بعد از ارسال، سفارش دیگر قابل ویرایش نیست و منتظر تأیید قیمت و موعد تحویل توسط مدیر می‌ماند. مبلغ کل: {formatRial(order.total_price)}
      </ConfirmDialog>

      <FormDialog open={dialog === "approve"} title="تأیید قیمت و موعد تحویل" onClose={() => !busy && setDialog(null)}>
        <Form onSubmit={submitApprove} submitting={busy} submitLabel="تأیید نهایی" error={approveError} onCancel={() => setDialog(null)}>
          <JalaliDatePicker label="موعد تحویل" required value={dueDate} onChange={setDueDate} />
          {order.items.map((i) => (
            <TextField key={i.id} label={`قیمت واحد: ${i.product_name} ${i.size}/${i.color} × ${formatNumber(i.qty)}`} numeric
              value={prices[i.id] ?? ""} onChange={(v) => setPrices((p) => ({ ...p, [i.id]: v }))}
              hint="برای اعمال تخفیف، قیمت واحد را کمتر کنید." />
          ))}
          <div className="total-bar">
            <span>مبلغ کل پس از تأیید:</span>
            <span>{formatRial(approvePreviewTotal)}</span>
          </div>
          <p className="muted">با تأیید، قیمت و موعد تحویل قطعی می‌شود و در لاگ ممیزی (قبل و بعد) ثبت می‌شود.</p>
        </Form>
      </FormDialog>

      <FormDialog open={dialog === "cancel"} title="لغو سفارش" onClose={() => !busy && setDialog(null)}>
        <Form onSubmit={submitCancel} submitting={busy} submitLabel="لغو سفارش" error={cancelError} onCancel={() => setDialog(null)}>
          <p className="muted">لغو فقط قبل از شروع تولید ممکن است و برگشت‌پذیر نیست.</p>
          <TextAreaField label="علت لغو" required value={reason} onChange={setReason} error={reasonError ?? undefined} />
        </Form>
      </FormDialog>
    </>
  );
}
