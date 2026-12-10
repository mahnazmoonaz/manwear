import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, errorMessage } from "../api/client";
import type { Statement } from "../api/types";
import { toFaDigits } from "../i18n/digits";
import { FIN_TYPE_LABELS, STATE_LABELS } from "../i18n/finance";
import { formatRial } from "../i18n/format";
import { Button } from "./Button";
import { DataTable, type Column } from "./DataTable";
import { FormDialog } from "./FormDialog";

/** صورت‌حساب یک مشتری/تأمین‌کننده با مانده پس از هر سند */
export function StatementDialog({ party, partyId, onClose }: { party: "customer" | "supplier"; partyId: number; onClose: () => void }) {
  const [page, setPage] = useState(1);
  const [data, setData] = useState<Statement | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    api<Statement>(`/finance/accounts/${party}/${partyId}`, { query: { limit: 8, offset: (page - 1) * 8 } })
      .then(setData)
      .catch((e) => setError(errorMessage(e)));
  }, [party, partyId, page]);

  const columns: Column<Statement["items"][number]>[] = [
    { key: "date", header: "تاریخ", render: (r) => toFaDigits(r.entry_date_jalali) },
    { key: "type", header: "نوع", render: (r) => <>{FIN_TYPE_LABELS[r.type]}{r.reversal_of_id ? <> <span className="badge off">سند معکوس</span></> : null}{r.status === "void" ? <> <span className="badge off">باطل</span></> : null}</> },
    { key: "description", header: "شرح", render: (r) => r.description ?? "—" },
    { key: "order", header: "سفارش", render: (r) => (r.order_id ? <Link className="link" to={`/orders/${r.order_id}`}>{toFaDigits(r.order_id)}</Link> : "—") },
    { key: "effect", header: "اثر", render: (r) => <span dir="ltr">{r.signed_effect > 0 ? "+" : ""}{formatRial(r.signed_effect)}</span> },
    { key: "running", header: "مانده پس از سند", render: (r) => formatRial(r.running_balance) },
  ];
  return (
    <FormDialog open title={data ? `صورت‌حساب «${data.party.name}»` : "صورت‌حساب"} onClose={onClose}>
      {error && <div className="form-error" role="alert">{error}</div>}
      {data && (
        <>
          <div className="summary-row" style={{ marginBottom: 12 }}>
            <div className="card"><span className="muted">بدهکار</span><b>{formatRial(data.debit)}</b></div>
            <div className="card"><span className="muted">بستانکار</span><b>{formatRial(data.credit)}</b></div>
            <div className="card"><span className="muted">مانده</span><b>{formatRial(data.balance)}</b><span className="badge">{STATE_LABELS[party][data.state]}</span></div>
          </div>
          <DataTable
            columns={columns} rows={data.items} rowKey={(r) => r.id} searchable={false} emptyText="سندِ مؤثری ثبت نشده است."
            server={{ total: data.total, page, pageSize: 8, onPageChange: setPage, onSearch: () => {} }}
          />
        </>
      )}
      <div className="form-actions" style={{ marginTop: 12 }}><Button onClick={onClose}>بستن</Button></div>
    </FormDialog>
  );
}
