import { useEffect, useState } from "react";
import { api, ApiError, errorMessage } from "../api/client";
import type { FinEntry, FinType, Page, Party } from "../api/types";
import { FIN_TYPE_LABELS } from "../i18n/finance";
import { jalaliToIso, todayJalali } from "../lib/jalali";
import { parseWhole } from "../lib/number";
import { Form, SelectField, TextAreaField, TextField } from "./Form";
import { FormDialog } from "./FormDialog";
import { JalaliDatePicker } from "./JalaliDatePicker";

export type EntryMode = { kind: "create" } | { kind: "edit"; entry: FinEntry } | { kind: "amend"; entry: FinEntry };

const CUSTOMER_TYPES: FinType[] = ["income", "receipt"];
const REQUIRED_PARTY: FinType[] = ["receipt", "payment"];

/** ثبت سند جدید، ویرایش پیش‌نویس، یا اصلاح سند تأییدشده (با علت) */
export function FinanceEntryDialog({ mode, onClose, onDone }: { mode: EntryMode; onClose: () => void; onDone: () => void }) {
  const entry = mode.kind === "create" ? null : mode.entry;
  const [type, setType] = useState<FinType>(entry?.type ?? "income");
  const [amount, setAmount] = useState(entry ? String(entry.amount) : "");
  const [date, setDate] = useState(entry?.entry_date ?? jalaliToIso(todayJalali()));
  const [description, setDescription] = useState(entry?.description ?? "");
  const [partyId, setPartyId] = useState(entry ? String(entry.customer_id ?? entry.supplier_id ?? "") : "");
  const [orderId, setOrderId] = useState(entry?.order_id ? String(entry.order_id) : "");
  const [reason, setReason] = useState("");
  const [customers, setCustomers] = useState<Party[]>([]);
  const [suppliers, setSuppliers] = useState<Party[]>([]);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api<Page<Party>>("/customers", { query: { is_active: "true", limit: 200 } }).then((p) => setCustomers(p.items)).catch(() => undefined);
    api<Page<Party>>("/suppliers", { query: { is_active: "true", limit: 200 } }).then((p) => setSuppliers(p.items)).catch(() => undefined);
  }, []);

  const customerSide = CUSTOMER_TYPES.includes(type);
  const parties = customerSide ? customers : suppliers;
  const title = mode.kind === "create" ? "سند مالی جدید" : mode.kind === "edit" ? `ویرایش پیش‌نویس ${entry!.id}` : `اصلاح سند ${entry!.id}`;

  const submit = async () => {
    const e: Record<string, string> = {};
    const amt = parseWhole(amount);
    if (!amt || amt < 1) e.amount = "مبلغ را به ریال و به‌صورت عدد صحیح وارد کنید.";
    if (!date) e.entry_date = "تاریخ را انتخاب کنید.";
    if (description.trim().length < 3) e.description = "شرح را بنویسید (حداقل ۳ نویسه).";
    if (REQUIRED_PARTY.includes(type) && !partyId && !orderId.trim()) e.party = customerSide ? "مشتری را انتخاب کنید." : "تأمین‌کننده را انتخاب کنید.";
    const order = orderId.trim() === "" ? null : parseWhole(orderId);
    if (order === null && orderId.trim() !== "") e.order_id = "شمارهٔ سفارش را درست وارد کنید.";
    if (mode.kind === "amend" && reason.trim().length < 3) e.reason = "علت اصلاح را بنویسید (حداقل ۳ نویسه).";
    setErrors(e);
    if (Object.keys(e).length) return;
    const party = partyId ? Number(partyId) : null;
    const body: Record<string, unknown> = {
      amount: amt, entry_date: date, description: description.trim(), order_id: order,
      ...(customerSide ? { customer_id: party } : { supplier_id: party }),
    };
    setBusy(true);
    setFormError(null);
    try {
      if (mode.kind === "create") await api("/finance/entries", { method: "POST", body: { type, ...body } });
      else if (mode.kind === "edit") await api(`/finance/entries/${entry!.id}`, { method: "PATCH", body });
      else await api(`/finance/entries/${entry!.id}/amend`, { method: "POST", body: { ...body, reason: reason.trim() } });
      onDone();
    } catch (err) {
      if (err instanceof ApiError) setErrors(err.fieldErrors);
      setFormError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <FormDialog open title={title} onClose={() => !busy && onClose()}>
      <Form onSubmit={submit} submitting={busy} error={formError} submitLabel={mode.kind === "amend" ? "ثبت اصلاح" : "ذخیره"} onCancel={onClose}>
        {mode.kind === "amend" && (
          <div className="preview-box" role="status">سند فعلی با یک «سند معکوس» باطل می‌شود و سند اصلاح‌شده جایگزین آن می‌شود؛ هیچ سندی حذف نمی‌شود.</div>
        )}
        {mode.kind === "create" ? (
          <SelectField label="نوع سند" required value={type} onChange={(v) => { setType(v as FinType); setPartyId(""); }}
            options={Object.entries(FIN_TYPE_LABELS).map(([value, label]) => ({ value, label }))} />
        ) : (
          <p>نوع سند: <b>{FIN_TYPE_LABELS[type]}</b></p>
        )}
        <div className="form-grid">
          <TextField label="مبلغ (ریال)" numeric required value={amount} onChange={setAmount} error={errors.amount} />
          <JalaliDatePicker label="تاریخ سند" required value={date} onChange={setDate} error={errors.entry_date} />
        </div>
        <SelectField
          label={customerSide ? "مشتری" : "تأمین‌کننده"} required={REQUIRED_PARTY.includes(type)} value={partyId} onChange={setPartyId}
          error={errors.party ?? errors.customer_id ?? errors.supplier_id} placeholder="انتخاب کنید…"
          options={parties.map((p) => ({ value: String(p.id), label: p.name }))}
          hint={customerSide ? "اگر شمارهٔ سفارش را بنویسید، مشتری از روی سفارش پر می‌شود." : undefined}
        />
        <TextField label="شمارهٔ سفارش (اختیاری)" numeric value={orderId} onChange={setOrderId} error={errors.order_id} />
        <TextAreaField label="شرح" required value={description} onChange={setDescription} error={errors.description} />
        {mode.kind === "amend" && <TextAreaField label="علت اصلاح" required value={reason} onChange={setReason} error={errors.reason} />}
      </Form>
    </FormDialog>
  );
}
