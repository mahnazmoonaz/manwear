import { useMemo, useState } from "react";
import { api, downloadFile, errorMessage } from "../api/client";
import type { InventoryReport, ProductionReport, SalesReport } from "../api/types";
import { useCan } from "../auth/AuthContext";
import { Button } from "../components/Button";
import { DataTable, type Column } from "../components/DataTable";
import { JalaliDatePicker } from "../components/JalaliDatePicker";
import { toFaDigits } from "../i18n/digits";
import { formatNumber, formatRial } from "../i18n/format";
import { percent } from "../i18n/production";
import { jalaliMonthLength, jalaliToIso, todayJalali } from "../lib/jalali";

type Kind = "sales" | "production" | "inventory";
type Report = SalesReport | ProductionReport | InventoryReport;

const KINDS: { kind: Kind; label: string; permission: string }[] = [
  { kind: "sales", label: "فروش", permission: "report:sales" },
  { kind: "production", label: "تولید", permission: "report:production" },
  { kind: "inventory", label: "انبار", permission: "report:inventory" },
];

function monthBounds() {
  const t = todayJalali();
  return { from: jalaliToIso({ jy: t.jy, jm: t.jm, jd: 1 }), to: jalaliToIso({ jy: t.jy, jm: t.jm, jd: jalaliMonthLength(t.jy, t.jm) }) };
}

function Summary({ items }: { items: [string, string][] }) {
  return (
    <div className="summary-row" style={{ margin: "16px 0" }}>
      {items.map(([label, value]) => (
        <div className="card" key={label}><span className="muted">{label}</span><b>{value}</b></div>
      ))}
    </div>
  );
}

function SalesView({ r }: { r: SalesReport }) {
  const rows: Column<SalesReport["rows"][number]>[] = [
    { key: "order_id", header: "سفارش", render: (x) => toFaDigits(x.order_id) },
    { key: "customer_name", header: "مشتری" },
    { key: "delivered_date_jalali", header: "تاریخ تحویل", render: (x) => toFaDigits(x.delivered_date_jalali) },
    { key: "qty", header: "تعداد", render: (x) => formatNumber(x.qty) },
    { key: "amount", header: "مبلغ", render: (x) => formatRial(x.amount) },
  ];
  const byProduct: Column<SalesReport["by_product"][number]>[] = [
    { key: "product_name", header: "محصول" },
    { key: "qty", header: "تعداد", render: (x) => formatNumber(x.qty) },
    { key: "amount", header: "مبلغ", render: (x) => formatRial(x.amount) },
  ];
  return (
    <>
      <Summary items={[["تعداد سفارش تحویل‌شده", formatNumber(r.summary.orders_count)], ["تعداد قطعه", formatNumber(r.summary.delivered_qty)], ["فروش", formatRial(r.summary.sales_amount)], ["دریافت‌شده در بازه", formatRial(r.summary.received_amount)]]} />
      <h2>سفارش‌ها</h2>
      <DataTable columns={rows} rows={r.rows} rowKey={(x) => x.order_id} searchable={false} emptyText="در این بازه سفارشی تحویل نشده است." />
      <h2 style={{ marginTop: 24 }}>به تفکیک محصول</h2>
      <DataTable columns={byProduct} rows={r.by_product} rowKey={(x) => x.product_name} searchable={false} />
    </>
  );
}

function ProductionView({ r }: { r: ProductionReport }) {
  const s = r.summary;
  const rows: Column<ProductionReport["rows"][number]>[] = [
    { key: "name", header: "مرحله" },
    { key: "good", header: "سالم", render: (x) => formatNumber(x.good) },
    { key: "defective", header: "معیوب", render: (x) => formatNumber(x.defective) },
    { key: "scrap", header: "ضایعات", render: (x) => formatNumber(x.scrap) },
    { key: "processed", header: "کل پردازش‌شده", render: (x) => formatNumber(x.processed) },
    { key: "waste_rate", header: "نرخ ضایعات", render: (x) => percent(x.waste_rate) },
  ];
  return (
    <>
      <Summary items={[["تولید شروع‌شده", formatNumber(s.runs_started)], ["تولید تکمیل‌شده", formatNumber(s.completed_runs)], ["محصول نهایی", formatNumber(s.finished_goods)], ["قبول / رد کیفیت", `${formatNumber(s.qc_pass)} / ${formatNumber(s.qc_fail)}`], ["نرخ ضایعات", percent(s.waste_rate)]]} />
      <DataTable columns={rows} rows={r.rows} rowKey={(x) => x.code} searchable={false} />
    </>
  );
}

