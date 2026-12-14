import { useState } from "react";
import { api, downloadFile, errorMessage } from "../api/client";
import type { FinanceReport, PartyAmount } from "../api/financeReports";
import { toFaDigits } from "../i18n/digits";
import { formatNumber, formatRial } from "../i18n/format";
import { jalaliMonthLength, jalaliToIso, todayJalali } from "../lib/jalali";
import { Button } from "./Button";
import { DataTable, type Column } from "./DataTable";
import { JalaliDatePicker } from "./JalaliDatePicker";

function monthBounds() {
  const t = todayJalali();
  return { from: jalaliToIso({ jy: t.jy, jm: t.jm, jd: 1 }), to: jalaliToIso({ jy: t.jy, jm: t.jm, jd: jalaliMonthLength(t.jy, t.jm) }) };
}

const partyColumns = (header: string): Column<PartyAmount>[] => [
  { key: "name", header },
  { key: "amount", header: "مبلغ", render: (x) => formatRial(x.amount), searchText: () => "" },
];

/** گزارش مالی: فروش، هزینه، سود، جریان نقدی و بدهی‌ها برای یک بازه (همان اعداد خروجی Excel/CSV) */
export function FinanceReportsTab() {
  const initial = monthBounds();
  const [from, setFrom] = useState(initial.from);
  const [to, setTo] = useState(initial.to);
  const [report, setReport] = useState<FinanceReport | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const check = () => {
    if (!from || !to) return setError("بازهٔ زمانی را کامل انتخاب کنید."), false;
    if (to < from) return setError("تاریخ پایان نباید قبل از تاریخ شروع باشد."), false;
    setError(null);
    return true;
  };
  const show = async () => {
    if (!check()) return;
    setBusy(true);
    try {
      setReport(await api<FinanceReport>("/finance/reports/summary", { query: { from, to } }));
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };
  const download = async (format: "xlsx" | "csv") => {
    if (!check()) return;
    setBusy(true);
    try {
      await downloadFile("/finance/reports/summary", { from, to, format }, `finance_${from}_${to}.${format}`);
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };

  const s = report?.summary;
  const cards: [string, string][] = s
    ? [["فروش", formatRial(s.sales)], ["هزینه", formatRial(s.expenses)], ["سود (فروش − هزینه)", formatRial(s.profit)],
       ["ورودی نقد", formatRial(s.cash_in)], ["خروجی نقد", formatRial(s.cash_out)], ["جریان نقدی خالص", formatRial(s.net_cash)],
       ["مطالبات از مشتریان", formatRial(s.receivables)], ["بدهی به تأمین‌کنندگان", formatRial(s.payables)]]
    : [];

  return (
    <>
      <div className="card">
        <div className="form-grid">
          <JalaliDatePicker label="از تاریخ" required value={from} onChange={setFrom} />
          <JalaliDatePicker label="تا تاریخ" required value={to} onChange={setTo} />
        </div>
        {error && <div className="form-error" role="alert" style={{ marginTop: 12 }}>{error}</div>}
        <div className="form-actions" style={{ marginTop: 12 }}>
          <Button variant="primary" disabled={busy} onClick={() => void show()}>نمایش گزارش</Button>
          <Button disabled={busy} onClick={() => void download("xlsx")}>خروجی Excel</Button>
          <Button disabled={busy} onClick={() => void download("csv")}>خروجی CSV</Button>
        </div>
      </div>
      {report && s && (
        <>
          <p className="muted">{report.basis} بدهی‌ها تا پایان بازه محاسبه شده‌اند.</p>
          <div className="summary-row" style={{ margin: "16px 0" }}>
            {cards.map(([label, value]) => (
              <div className="card" key={label}><span className="muted">{label}</span><b>{value}</b></div>
            ))}
          </div>
          {s.draft_count > 0 && (
            <div className="preview-box" role="status" style={{ marginBottom: 16 }}>
              {formatNumber(s.draft_count)} سند پیش‌نویس به مبلغ {formatRial(s.draft_amount)} در این بازه هست که هنوز در اعداد نیامده است.
            </div>
          )}
          <h2>فروش به تفکیک مشتری</h2>
          <DataTable columns={partyColumns("مشتری")} rows={report.sales_by_customer} rowKey={(x) => `${x.party_id}-${x.name}`} searchable={false} emptyText="در این بازه فروشی ثبت نشده است." />
          <h2 style={{ marginTop: 24 }}>هزینه به تفکیک تأمین‌کننده</h2>
          <DataTable columns={partyColumns("تأمین‌کننده")} rows={report.expenses_by_supplier} rowKey={(x) => `${x.party_id}-${x.name}`} searchable={false} emptyText="در این بازه هزینه‌ای ثبت نشده است." />
          <h2 style={{ marginTop: 24 }}>مشتریان بدهکار (تا {toFaDigits(report.as_of)})</h2>
          <DataTable columns={partyColumns("مشتری")} rows={report.receivable_accounts} rowKey={(x) => `${x.party_id}`} searchable={false} emptyText="مشتری بدهکاری نیست." />
          <h2 style={{ marginTop: 24 }}>تأمین‌کنندگان طلبکار (تا {toFaDigits(report.as_of)})</h2>
          <DataTable columns={partyColumns("تأمین‌کننده")} rows={report.payable_accounts} rowKey={(x) => `${x.party_id}`} searchable={false} emptyText="بدهی به تأمین‌کننده‌ای نیست." />
        </>
      )}
    </>
  );
}
