import { useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api, errorMessage } from "../api/client";
import type { RunDetail, Stage } from "../api/types";
import { Button } from "../components/Button";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { Form, SelectField, TextAreaField, TextField } from "../components/Form";
import { FormDialog } from "../components/FormDialog";
import { toFaDigits } from "../i18n/digits";
import { formatDateTime } from "../i18n/format";
import { DECISION_LABELS, PRODUCTION_STEPS, percent } from "../i18n/production";
import { parseWhole } from "../lib/number";
import { RunStatusBadge } from "../components/RunStatusBadge";

type Dialog = { kind: "log"; stage: Stage } | { kind: "pass" } | { kind: "fail" } | { kind: "decide" } | null;

export function RunPage() {
  const { id } = useParams();
  const runId = Number(id);
  const [run, setRun] = useState<RunDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [dialog, setDialog] = useState<Dialog>(null);
  const [busy, setBusy] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  // فرم‌ها
  const [good, setGood] = useState("");
  const [defective, setDefective] = useState("");
  const [scrap, setScrap] = useState("");
  const [reason, setReason] = useState("");
  const [defQty, setDefQty] = useState("0");
  const [decision, setDecision] = useState("");
  const [reworkStep, setReworkStep] = useState("");
  const [fieldError, setFieldError] = useState<Record<string, string>>({});

  const load = useCallback(async () => {
    try {
      setRun(await api<RunDetail>(`/runs/${runId}`));
      setLoadError(null);
    } catch (e) {
      setLoadError(errorMessage(e));
    } finally {
      setLoading(false);
    }
  }, [runId]);

  useEffect(() => {
    void load();
  }, [load]);

  const open = (d: Dialog) => {
    setDialog(d);
    setFormError(null);
    setFieldError({});
    setGood("");
    setDefective("");
    setScrap("");
    setReason("");
    setDefQty("0");
    setDecision("");
    setReworkStep("");
  };

  const send = async (path: string, body: unknown, done: string) => {
    setBusy(true);
    setFormError(null);
    try {
      const prev = run?.status;
      const next = await api<RunDetail>(`/runs/${runId}/${path}`, { method: "POST", body: body as Record<string, unknown> });
      setRun(next);
      setDialog(null);
      setNotice(next.status !== prev ? `${done} — وضعیت تولید: «${next.status === "qc" ? "کنترل کیفیت" : next.status === "completed" ? "تکمیل‌شده" : next.status === "rework" ? "دوباره‌کاری" : "در حال تولید"}».` : done);
    } catch (e) {
      setFormError(errorMessage(e));
      void load();
    } finally {
      setBusy(false);
    }
  };

  const submitLog = () => {
    if (dialog?.kind !== "log") return;
    const parse = (v: string) => (v.trim() === "" ? 0 : parseWhole(v));
    const [g, d, s] = [parse(good), parse(defective), parse(scrap)];
    const errs: Record<string, string> = {};
    if (g === null) errs.good = "عدد صحیح وارد کنید.";
    if (d === null) errs.defective = "عدد صحیح وارد کنید.";
    if (s === null) errs.scrap = "عدد صحیح وارد کنید.";
    if (Object.keys(errs).length) return setFieldError(errs);
    const total = (g ?? 0) + (d ?? 0) + (s ?? 0);
    if (total === 0) return setFormError("حداقل یکی از مقدارها را وارد کنید.");
    if (total > dialog.stage.wip) {
      setFieldError({});
      return setFormError(`مجموع (${toFaDigits(total)}) از ورودیِ باقی‌ماندهٔ این مرحله (${toFaDigits(dialog.stage.wip)}) بیشتر است.`);
    }
    return send("log", { step_code: dialog.stage.code, good: g, defective: d, scrap: s }, `نتیجهٔ مرحلهٔ «${dialog.stage.name}» ثبت شد`);
  };

  const submitFail = () => {
    const errs: Record<string, string> = {};
    if (reason.trim().length < 3) errs.reason = "علت رد را بنویسید (حداقل ۳ نویسه).";
    const q = defQty.trim() === "" ? 0 : parseWhole(defQty);
    const queue = run?.stages.find((s) => s.code === "qc")?.wip ?? 0;
    if (q === null) errs.defective_qty = "عدد صحیح وارد کنید.";
    else if (q > queue) errs.defective_qty = `تعداد معیوب (${toFaDigits(q)}) از قطعات در صف کنترل (${toFaDigits(queue)}) بیشتر است.`;
    else if (q === 0 && (run?.outstanding_defects ?? 0) === 0) errs.defective_qty = "حداقل یک قطعهٔ معیوب لازم است.";
    setFieldError(errs);
    if (Object.keys(errs).length) return;
    return send("qc", { result: "fail", reason, defective_qty: q }, "کنترل کیفیت «رد» ثبت شد؛ منتظر تصمیم مدیر");
  };

  const submitDecision = () => {
    if (!decision) return setFieldError({ decision: "تصمیم را انتخاب کنید." });
    if (decision === "rework" && !reworkStep) return setFieldError({ step: "مرحلهٔ بازگشت را انتخاب کنید." });
    return send("decision", { decision, ...(decision === "rework" ? { step_code: reworkStep } : {}) }, "تصمیم ثبت شد");
  };

  if (loading) return <div role="status">در حال بارگذاری…</div>;
  if (loadError || !run) {
    return (
      <>
        <div className="form-error" role="alert">{loadError ?? "تولید پیدا نشد."}</div>
        <p><Link className="link" to="/production">بازگشت به تولید</Link></p>
      </>
    );
  }

  const has = (a: RunDetail["actions"][number]) => run.actions.includes(a);
  const qc = run.stages.find((s) => s.code === "qc")!;
  const out = run.outstanding_defects;
  const preview =
    decision === "accept" ? `${toFaDigits(out)} قطعهٔ معیوب با عیب پذیرفته می‌شود و ${toFaDigits(run.final_good + out)} قطعه وارد انبار محصول می‌شود و سفارش «آماده تحویل» می‌شود.`
    : decision === "reject" ? `${toFaDigits(out)} قطعه ضایعات می‌شود و ${toFaDigits(run.final_good)} قطعهٔ سالم وارد انبار محصول می‌شود و سفارش «آماده تحویل» می‌شود.`
    : decision === "rework" ? `${toFaDigits(out)} قطعه به مرحلهٔ انتخابی برمی‌گردد و سفارش «دوباره‌کاری» می‌شود تا تولید ادامه یابد.`
    : "";

  return (
    <>
      <p className="muted"><Link className="link" to="/production">تولید</Link> / شمارهٔ {toFaDigits(run.id)}</p>
      <div className="page-head">
        <h1 className="page-title">تولید سفارش {toFaDigits(run.order_id)} <RunStatusBadge status={run.status} /></h1>
        <div className="row-actions">
          {has("qc") && qc.wip > 0 && out === 0 && <Button variant="primary" onClick={() => open({ kind: "pass" })}>قبول</Button>}
          {has("qc") && <Button variant="danger" onClick={() => open({ kind: "fail" })}>رد</Button>}
          {has("decide") && <Button variant="primary" onClick={() => open({ kind: "decide" })}>تصمیم دربارهٔ قطعات معیوب</Button>}
        </div>
      </div>
      <p className="muted">
        سفارش <Link className="link" to={`/orders/${run.order_id}`}>{toFaDigits(run.order_id)}</Link> — {run.customer_name}
      </p>
      {notice && <div className="card" role="status" style={{ marginBottom: 12 }}>{notice}</div>}
      {run.order_status === "ready" && <div className="card" role="status" style={{ marginBottom: 12 }}>سفارش آمادهٔ تحویل است.</div>}
      {run.pending_decision && <div className="form-error page-error" role="alert">کنترل کیفیت رد شده و منتظر تصمیم مدیر است ({toFaDigits(out)} قطعهٔ معیوب).</div>}

      <div className="summary-row" style={{ marginBottom: 16 }}>
        <div className="card"><span className="muted">تعداد سفارش</span><b>{toFaDigits(run.ordered_qty)}</b></div>
        <div className="card"><span className="muted">سالمِ نهایی</span><b>{toFaDigits(run.final_good)}</b></div>
        <div className="card"><span className="muted">معیوبِ بدون تکلیف</span><b>{toFaDigits(out)}</b></div>
        <div className="card"><span className="muted">نرخ ضایعات کل</span><b>{percent(run.waste_rate)}</b></div>
      </div>

      <section aria-labelledby="stages-h">
        <h2 id="stages-h">مراحل</h2>
        <div className="step-grid">
          {run.stages.map((st) => (
            <div key={st.code} className={`stage-card ${st.wip > 0 && st.code !== "qc" && has("log") ? "active" : ""}`}>
              <h3>{st.name}<span className="badge">{st.wip === 0 && st.input > 0 ? "کامل" : st.input === 0 ? "منتظر ورودی" : `باقی‌مانده ${toFaDigits(st.wip)}`}</span></h3>
              <dl>
                <div><dt>ورودی</dt><dd>{toFaDigits(st.input)}</dd></div>
                <div><dt>سالم</dt><dd>{toFaDigits(st.good)}</dd></div>
                <div><dt>معیوب</dt><dd>{toFaDigits(st.defective)}</dd></div>
                <div><dt>ضایعات</dt><dd>{toFaDigits(st.scrap)}</dd></div>
              </dl>
              <span className="muted">نرخ ضایعات: {percent(st.waste_rate)}</span>
              {st.code !== "qc" && has("log") && st.wip > 0 && (
                <Button className="big" variant="primary" onClick={() => open({ kind: "log", stage: st })}>ثبت نتیجه</Button>
              )}
            </div>
          ))}
        </div>
      </section>

      {run.checks.length > 0 && (
        <section className="section" aria-labelledby="checks-h">
          <h2 id="checks-h">کنترل کیفیت</h2>
          <ul>
            {run.checks.map((c) => (
              <li key={c.id}>
                {formatDateTime(c.created_at)} — {c.result === "pass" ? "قبول" : `رد: ${c.reason ?? ""}`}
                {c.decision ? ` — تصمیم: ${DECISION_LABELS[c.decision] ?? c.decision}${c.decided_by_name ? ` توسط ${c.decided_by_name}` : ""}` : c.result === "fail" ? " — بدون تصمیم" : ""}
              </li>
            ))}
          </ul>
        </section>
      )}

      {run.logs.length > 0 && (
        <section className="section" aria-labelledby="logs-h">
          <h2 id="logs-h">آخرین ثبت‌ها</h2>
          <ul>
            {run.logs.map((l) => (
              <li key={l.id}>
                {formatDateTime(l.at)} — {l.step_name}: سالم {toFaDigits(l.good)}، معیوب {toFaDigits(l.defective)}، ضایعات {toFaDigits(l.scrap)}{l.operator_name ? ` (${l.operator_name})` : ""}
              </li>
            ))}
          </ul>
        </section>
      )}

      <FormDialog open={dialog?.kind === "log"} title={dialog?.kind === "log" ? `ثبت نتیجه: ${dialog.stage.name}` : ""} onClose={() => !busy && setDialog(null)}>
        {dialog?.kind === "log" && (
          <Form onSubmit={submitLog} submitting={busy} error={formError} submitLabel="ثبت" onCancel={() => setDialog(null)}>
            <p>باقی‌ماندهٔ این مرحله: <b>{toFaDigits(dialog.stage.wip)}</b> قطعه</p>
            <div className="big-inputs form-grid">
              <TextField label="سالم" numeric value={good} onChange={setGood} error={fieldError.good} autoFocus />
              <TextField label="معیوب" numeric value={defective} onChange={setDefective} error={fieldError.defective} />
              <TextField label="ضایعات" numeric value={scrap} onChange={setScrap} error={fieldError.scrap} />
            </div>
            <Button onClick={() => { setGood(String(dialog.stage.wip)); setDefective(""); setScrap(""); }}>همهٔ باقی‌مانده سالم</Button>
          </Form>
        )}
      </FormDialog>

      <ConfirmDialog
        open={dialog?.kind === "pass"} title="قبول کنترل کیفیت" busy={busy} confirmLabel="قبول"
        onConfirm={() => void send("qc", { result: "pass" }, "کنترل کیفیت «قبول» شد")} onCancel={() => setDialog(null)}
      >
        {toFaDigits(qc.wip)} قطعه سالم تأیید می‌شود، مجموع {toFaDigits(run.final_good + qc.wip)} قطعه وارد انبار محصول می‌شود و سفارش «آماده تحویل» می‌شود.
        {formError && <div className="form-error" role="alert">{formError}</div>}
      </ConfirmDialog>

      <FormDialog open={dialog?.kind === "fail"} title="رد کنترل کیفیت" onClose={() => !busy && setDialog(null)}>
        <Form onSubmit={submitFail} submitting={busy} error={formError} submitLabel="ثبت رد" onCancel={() => setDialog(null)}>
          <TextAreaField label="علت رد" required value={reason} onChange={setReason} error={fieldError.reason} />
          <TextField label={`تعداد قطعهٔ معیوبِ این بازرسی (از ${toFaDigits(qc.wip)} قطعهٔ در صف)`} numeric value={defQty} onChange={setDefQty} error={fieldError.defective_qty}
            hint="اگر فقط معیوب‌های مراحل قبل مدنظر است صفر بگذارید." />
        </Form>
      </FormDialog>

      <FormDialog open={dialog?.kind === "decide"} title="قطعات معیوب: تصمیم مدیر" onClose={() => !busy && setDialog(null)}>
        <Form onSubmit={submitDecision} submitting={busy} error={formError} submitLabel="ثبت تصمیم" onCancel={() => setDialog(null)}>
          <p>تعداد قطعهٔ معیوبِ بدون تکلیف: <b>{toFaDigits(out)}</b></p>
          <SelectField label="تصمیم" required value={decision} onChange={setDecision} error={fieldError.decision} placeholder="انتخاب کنید…"
            options={Object.entries(DECISION_LABELS).map(([value, label]) => ({ value, label }))} />
          {decision === "rework" && (
            <SelectField label="بازگشت به مرحلهٔ" required value={reworkStep} onChange={setReworkStep} error={fieldError.step} placeholder="انتخاب کنید…"
              options={PRODUCTION_STEPS.map((s) => ({ value: s.code, label: s.name }))} />
          )}
          {preview && <div className="preview-box" role="status">{preview}</div>}
        </Form>
      </FormDialog>
    </>
  );
}
