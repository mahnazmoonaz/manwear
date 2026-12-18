import { useCallback, useEffect, useState } from "react";
import { api, ApiError, errorMessage } from "../api/client";
import type { ClosePreview, Period } from "../api/financeReports";
import { useCan } from "../auth/AuthContext";
import { toFaDigits } from "../i18n/digits";
import { formatNumber, formatRial } from "../i18n/format";
import { Button } from "./Button";
import { DataTable, type Column } from "./DataTable";
import { Form } from "./Form";
import { FormDialog } from "./FormDialog";
import { JalaliDatePicker } from "./JalaliDatePicker";

/** دوره‌های حسابداری: ایجاد و بستن با پیش‌نمایش اثر (بستن برگشت‌ناپذیر است) */
export function PeriodsTab() {
  const canManage = useCan("finance.close_period");
  const [periods, setPeriods] = useState<Period[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);
  const [start, setStart] = useState("");
  const [end, setEnd] = useState("");
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [preview, setPreview] = useState<ClosePreview | null>(null);
  const [previewId, setPreviewId] = useState<number | null>(null);
  const [modalError, setModalError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(() => {
    api<Period[]>("/finance/periods")
      .then((p) => (setPeriods(p), setError(null)))
      .catch((e) => setError(errorMessage(e)))
      .finally(() => setLoading(false));
  }, []);
  useEffect(load, [load]);

  const openCreate = () => { setStart(""); setEnd(""); setErrors({}); setFormError(null); setCreating(true); };
  const submitCreate = async () => {
    const e: Record<string, string> = {};
    if (!start) e.start_date = "تاریخ شروع را انتخاب کنید.";
    if (!end) e.end_date = "تاریخ پایان را انتخاب کنید.";
    if (start && end && end < start) e.end_date = "تاریخ پایان نباید قبل از تاریخ شروع باشد.";
    setErrors(e);
    if (Object.keys(e).length) return;
    setBusy(true);
    setFormError(null);
    try {
      await api("/finance/periods", { method: "POST", body: { start_date: start, end_date: end } });
      setCreating(false);
      load();
    } catch (err) {
      if (err instanceof ApiError) setErrors(err.fieldErrors);
      setFormError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  const openPreview = async (p: Period) => {
    setPreview(null);
    setPreviewId(p.id);
    setModalError(null);
    try {
      setPreview(await api<ClosePreview>(`/finance/periods/${p.id}/close-preview`));
    } catch (e) {
      setModalError(errorMessage(e));
    }
  };
  const close = async () => {
    if (previewId === null) return;
    setBusy(true);
    setModalError(null);
    try {
      await api(`/finance/periods/${previewId}/close`, { method: "POST" });
      setPreviewId(null);
      load();
    } catch (e) {
      setModalError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };

  const columns: Column<Period>[] = [
    { key: "id", header: "شماره", render: (p) => toFaDigits(p.id) },
    { key: "start", header: "از", render: (p) => toFaDigits(p.start_jalali) },
    { key: "end", header: "تا", render: (p) => toFaDigits(p.end_jalali) },
    { key: "status", header: "وضعیت", render: (p) => <span className={`badge ${p.status === "closed" ? "ok" : "warn"}`}>{p.status === "closed" ? "بسته‌شده" : "باز"}</span> },
    { key: "actions", header: "عملیات", render: (p) => (p.actions.includes("close") ? <Button variant="danger" onClick={() => void openPreview(p)}>بستن دوره</Button> : "—") },
  ];
  const s = preview?.summary;

  return (
    <>
      <div className="page-head">
        <p className="muted">با بستن دوره، ثبت یا تغییر هر سند مالی با تاریخ داخل آن ممنوع می‌شود؛ بستن قابل بازگشت نیست.</p>
        {canManage && <Button variant="primary" onClick={openCreate}>دورهٔ جدید</Button>}
      </div>
      {error && <div className="form-error page-error" role="alert">{error}</div>}
      <DataTable columns={columns} rows={periods} rowKey={(p) => p.id} loading={loading} searchable={false} pageSize={20} emptyText="هنوز دوره‌ای تعریف نشده است." />

      <FormDialog open={creating} title="دورهٔ حسابداری جدید" onClose={() => !busy && setCreating(false)}>
        <Form onSubmit={submitCreate} submitting={busy} error={formError} onCancel={() => setCreating(false)}>
          <div className="form-grid">
            <JalaliDatePicker label="شروع دوره" required value={start} onChange={setStart} error={errors.start_date} />
            <JalaliDatePicker label="پایان دوره" required value={end} onChange={setEnd} error={errors.end_date} />
          </div>
        </Form>
      </FormDialog>

      <FormDialog open={previewId !== null} title="پیش‌نمایش بستن دوره" onClose={() => !busy && setPreviewId(null)}>
        {modalError && <div className="form-error" role="alert">{modalError}</div>}
        {preview && s && (
          <>
            <p>دورهٔ {toFaDigits(preview.period.start_jalali)} تا {toFaDigits(preview.period.end_jalali)} — {formatNumber(preview.effective_count)} سند مؤثر</p>
            <dl className="info-grid">
              <div><dt>فروش</dt><dd>{formatRial(s.sales)}</dd></div>
              <div><dt>هزینه</dt><dd>{formatRial(s.expenses)}</dd></div>
              <div><dt>سود</dt><dd>{formatRial(s.profit)}</dd></div>
              <div><dt>جریان نقدی خالص</dt><dd>{formatRial(s.net_cash)}</dd></div>
              <div><dt>مطالبات از مشتریان</dt><dd>{formatRial(s.receivables)}</dd></div>
              <div><dt>بدهی به تأمین‌کنندگان</dt><dd>{formatRial(s.payables)}</dd></div>
            </dl>
            {preview.blockers.length > 0 && (
              <ul role="alert" className="form-error" style={{ marginTop: 12 }}>{preview.blockers.map((b) => <li key={b.code}>{b.message}</li>)}</ul>
            )}
            <div className="form-actions" style={{ marginTop: 12 }}>
              <Button variant="danger" disabled={busy || !preview.can_close} onClick={() => void close()}>{busy ? "در حال انجام…" : "بستن دوره"}</Button>
              <Button disabled={busy} onClick={() => setPreviewId(null)}>انصراف</Button>
            </div>
          </>
        )}
      </FormDialog>
    </>
  );
}
