import { useState } from "react";
import { Link } from "react-router-dom";
import { api, errorMessage } from "../api/client";
import type { CostRow, FinAccountRow, FinEntry } from "../api/types";
import { useServerList } from "../api/useServerList";
import { useCan } from "../auth/AuthContext";
import { Button } from "../components/Button";
import { CostParamsCard } from "../components/CostParamsCard";
import { CostReportDialog } from "../components/CostReportDialog";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { DataTable, type Column } from "../components/DataTable";
import { FinanceEntryDialog, type EntryMode } from "../components/FinanceEntryDialog";
import { Form, TextAreaField } from "../components/Form";
import { FormDialog } from "../components/FormDialog";
import { StatementDialog } from "../components/StatementDialog";
import { toFaDigits } from "../i18n/digits";
import { effectText, FIN_STATUS_LABELS, FIN_TYPE_LABELS, STATE_LABELS } from "../i18n/finance";
import { formatRial } from "../i18n/format";

type Tab = "entries" | "customer" | "supplier" | "cost";

function EntriesTab() {
  const [type, setType] = useState("");
  const [status, setStatus] = useState("");
  const list = useServerList<FinEntry>("/finance/entries", 10, { type, status });
  const canEnter = useCan("finance:entry");
  const [dialog, setDialog] = useState<EntryMode | null>(null);
  const [approving, setApproving] = useState<FinEntry | null>(null);
  const [voiding, setVoiding] = useState<FinEntry | null>(null);
  const [reason, setReason] = useState("");
  const [reasonError, setReasonError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [modalError, setModalError] = useState<string | null>(null);

  const approve = async () => {
    if (!approving) return;
    setBusy(true);
    setModalError(null);
    try {
      await api(`/finance/entries/${approving.id}/approve`, { method: "POST" });
      setApproving(null);
      list.reload();
    } catch (e) {
      setModalError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };
  const voidEntry = async () => {
    if (!voiding) return;
    if (reason.trim().length < 3) return setReasonError("علت را بنویسید (حداقل ۳ نویسه).");
    setBusy(true);
    setModalError(null);
    try {
      await api(`/finance/entries/${voiding.id}/void`, { method: "POST", body: { reason: reason.trim() } });
      setVoiding(null);
      list.reload();
    } catch (e) {
      setModalError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };

  const columns: Column<FinEntry>[] = [
    { key: "id", header: "شماره", render: (r) => toFaDigits(r.id) },
    { key: "date", header: "تاریخ", render: (r) => toFaDigits(r.entry_date_jalali) },
    { key: "type", header: "نوع", render: (r) => <>{FIN_TYPE_LABELS[r.type]}{r.reversal_of_id ? <> <span className="badge off">سند معکوس</span></> : null}{r.replaces_id ? <> <span className="badge">جایگزین {toFaDigits(r.replaces_id)}</span></> : null}</> },
    { key: "party", header: "طرف حساب", render: (r) => r.customer_name ?? r.supplier_name ?? "—" },
    { key: "description", header: "شرح", render: (r) => r.description ?? "—" },
    { key: "order", header: "سفارش", render: (r) => (r.order_id ? <Link className="link" to={`/orders/${r.order_id}`}>{toFaDigits(r.order_id)}</Link> : "—") },
    { key: "amount", header: "مبلغ", render: (r) => formatRial(r.amount) },
    { key: "status", header: "وضعیت", render: (r) => <span className={`badge ${r.status === "approved" ? "ok" : r.status === "void" ? "off" : "warn"}`}>{FIN_STATUS_LABELS[r.status]}</span> },
    {
      key: "actions", header: "عملیات",
      render: (r) => (
        <div className="row-actions">
          {r.actions.includes("edit") && <Button onClick={() => setDialog({ kind: "edit", entry: r })}>ویرایش</Button>}
          {r.actions.includes("approve") && <Button variant="primary" onClick={() => { setModalError(null); setApproving(r); }}>تأیید</Button>}
          {r.actions.includes("amend") && <Button onClick={() => setDialog({ kind: "amend", entry: r })}>اصلاح</Button>}
          {r.actions.includes("void") && <Button variant="danger" onClick={() => { setVoiding(r); setReason(""); setReasonError(null); setModalError(null); }}>{r.status === "draft" ? "لغو" : "ابطال"}</Button>}
        </div>
      ),
    },
  ];

  return (
    <>
      <div className="page-head">
        <div className="row-actions">
          <select className="input filter" aria-label="نوع سند" value={type} onChange={(e) => setType(e.target.value)}>
            <option value="">همهٔ انواع</option>
            {Object.entries(FIN_TYPE_LABELS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
          <select className="input filter" aria-label="وضعیت سند" value={status} onChange={(e) => setStatus(e.target.value)}>
            <option value="">همهٔ وضعیت‌ها</option>
            {Object.entries(FIN_STATUS_LABELS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
        </div>
        {canEnter && <Button variant="primary" onClick={() => setDialog({ kind: "create" })}>سند جدید</Button>}
      </div>
      {list.error && <div className="form-error page-error" role="alert">{list.error}</div>}
      <DataTable
        columns={columns} rows={list.rows} rowKey={(r) => r.id} loading={list.loading} searchable={false} emptyText="سندی ثبت نشده است."
        server={{ total: list.total, page: list.page, pageSize: list.pageSize, onPageChange: list.setPage, onSearch: () => {} }}
      />
      {dialog && <FinanceEntryDialog mode={dialog} onClose={() => setDialog(null)} onDone={() => { setDialog(null); list.reload(); }} />}

      <ConfirmDialog open={approving !== null} title="تأیید سند مالی" busy={busy} confirmLabel="تأیید" onConfirm={() => void approve()} onCancel={() => setApproving(null)}>
        {approving && (
          <>
            سند {toFaDigits(approving.id)} ({FIN_TYPE_LABELS[approving.type]}) به مبلغ {formatRial(approving.amount)} تأیید می‌شود.
            <div className="preview-box" role="status" style={{ marginTop: 8 }}>اثر بر حساب: {effectText(approving, formatRial, approving.amount)}</div>
            {modalError && <div className="form-error" role="alert">{modalError}</div>}
          </>
        )}
      </ConfirmDialog>

      <FormDialog open={voiding !== null} title={voiding?.status === "draft" ? "لغو پیش‌نویس" : "ابطال سند"} onClose={() => !busy && setVoiding(null)}>
        {voiding && (
          <Form onSubmit={voidEntry} submitting={busy} error={modalError} submitLabel={voiding.status === "draft" ? "لغو پیش‌نویس" : "ابطال سند"} onCancel={() => setVoiding(null)}>
            {voiding.status === "draft" ? (
              <p>پیش‌نویس هیچ اثری در حساب‌ها ندارد؛ فقط «باطل» علامت می‌خورد و حذف نمی‌شود.</p>
            ) : (
              <div className="preview-box" role="status">
                با ابطال، یک «سند معکوس» ثبت می‌شود و سند اصلی «باطل» می‌شود (حذف نمی‌شود). اثر بر حساب: {effectText(voiding, formatRial, voiding.amount, true)}
              </div>
            )}
            <TextAreaField label="علت" required value={reason} onChange={setReason} error={reasonError ?? undefined} />
          </Form>
        )}
      </FormDialog>
    </>
  );
}

function AccountsTab({ party }: { party: "customer" | "supplier" }) {
  const list = useServerList<FinAccountRow>(`/finance/accounts/${party}`);
  const [open, setOpen] = useState<number | null>(null);
  const columns: Column<FinAccountRow>[] = [
    { key: "name", header: party === "customer" ? "مشتری" : "تأمین‌کننده" },
    { key: "debit", header: "بدهکار", render: (r) => formatRial(r.debit), searchText: () => "" },
    { key: "credit", header: "بستانکار", render: (r) => formatRial(r.credit), searchText: () => "" },
    { key: "balance", header: "مانده", render: (r) => formatRial(r.balance), searchText: () => "" },
    { key: "state", header: "وضعیت حساب", render: (r) => <span className={`badge ${r.state === "settled" ? "ok" : "warn"}`}>{STATE_LABELS[party][r.state]}</span>, searchText: () => "" },
    { key: "actions", header: "عملیات", render: (r) => <Button onClick={() => setOpen(r.party_id)}>صورت‌حساب</Button> },
  ];
  return (
    <>
      {list.error && <div className="form-error page-error" role="alert">{list.error}</div>}
      <DataTable
        columns={columns} rows={list.rows} rowKey={(r) => r.party_id} loading={list.loading} searchPlaceholder="جستجو در نام…"
        emptyText="هنوز سندِ مؤثری برای حسابی ثبت نشده است (فقط سندهای تأییدشده در مانده حساب می‌آیند)."
        server={{ total: list.total, page: list.page, pageSize: list.pageSize, onPageChange: list.setPage, onSearch: list.setQ }}
      />
      {open !== null && <StatementDialog party={party} partyId={open} onClose={() => setOpen(null)} />}
    </>
  );
}

function CostsTab() {
  const list = useServerList<CostRow>("/costing/orders");
  const [open, setOpen] = useState<number | null>(null);
  const [orderNo, setOrderNo] = useState("");
  const columns: Column<CostRow>[] = [
    { key: "order_id", header: "سفارش", render: (r) => <Link className="link" to={`/orders/${r.order_id}`}>{toFaDigits(r.order_id)}</Link> },
    { key: "customer_name", header: "مشتری" },
    { key: "delivered_qty", header: "تعداد تحویلی", render: (r) => toFaDigits(r.delivered_qty) },
    { key: "total_cost", header: "بهای تمام‌شده", render: (r) => formatRial(r.total_cost) },
    { key: "unit_cost", header: "بهای هر واحد", render: (r) => (r.unit_cost === null ? "—" : formatRial(r.unit_cost)) },
    { key: "warn", header: "هشدار", render: (r) => (r.has_warnings ? <span className="badge off">نرخ ناقص</span> : "—") },
    { key: "actions", header: "عملیات", render: (r) => <Button onClick={() => setOpen(r.order_id)}>گزارش</Button> },
  ];
  return (
    <>
      <CostParamsCard />
      <div className="card" style={{ marginBottom: 16 }}>
        <div className="form-grid">
          <div className="field">
            <label htmlFor="cost-order">شمارهٔ سفارش (گزارش موقت یا ثابت‌شده)</label>
            <input id="cost-order" className="input num" inputMode="numeric" value={orderNo} onChange={(e) => setOrderNo(e.target.value)} />
          </div>
          <div style={{ alignSelf: "end" }}>
            <Button disabled={!/^[0-9۰-۹]+$/.test(orderNo.trim())} onClick={() => setOpen(Number(orderNo.trim().replace(/[۰-۹]/g, (d) => String("۰۱۲۳۴۵۶۷۸۹".indexOf(d)))))}>نمایش گزارش</Button>
          </div>
        </div>
      </div>
      <h2>سفارش‌های تحویل‌شده</h2>
      {list.error && <div className="form-error page-error" role="alert">{list.error}</div>}
      <DataTable
        columns={columns} rows={list.rows} rowKey={(r) => r.order_id} loading={list.loading} searchable={false}
        emptyText="هنوز سفارشی تحویل نشده است؛ بهای هر سفارش در لحظهٔ تحویل ثابت می‌شود."
        server={{ total: list.total, page: list.page, pageSize: list.pageSize, onPageChange: list.setPage, onSearch: () => {} }}
      />
      {open !== null && <CostReportDialog key={open} orderId={open} onClose={() => { setOpen(null); list.reload(); }} />}
    </>
  );
}

export function FinancePage() {
  const [tab, setTab] = useState<Tab>("entries");
  const tabs: [Tab, string][] = [["entries", "اسناد مالی"], ["customer", "حساب مشتریان"], ["supplier", "حساب تأمین‌کنندگان"], ["cost", "بهای تمام‌شده"]];
  return (
    <>
      <div className="page-head">
        <h1 className="page-title">مالی</h1>
        <div className="row-actions" role="tablist" aria-label="بخش‌های مالی">
          {tabs.map(([key, label]) => (
            <Button key={key} role="tab" aria-selected={tab === key} variant={tab === key ? "primary" : "default"} onClick={() => setTab(key)}>{label}</Button>
          ))}
        </div>
      </div>
      {tab === "entries" ? <EntriesTab /> : tab === "cost" ? <CostsTab /> : <AccountsTab key={tab} party={tab} />}
    </>
  );
}
