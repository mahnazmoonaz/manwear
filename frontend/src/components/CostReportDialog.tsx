import { useEffect, useState } from "react";
import { api, errorMessage } from "../api/client";
import type { CostReport } from "../api/types";
import { useCan } from "../auth/AuthContext";
import { toFaDigits } from "../i18n/digits";
import { formatDateTime, formatNumber, formatRial } from "../i18n/format";
import { Button } from "./Button";
import { ConfirmDialog } from "./ConfirmDialog";
import { FormDialog } from "./FormDialog";

/** گزارش بهای تمام‌شدهٔ یک سفارش: مواد مصرفی (میانگین موزون)، دستمزد مراحل، سربار و بهای هر واحد */
export function CostReportDialog({ orderId, onClose }: { orderId: number; onClose: () => void }) {
  const canRefresh = useCan("costing:edit");
  const [report, setReport] = useState<CostReport | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [confirm, setConfirm] = useState(false);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    api<CostReport>(`/orders/${orderId}/cost`).then(setReport).catch((e) => setError(errorMessage(e)));
  }, [orderId]);

  const refresh = async () => {
    setBusy(true);
    try {
      setReport(await api<CostReport>(`/orders/${orderId}/cost/refresh`, { method: "POST" }));
      setError(null);
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
      setConfirm(false);
    }
  };

  return (
    <FormDialog open title={`بهای تمام‌شدهٔ سفارش ${toFaDigits(orderId)}`} onClose={onClose}>
      {error && <div className="form-error" role="alert">{error}</div>}
      {report && (
        <>
          <p role="status">
            {report.frozen ? <span className="badge ok">ثابت‌شده در لحظهٔ تحویل{report.frozen_at ? ` (${formatDateTime(report.frozen_at)})` : ""}</span> : <span className="badge warn">محاسبهٔ موقت (هنوز تحویل نشده)</span>}
          </p>
          {report.warnings.length > 0 && (
            <ul role="alert" className="form-error">{report.warnings.map((w) => <li key={w.code + w.message}>{w.message}</li>)}</ul>
          )}
          <h3>مواد مصرفی</h3>
          <div className="table-wrap"><table className="data">
            <thead><tr><th scope="col">ماده</th><th scope="col">مقدار</th><th scope="col">میانگین موزون</th><th scope="col">مبلغ</th></tr></thead>
            <tbody>{report.materials.map((m) => (
              <tr key={m.material_id}><td>{m.name}</td><td>{formatNumber(m.qty)} {m.unit}</td><td>{m.avg_cost === null ? "—" : formatRial(m.avg_cost)}</td><td>{formatRial(m.amount)}</td></tr>
            ))}</tbody>
          </table></div>
          <h3>دستمزد مراحل</h3>
          <div className="table-wrap"><table className="data">
            <thead><tr><th scope="col">مرحله</th><th scope="col">نرخ هر قطعه</th><th scope="col">قطعهٔ پردازش‌شده</th><th scope="col">مبلغ</th></tr></thead>
            <tbody>{report.labor.map((l) => (
              <tr key={l.step_code}><td>{l.name}</td><td>{l.rate === null ? "تعریف نشده" : formatRial(l.rate)}</td><td>{formatNumber(l.qty)}</td><td>{formatRial(l.amount)}</td></tr>
            ))}</tbody>
          </table></div>
          <dl className="info-grid" style={{ marginTop: 16 }}>
            <div><dt>جمع مواد</dt><dd>{formatRial(report.materials_cost)}</dd></div>
            <div><dt>جمع دستمزد</dt><dd>{formatRial(report.labor_cost)}</dd></div>
            <div><dt>سربار{report.overhead.percent !== null ? ` (${toFaDigits(report.overhead.percent)}٪ از ${report.overhead.base === "labor" ? "دستمزد" : "مواد"})` : ""}</dt><dd>{formatRial(report.overhead_cost)}</dd></div>
            <div><dt>بهای تمام‌شدهٔ سفارش</dt><dd>{formatRial(report.total_cost)}</dd></div>
            <div><dt>{report.provisional ? "تعداد سالمِ تولیدشده" : "تعداد سالمِ تحویل‌شده"}</dt><dd>{formatNumber(report.qty)}</dd></div>
            <div><dt>بهای هر واحد</dt><dd>{report.unit_cost === null ? "—" : formatRial(report.unit_cost)}</dd></div>
          </dl>
        </>
      )}
      <div className="form-actions" style={{ marginTop: 12 }}>
        {canRefresh && report?.frozen && <Button disabled={busy} onClick={() => setConfirm(true)}>محاسبهٔ مجدد با نرخ‌های فعلی</Button>}
        <Button onClick={onClose}>بستن</Button>
      </div>
      <ConfirmDialog open={confirm} title="محاسبهٔ مجدد بهای تمام‌شده" busy={busy} confirmLabel="محاسبهٔ مجدد" onConfirm={() => void refresh()} onCancel={() => setConfirm(false)}>
        بهای این سفارش با نرخ‌های فعلی پارامترها دوباره محاسبه و جایگزین مقدار ثابت‌شده می‌شود. قبل و بعد در لاگ ممیزی ثبت می‌شود.
      </ConfirmDialog>
    </FormDialog>
  );
}
