import { useEffect, useState } from "react";
import { api, errorMessage } from "../api/client";
import type { ImportResult, ImportTemplate } from "../api/types";
import { Button } from "../components/Button";
import { DataTable } from "../components/DataTable";
import { toFaDigits } from "../i18n/digits";
import { formatNumber } from "../i18n/format";

// ترتیب پیشنهادی: هر مرحله به قبلی وابسته است
const KINDS: { key: string; label: string }[] = [
  { key: "materials", label: "۱) مواد اولیه" },
  { key: "products", label: "۲) محصولات و انواع (سایز/رنگ/sku)" },
  { key: "bom", label: "۳) BOM (مصرف مواد هر محصول)" },
  { key: "opening_stock", label: "۴) موجودی اول دوره مواد (بعد از مواد اولیه)" },
  { key: "customers", label: "مشتریان" },
  { key: "suppliers", label: "تأمین‌کنندگان" },
];

function readFile(file: File): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result ?? ""));
    reader.onerror = () => reject(new Error("read"));
    reader.readAsText(file, "utf-8");
  });
}

export function ImportPage() {
  const [kind, setKind] = useState("materials");
  const [template, setTemplate] = useState<ImportTemplate | null>(null);
  const [fileName, setFileName] = useState("");
  const [text, setText] = useState("");
  const [checked, setChecked] = useState<ImportResult | null>(null);
  const [done, setDone] = useState<ImportResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    setTemplate(null);
    setChecked(null);
    setDone(null);
    setError(null);
    api<ImportTemplate>(`/import/${kind}/template`).then(setTemplate).catch((e) => setError(errorMessage(e)));
  }, [kind]);

  const resetResults = () => { setChecked(null); setDone(null); setError(null); };

  const onFile = async (file: File | undefined) => {
    resetResults();
    if (!file) { setFileName(""); setText(""); return; }
    try {
      setText(await readFile(file));
      setFileName(file.name);
    } catch {
      setError("خواندن فایل ممکن نشد.");
    }
  };

  const downloadTemplate = () => {
    if (!template) return;
    const url = URL.createObjectURL(new Blob(["\ufeff", template.csv], { type: "text/csv;charset=utf-8" }));
    const a = document.createElement("a");
    a.href = url;
    a.download = `${kind}-template.csv`;
    document.body.appendChild(a);
    a.click();
    a.remove();
    URL.revokeObjectURL(url);
  };

  const run = async (dryRun: boolean) => {
    setBusy(true);
    setError(null);
    try {
      const r = await api<ImportResult>(`/import/${kind}`, { method: "POST", body: { csv: text, dry_run: dryRun } });
      if (dryRun) { setChecked(r); setDone(null); } else { setDone(r); setChecked(null); }
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };

  const canCommit = !!checked && checked.errors.length === 0 && checked.created > 0;
  return (
    <>
      <h1 className="page-title">ورود داده از CSV</h1>
      <div className="card" style={{ marginBottom: 16 }}>
        <div className="field">
          <label htmlFor="imp-kind">چه داده‌ای وارد شود؟</label>
          <select id="imp-kind" className="input" value={kind} onChange={(e) => setKind(e.target.value)}>
            {KINDS.map((k) => <option key={k.key} value={k.key}>{k.label}</option>)}
          </select>
        </div>
        <p className="muted">ترتیب درست: اول مواد اولیه، بعد محصولات، بعد BOM، و موجودی اول دوره فقط یک‌بار بعد از ثبت مواد. ردیفی که از قبل ثبت شده باشد رد می‌شود و تغییر نمی‌کند.</p>
        {template && (
          <>
            <h2>ستون‌های فایل</h2>
            <ul>
              {template.columns.map((c) => (
                <li key={c.name}><b dir="ltr">{c.name}</b> {c.required ? "(الزامی)" : "(اختیاری)"} — {c.hint}</li>
              ))}
            </ul>
            <Button onClick={downloadTemplate}>دانلود فایل الگو</Button>
            <p className="muted">فایل را در Excel پر کن و با «Save As ← CSV UTF-8» ذخیره کن.</p>
          </>
        )}
      </div>

      <div className="card">
        <div className="field">
          <label htmlFor="imp-file">فایل CSV</label>
          <input id="imp-file" className="input" type="file" accept=".csv,.txt,text/csv" onChange={(e) => void onFile(e.target.files?.[0])} />
        </div>
        {error && <div className="form-error" role="alert" style={{ marginTop: 12 }}>{error}</div>}
        <div className="form-actions" style={{ marginTop: 12 }}>
          <Button variant="primary" disabled={busy || !text} onClick={() => void run(true)}>بررسی فایل</Button>
          <Button variant="primary" disabled={busy || !canCommit} onClick={() => void run(false)}>ثبت نهایی</Button>
        </div>
        {fileName && <p className="muted">فایل انتخاب‌شده: {fileName}</p>}
      </div>

      {checked && (
        <div className="card" style={{ marginTop: 16 }} role="status">
          <h2>نتیجهٔ بررسی (هنوز چیزی ثبت نشده)</h2>
          <p>
            کل ردیف‌ها: {formatNumber(checked.total_rows)} — ثبت‌شدنی: {formatNumber(checked.created)} — از قبل موجود: {formatNumber(checked.skipped)} — خطا: {formatNumber(checked.errors.length)}
          </p>
          {checked.errors.length > 0 && (
            <>
              <div className="form-error">تا وقتی همهٔ خطاها رفع نشود هیچ‌چیز ثبت نمی‌شود. شمارهٔ ردیف همان شمارهٔ سطر فایل است (سطر ۱ = عنوان).</div>
              <DataTable searchable={false} rows={checked.errors} rowKey={(r) => r.row}
                columns={[{ key: "row", header: "ردیف", render: (r) => toFaDigits(r.row) }, { key: "message", header: "خطا" }]} />
            </>
          )}
          {checked.errors.length === 0 && checked.created === 0 && <p>همهٔ ردیف‌ها از قبل ثبت شده‌اند؛ چیزی برای ثبت نیست.</p>}
          {checked.errors.length === 0 && checked.created > 0 && <p>فایل سالم است؛ برای ثبت، «ثبت نهایی» را بزن.</p>}
          {checked.skipped_rows.length > 0 && (
            <DataTable searchable={false} rows={checked.skipped_rows} rowKey={(r) => r.row}
              columns={[{ key: "row", header: "ردیف رد‌شده", render: (r) => toFaDigits(r.row) }, { key: "message", header: "علت" }]} />
          )}
        </div>
      )}
      {done && (
        <div className="preview-box" style={{ marginTop: 16 }} role="status">
          ثبت شد: {formatNumber(done.created)} رکورد جدید ({formatNumber(done.skipped)} ردیف از قبل موجود بود و رد شد).
        </div>
      )}
    </>
  );
}
