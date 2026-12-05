import { useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api, errorMessage } from "../api/client";
import type { PoItem, PurchaseOrder } from "../api/types";
import { Button } from "../components/Button";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { DataTable, type Column } from "../components/DataTable";
import { Form, TextField } from "../components/Form";
import { FormDialog } from "../components/FormDialog";
import { PurchaseStatusBadge } from "../components/PurchaseStatusBadge";
import { Stepper } from "../components/Stepper";
import { toFaDigits } from "../i18n/digits";
import { formatDateTime, formatNumber, formatRial } from "../i18n/format";
import { PURCHASE_STEPS } from "../i18n/purchasing";
import { parseQty } from "../lib/number";

export function PurchaseOrderDetailPage() {
  const { id } = useParams();
  const poId = Number(id);
  const [po, setPo] = useState<PurchaseOrder | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [dialog, setDialog] = useState<"approve" | "receive" | null>(null);
  const [qtys, setQtys] = useState<Record<number, string>>({});
  const [errors, setErrors] = useState<Record<number, string>>({});
  const [formError, setFormError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setPo(await api<PurchaseOrder>(`/purchase-orders/${poId}`));
      setLoadError(null);
    } catch (e) {
      setLoadError(errorMessage(e));
    } finally {
      setLoading(false);
    }
  }, [poId]);

  useEffect(() => {
    void load();
  }, [load]);

  const approve = async () => {
    setBusy(true);
    try {
      setPo(await api<PurchaseOrder>(`/purchase-orders/${poId}/approve`, { method: "POST" }));
      setActionError(null);
      setNotice("سفارش خرید تأیید شد.");
    } catch (e) {
      setActionError(errorMessage(e));
      void load();
    } finally {
      setBusy(false);
      setDialog(null);
    }
  };

  const openReceive = () => {
    if (!po) return;
    setQtys(Object.fromEntries(po.items.map((i) => [i.id, String(i.remaining_qty)])));
    setErrors({});
    setFormError(null);
    setDialog("receive");
  };

  const submitReceive = async () => {
    if (!po) return;
    const e: Record<number, string> = {};
    const lines: { item_id: number; qty: number }[] = [];
    for (const i of po.items) {
      const raw = (qtys[i.id] ?? "").trim();
      if (raw === "" || Number(raw) === 0) continue; // این قلم در این دریافت نیست
      const q = parseQty(raw);
      if (q === null || q <= 0) e[i.id] = "مقدار معتبر وارد کنید (حداکثر ۳ رقم اعشار).";
      else if (q > i.remaining_qty) e[i.id] = `بیشتر از باقی‌ماندهٔ سفارش است (باقی‌مانده: ${formatNumber(i.remaining_qty)} ${i.unit}).`;
      else lines.push({ item_id: i.id, qty: q });
    }
    if (Object.keys(e).length === 0 && lines.length === 0) setFormError("مقدار دریافتیِ حداقل یک قلم را وارد کنید.");
    setErrors(e);
    if (Object.keys(e).length || lines.length === 0) return;
    setBusy(true);
    setFormError(null);
    try {
      setPo(await api<PurchaseOrder>(`/purchase-orders/${poId}/receive`, { method: "POST", body: { items: lines } }));
      setNotice("دریافت ثبت شد: موجودی انبار افزایش یافت و بدهی تأمین‌کننده (سند پیش‌نویس) ثبت شد.");
      setActionError(null);
      setDialog(null);
    } catch (err) {
      setFormError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  if (loading) return <div role="status">در حال بارگذاری…</div>;
  if (loadError || !po) {
    return (
      <>
        <div className="form-error" role="alert">{loadError ?? "سفارش خرید پیدا نشد."}</div>
        <p><Link className="link" to="/purchasing">بازگشت به خرید</Link></p>
      </>
    );
  }

  const has = (a: PurchaseOrder["actions"][number]) => po.actions.includes(a);
  const columns: Column<PoItem>[] = [
    { key: "material_name", header: "ماده" },
    { key: "qty", header: "مقدار سفارش", render: (r) => `${formatNumber(r.qty)} ${r.unit}`, searchText: () => "" },
    { key: "unit_price", header: "قیمت واحد", render: (r) => formatRial(r.unit_price), searchText: () => "" },
    { key: "received_qty", header: "دریافت‌شده", render: (r) => formatNumber(r.received_qty), searchText: () => "" },
    { key: "remaining_qty", header: "باقی‌مانده", render: (r) => formatNumber(r.remaining_qty), searchText: () => "" },
    { key: "line_total", header: "مبلغ", render: (r) => formatRial(r.line_total), searchText: () => "" },
  ];

  return (
    <>
      <p className="muted"><Link className="link" to="/purchasing">خرید</Link> / سفارش خرید {toFaDigits(po.id)}</p>
      <div className="page-head">
        <h1 className="page-title">سفارش خرید شمارهٔ {toFaDigits(po.id)} <PurchaseStatusBadge status={po.status} /></h1>
        <div className="row-actions">
          {has("approve") && <Button variant="primary" onClick={() => setDialog("approve")}>تأیید سفارش خرید</Button>}
          {has("receive") && <Button variant="primary" onClick={openReceive}>دریافت کالا</Button>}
        </div>
      </div>
      {notice && <div className="card" role="status" style={{ marginBottom: 12 }}>{notice}</div>}
      {actionError && <div className="form-error page-error" role="alert">{actionError}</div>}
      <div className="card" style={{ marginBottom: 16 }}>
        <Stepper steps={PURCHASE_STEPS} current={po.status} ariaLabel="وضعیت سفارش خرید" />
      </div>
      <div className="card">
        <dl className="info-grid">
          <div><dt>تأمین‌کننده</dt><dd>{po.supplier_name}</dd></div>
          <div><dt>مبلغ کل</dt><dd>{formatRial(po.total_amount)}</dd></div>
          <div><dt>مبلغ دریافت‌شده (بدهی)</dt><dd>{formatRial(po.received_amount)}</dd></div>
          <div><dt>سفارش فروش</dt><dd>{po.order_id ? <Link className="link" to={`/orders/${po.order_id}`}>سفارش {toFaDigits(po.order_id)}</Link> : "—"}</dd></div>
          <div><dt>تأیید در</dt><dd>{po.approved_at ? formatDateTime(po.approved_at) : "—"}</dd></div>
        </dl>
      </div>
      <section className="section" aria-labelledby="po-items-h">
        <h2 id="po-items-h">اقلام</h2>
        <DataTable columns={columns} rows={po.items} rowKey={(r) => r.id} searchable={false} pageSize={50} />
      </section>

      <ConfirmDialog open={dialog === "approve"} title="تأیید سفارش خرید" busy={busy} confirmLabel="تأیید" onConfirm={() => void approve()} onCancel={() => setDialog(null)}>
        سفارش خرید از «{po.supplier_name}» به مبلغ {formatRial(po.total_amount)} تأیید می‌شود. بعد از تأیید، تأمین‌کننده و قیمت‌ها قطعی است و دریافت کالا ممکن می‌شود.
      </ConfirmDialog>

      <FormDialog open={dialog === "receive"} title="دریافت کالا" onClose={() => !busy && setDialog(null)}>
        <Form onSubmit={submitReceive} submitting={busy} error={formError} submitLabel="ثبت دریافت" onCancel={() => setDialog(null)}>
          <p className="muted">مقدار دریافتیِ هر قلم را وارد کنید (دریافت جزئی مجاز است؛ قلمی که نرسیده را خالی یا صفر بگذارید).</p>
          {po.items.filter((i) => i.remaining_qty > 0).map((i) => (
            <TextField key={i.id} label={`${i.material_name} (${i.unit}) — باقی‌مانده: ${formatNumber(i.remaining_qty)}`} numeric
              value={qtys[i.id] ?? ""} onChange={(v) => setQtys((q) => ({ ...q, [i.id]: v }))} error={errors[i.id]} />
          ))}
          <p className="muted">با ثبت، برای هر قلم رسید انبار و برای این دریافت یک سند بدهی تأمین‌کننده ثبت می‌شود.</p>
        </Form>
      </FormDialog>
    </>
  );
}