function InventoryView({ r }: { r: InventoryReport }) {
  const rows: Column<InventoryReport["rows"][number]>[] = [
    { key: "name", header: "ماده", render: (x) => (<>{x.name} ({x.unit}){x.below_min && <> <span className="badge off">زیر حداقل</span></>}</>), searchText: (x) => x.name },
    { key: "opening", header: "ابتدای بازه", render: (x) => formatNumber(x.opening) },
    { key: "receipts", header: "رسید", render: (x) => formatNumber(x.receipts) },
    { key: "issues", header: "حواله", render: (x) => formatNumber(x.issues) },
    { key: "returns", header: "برگشت", render: (x) => formatNumber(x.returns) },
    { key: "adjustments", header: "اصلاح", render: (x) => formatNumber(x.adjustments) },
    { key: "closing", header: "پایان بازه", render: (x) => formatNumber(x.closing) },
    { key: "receipts_value", header: "ارزش رسیدها", render: (x) => formatRial(x.receipts_value) },
  ];
  return (
    <>
      <Summary items={[["تعداد مواد", formatNumber(r.summary.materials_count)], ["مواد زیر حداقل", formatNumber(r.summary.below_min_count)], ["ارزش رسیدها", formatRial(r.summary.receipts_value)]]} />
      <DataTable columns={rows} rows={r.rows} rowKey={(x) => x.material_id} pageSize={20} searchPlaceholder="جستجو در نام ماده…" />
    </>
  );
}

export function ReportsPage() {
  const canSales = useCan("report:sales");
  const canProduction = useCan("report:production");
  const canInventory = useCan("report:inventory");
  const allowed = useMemo(() => KINDS.filter((k) => ({ sales: canSales, production: canProduction, inventory: canInventory })[k.kind]), [canSales, canProduction, canInventory]);
  const initial = useMemo(monthBounds, []);
  const [kind, setKind] = useState<Kind | null>(null);
  const [from, setFrom] = useState(initial.from);
  const [to, setTo] = useState(initial.to);
  const [report, setReport] = useState<Report | null>(null);
  const [shown, setShown] = useState<{ kind: Kind; from: string; to: string } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const current = kind ?? allowed[0]?.kind ?? null;
  if (current === null) return <div className="card" role="alert">شما به هیچ‌یک از گزارش‌ها دسترسی ندارید.</div>;

  const check = () => {
    if (!from || !to) return setError("بازهٔ زمانی را کامل انتخاب کنید.");
    if (to < from) return setError("تاریخ پایان نباید قبل از تاریخ شروع باشد.");
    setError(null);
    return true;
  };

  const show = async () => {
    if (!check()) return;
    setBusy(true);
    try {
      setReport(await api<Report>(`/reports/${current}`, { query: { from, to } }));
      setShown({ kind: current, from, to });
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
      await downloadFile(`/reports/${current}`, { from, to, format }, `${current}_${from}_${to}.${format}`);
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <>
      <div className="page-head">
        <h1 className="page-title">گزارش‌ها</h1>
        <div className="row-actions" role="tablist" aria-label="نوع گزارش">
          {allowed.map((k) => (
            <Button key={k.kind} role="tab" aria-selected={current === k.kind} variant={current === k.kind ? "primary" : "default"}
              onClick={() => { setKind(k.kind); setReport(null); setShown(null); }}>{k.label}</Button>
          ))}
        </div>
      </div>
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
        <p className="muted">بازه شامل روز شروع و روز پایان (به وقت ایران) است؛ با بازهٔ ثابت همیشه همان اعداد را می‌گیرید.</p>
      </div>
      {report && shown?.kind === "sales" && <SalesView r={report as SalesReport} />}
      {report && shown?.kind === "production" && <ProductionView r={report as ProductionReport} />}
      {report && shown?.kind === "inventory" && <InventoryView r={report as InventoryReport} />}
    </>
  );
}
