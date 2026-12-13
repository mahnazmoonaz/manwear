import { useEffect, useState } from "react";
import { api, ApiError, errorMessage } from "../api/client";
import type { CostParams } from "../api/types";
import { useCan } from "../auth/AuthContext";
import { toFaDigits } from "../i18n/digits";
import { formatRial } from "../i18n/format";
import { parseWhole } from "../lib/number";
import { Button } from "./Button";
import { SelectField, TextField } from "./Form";

/** نرخ دستمزد هر مرحله (ریال به‌ازای هر قطعه) و درصد/مبنای سربار؛ ویرایش فقط برای مدیر */
export function CostParamsCard() {
  const canEdit = useCan("costing:edit");
  const [params, setParams] = useState<CostParams | null>(null);
  const [rates, setRates] = useState<Record<string, string>>({});
  const [percent, setPercent] = useState("");
  const [base, setBase] = useState("labor");
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const fill = (p: CostParams) => {
    setParams(p);
    setRates(Object.fromEntries(p.labor_rates.map((r) => [r.step_code, r.amount === null ? "" : String(r.amount)])));
    setPercent(p.overhead ? String(p.overhead.percent) : "");
    setBase(p.overhead?.base ?? "labor");
  };

  useEffect(() => {
    api<CostParams>("/costing/params").then(fill).catch((e) => setError(errorMessage(e)));
  }, []);

  const save = async () => {
    const errs: Record<string, string> = {};
    const labor_rates: { step_code: string; amount: number }[] = [];
    for (const [code, raw] of Object.entries(rates)) {
      if (raw.trim() === "") continue;
      const v = parseWhole(raw);
      if (v === null) errs[code] = "عدد صحیح (ریال) وارد کنید.";
      else labor_rates.push({ step_code: code, amount: v });
    }
    let overhead: { percent: number; base: string } | undefined;
    if (percent.trim() !== "") {
      const n = Number(percent.replace(/٫/g, "."));
      if (!Number.isFinite(n) || n < 0 || n > 500 || !/^\d+(\.\d{1,2})?$/.test(percent.replace(/٫/g, "."))) errs.percent = "عددی بین ۰ و ۵۰۰ (حداکثر ۲ رقم اعشار) وارد کنید.";
      else overhead = { percent: n, base };
    }
    setErrors(errs);
    if (Object.keys(errs).length) return;
    if (labor_rates.length === 0 && !overhead) return setError("حداقل یک نرخ یا درصد سربار را وارد کنید.");
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      fill(await api<CostParams>("/costing/params", { method: "PUT", body: { labor_rates, ...(overhead ? { overhead } : {}) } }));
      setNotice("پارامترها ذخیره شد. سفارش‌های تحویل‌شده با نرخ‌های قبلی ثابت می‌مانند.");
    } catch (e) {
      if (e instanceof ApiError) setErrors(e.fieldErrors);
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };

  if (!params) return error ? <div className="form-error" role="alert">{error}</div> : <div role="status">در حال بارگذاری…</div>;
  return (
    <section className="card" aria-labelledby="params-h" style={{ marginBottom: 16 }}>
      <h2 id="params-h" style={{ marginTop: 0 }}>پارامترهای بهای تمام‌شده</h2>
      <p className="muted">دستمزد هر مرحله = نرخ (ریال به‌ازای هر قطعه) × تعداد قطعهٔ پردازش‌شده در آن مرحله.</p>
      {error && <div className="form-error" role="alert">{error}</div>}
      {notice && <div role="status" style={{ marginBottom: 8 }}>{notice}</div>}
      <div className="form-grid">
        {params.labor_rates.map((r) =>
          canEdit ? (
            <TextField key={r.step_code} label={`نرخ ${r.step_name} (ریال)`} numeric value={rates[r.step_code] ?? ""} onChange={(v) => setRates((x) => ({ ...x, [r.step_code]: v }))} error={errors[r.step_code]} />
          ) : (
            <div key={r.step_code}><span className="muted">نرخ {r.step_name}</span><br /><b>{r.amount === null ? "تعریف نشده" : formatRial(r.amount)}</b></div>
          ),
        )}
      </div>
      <h3>سربار</h3>
      {canEdit ? (
        <div className="form-grid">
          <TextField label="درصد سربار" numeric value={percent} onChange={setPercent} error={errors.percent} />
          <SelectField label="درصد از" value={base} onChange={setBase} options={[{ value: "labor", label: "دستمزد" }, { value: "materials", label: "مواد" }]} />
        </div>
      ) : (
        <p>{params.overhead ? `${toFaDigits(params.overhead.percent)}٪ از ${params.overhead.base === "labor" ? "دستمزد" : "مواد"}` : "تعریف نشده"}</p>
      )}
      {canEdit && <div className="form-actions" style={{ marginTop: 12 }}><Button variant="primary" disabled={busy} onClick={() => void save()}>ذخیرهٔ پارامترها</Button></div>}
    </section>
  );
}
