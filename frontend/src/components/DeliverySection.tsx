import { useState } from "react";
import { api, errorMessage } from "../api/client";
import type { OrderDetail } from "../api/types";
import { toFaDigits } from "../i18n/digits";
import { formatDateTime, formatNumber, formatRial } from "../i18n/format";
import { parseWhole } from "../lib/number";
import { Button } from "./Button";
import { ConfirmDialog } from "./ConfirmDialog";
import { Form, TextAreaField, TextField } from "./Form";
import { FormDialog } from "./FormDialog";

type Dialog = "deliver" | "payment" | "close" | null;

/** تحویل سفارش، دریافت وجه و بستن سفارش؛ فقط عملیات مجازِ اعلام‌شده از سرور نمایش داده می‌شود. */
export function DeliverySection({ order, onOrderChanged }: { order: OrderDetail; onOrderChanged: (o: OrderDetail) => void }) {
  const [dialog, setDialog] = useState<Dialog>(null);
  const [amount, setAmount] = useState("");
  const [note, setNote] = useState("");
  const [fieldError, setFieldError] = useState<string | null>(null);
  const [formError, setFormError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const has = (a: OrderDetail["actions"][number]) => order.actions.includes(a);
  const lines = order.to_deliver ?? [];
  const balance = order.balance ?? null;
  const showReady = order.status === "ready" && lines.length > 0;
  const showMoney = order.status === "delivered" || order.status === "closed";
  if (!showReady && !showMoney) return null;

  const total = lines.reduce((s, l) => s + l.amount, 0);
  const qty = lines.reduce((s, l) => s + l.qty, 0);
  const short = lines.some((l) => l.qty < l.ordered_qty);

  const open = (d: Dialog) => {
    setDialog(d);
    setAmount("");
    setNote("");
    setFieldError(null);
    setFormError(null);
  };

  const send = async (path: string, body?: unknown) => {
    setBusy(true);
    setFormError(null);
    try {
      onOrderChanged(await api<OrderDetail>(`/orders/${order.id}/${path}`, { method: "POST", body: body as Record<string, unknown> | undefined }));
      setDialog(null);
    } catch (e) {
      setFormError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };

  const parseAmount = (allowZero: boolean) => {
    const v = amount.trim() === "" ? (allowZero ? 0 : null) : parseWhole(amount);
    if (v === null || (!allowZero && v < 1)) {
      setFieldError("مبلغ را به ریال و به‌صورت عدد صحیح وارد کنید.");
      return null;
    }
    setFieldError(null);
    return v;
  };

  const submitDeliver = () => {
    const v = parseAmount(true);
    if (v === null) return;
    if (v > total) return setFieldError(`مبلغ دریافتی از مبلغ تحویل (${formatRial(total)}) بیشتر است.`);
    return send("deliver", { received_amount: v, ...(note.trim() ? { note: note.trim() } : {}) });
  };
  const submitPayment = () => {
    const v = parseAmount(false);
    if (v === null) return;
    if (balance !== null && v > balance) return setFieldError(`مبلغ از مانده حساب (${formatRial(balance)}) بیشتر است.`);
    return send("payments", { amount: v, ...(note.trim() ? { note: note.trim() } : {}) });
  };

  return (
    <section className="section" aria-labelledby="delivery-h">
      <div className="page-head">
        <h2 id="delivery-h">تحویل و تسویه</h2>
        <div className="row-actions">
          {has("deliver") && <Button variant="primary" onClick={() => open("deliver")}>تحویل سفارش</Button>}
          {has("record_payment") && <Button variant="primary" onClick={() => open("payment")}>ثبت دریافت وجه</Button>}
          {has("close") && <Button variant="primary" onClick={() => open("close")}>بستن سفارش</Button>}
        </div>
      </div>

      {showReady && (
        <>
          <div className="table-wrap">
            <table className="data">
              <thead><tr><th scope="col">محصول</th><th scope="col">سایز / رنگ</th><th scope="col">تعداد تحویل</th><th scope="col">مبلغ</th></tr></thead>
              <tbody>
                {lines.map((l) => (
                  <tr key={l.variant_id}>
                    <td>{l.product_name}</td>
                    <td>{l.size} / {l.color}</td>
                    <td>{formatNumber(l.qty)} از {formatNumber(l.ordered_qty)}</td>
                    <td>{formatRial(l.amount)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {short && <p className="muted">تعداد تولیدشده کمتر از سفارش است؛ مبلغ تحویل بر اساس تعداد واقعی محاسبه می‌شود.</p>}
        </>
      )}

      {showMoney && (
        <div className="card">
          <dl className="info-grid">
            <div><dt>زمان تحویل</dt><dd>{formatDateTime(order.delivered_at ?? null)}</dd></div>
            <div><dt>مبلغ تحویل‌شده</dt><dd>{formatRial(order.delivered_amount ?? null)}</dd></div>
            <div><dt>دریافت‌شده</dt><dd>{formatRial(order.received_amount ?? null)}</dd></div>
            <div><dt>مانده حساب</dt><dd>{formatRial(balance)}</dd></div>
          </dl>
          {order.status === "delivered" && balance === 0 && <p role="status">مبلغ کامل دریافت شده است؛ می‌توانید سفارش را ببندید.</p>}
        </div>
      )}

      <FormDialog open={dialog === "deliver"} title="تحویل سفارش" onClose={() => !busy && setDialog(null)}>
        <Form onSubmit={submitDeliver} submitting={busy} error={formError} submitLabel="ثبت تحویل" onCancel={() => setDialog(null)}>
          <div className="preview-box" role="status">
            {toFaDigits(qty)} قطعه از انبار محصول خارج می‌شود و مبلغ تحویل {formatRial(total)} است.
          </div>
          <TextField label="مبلغ دریافتیِ همین لحظه (ریال)" numeric value={amount} onChange={setAmount} error={fieldError ?? undefined} hint="اگر چیزی دریافت نشده خالی بگذارید (تحویل نسیه)." />
          <TextAreaField label="یادداشت دریافت (مثلاً شمارهٔ چک)" value={note} onChange={setNote} />
        </Form>
      </FormDialog>

      <FormDialog open={dialog === "payment"} title="ثبت دریافت وجه" onClose={() => !busy && setDialog(null)}>
        <Form onSubmit={submitPayment} submitting={busy} error={formError} submitLabel="ثبت دریافت" onCancel={() => setDialog(null)}>
          <p>مانده حساب این سفارش: <b>{formatRial(balance)}</b></p>
          <TextField label="مبلغ دریافتی (ریال)" numeric required value={amount} onChange={setAmount} error={fieldError ?? undefined} />
          <TextAreaField label="یادداشت" value={note} onChange={setNote} />
        </Form>
      </FormDialog>

      <ConfirmDialog open={dialog === "close"} title="بستن سفارش" busy={busy} confirmLabel="بستن" onConfirm={() => void send("close")} onCancel={() => setDialog(null)}>
        مبلغ سفارش کامل دریافت شده است. بعد از بستن، سفارش دیگر تغییر نمی‌کند.
        {formError && <div className="form-error" role="alert">{formError}</div>}
      </ConfirmDialog>
    </section>
  );
}
