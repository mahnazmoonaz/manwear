import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { api, errorMessage } from "../api/client";
import type { AiAnswer, AiEvidence, AiStatus, AiSuggestion, AnalyzeResult } from "../api/types";
import { useServerList } from "../api/useServerList";
import { Button } from "../components/Button";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { DataTable } from "../components/DataTable";
import { Form, TextAreaField, TextField } from "../components/Form";
import { FormDialog } from "../components/FormDialog";
import { toFaDigits } from "../i18n/digits";
import { formatDateTime } from "../i18n/format";
import { AI_KIND_LABELS, AI_STATUS_LABELS, ENTITY_LABELS, TOOL_LABELS, describeAction, recordPath } from "../i18n/ai";
import { parseWhole } from "../lib/number";

// ====================== پرسش‌وپاسخ ======================

interface Turn { id: number; question: string; answer?: AiAnswer; error?: string }

function Sources({ answer }: { answer: AiAnswer }) {
  if (answer.sources.length === 0) return <p className="muted">این پاسخ از هیچ داده‌ای از سامانه استفاده نکرده است.</p>;
  return (
    <details>
      <summary>منبع داده ({toFaDigits(answer.sources.length)} ابزار)</summary>
      <ul style={{ margin: 0, paddingInlineStart: 18 }}>
        {answer.sources.map((s, i) => (
          <li key={`${s.tool}-${i}`}>
            {TOOL_LABELS[s.tool] ?? s.tool} — زمان داده: {formatDateTime(s.as_of)}
            {s.records.length > 0 && (
              <>
                {" — "}
                {s.records.slice(0, 8).map((r) => {
                  const path = recordPath(r.entity, r.id);
                  const text = `${ENTITY_LABELS[r.entity] ?? r.entity} ${toFaDigits(r.id)}`;
                  return <span key={`${r.entity}-${r.id}`} style={{ marginInlineEnd: 8 }}>{path ? <Link className="link" to={path}>{text}</Link> : text}</span>;
                })}
                {s.records.length > 8 && <span className="muted">و {toFaDigits(s.records.length - 8)} مورد دیگر</span>}
              </>
            )}
          </li>
        ))}
      </ul>
    </details>
  );
}

function Chat({ enabled }: { enabled: boolean }) {
  const [turns, setTurns] = useState<Turn[]>([]);
  const [question, setQuestion] = useState("");
  const [busy, setBusy] = useState(false);
  const [fieldError, setFieldError] = useState<string | undefined>();
  const nextId = useRef(1);

  const send = async () => {
    const q = question.trim();
    if (q.length < 2) return setFieldError("سؤال را بنویسید (حداقل ۲ نویسه).");
    setFieldError(undefined);
    const id = nextId.current++;
    setTurns((t) => [...t, { id, question: q }]);
    setQuestion("");
    setBusy(true);
    try {
      const answer = await api<AiAnswer>("/ai/ask", { method: "POST", body: { question: q } });
      setTurns((t) => t.map((x) => (x.id === id ? { ...x, answer } : x)));
    } catch (e) {
      setTurns((t) => t.map((x) => (x.id === id ? { ...x, error: errorMessage(e) } : x)));
    } finally {
      setBusy(false);
    }
  };

  return (
    <section aria-labelledby="chat-h" className="card">
      <h2 id="chat-h">پرسش از دستیار</h2>
      <p className="muted">دستیار فقط از دادهٔ سامانه و فقط در حد دسترسی شما پاسخ می‌دهد و هیچ‌چیز را تغییر نمی‌دهد. عددی که به داده واقعی ارجاع نداشته باشد نمایش داده نمی‌شود. این گفت‌وگو ذخیره نمی‌شود.</p>
      <div role="log" aria-live="polite" style={{ display: "grid", gap: 12, margin: "12px 0" }}>
        {turns.map((t) => (
          <div key={t.id} style={{ display: "grid", gap: 6 }}>
            <div className="preview-box"><b>شما:</b> {t.question}</div>
            {t.error && <div className="form-error" role="alert">{t.error}</div>}
            {!t.answer && !t.error && <div role="status" className="muted">دستیار در حال بررسی داده‌هاست…</div>}
            {t.answer && (
              <div className="card" style={{ padding: 12 }}>
                {t.answer.answer_withheld && <span className="badge warn">پاسخ بدون ارجاع به داده</span>}
                <p style={{ whiteSpace: "pre-wrap", margin: "6px 0" }}>{toFaDigits(t.answer.answer)}</p>
                <Sources answer={t.answer} />
              </div>
            )}
          </div>
        ))}
      </div>
      <Form onSubmit={send} submitting={busy} submitLabel="ارسال">
        <TextAreaField label="سؤال شما" rows={2} value={question} onChange={setQuestion} error={fieldError} disabled={!enabled}
          hint="مثلاً: کدام سفارش‌ها دیر شده‌اند؟ یا: موجودی کدام مواد زیر حداقل است؟" />
      </Form>
    </section>
  );
}

// ====================== پیشنهادها ======================

function EvidenceTable({ evidence }: { evidence: AiSuggestion["evidence"] }) {
  const rows = Array.isArray(evidence) ? (evidence as AiEvidence[]).filter((e) => e && typeof e === "object" && "entity" in e) : [];
  if (rows.length === 0) return <p className="muted">داده پشتیبان ساختاریافته‌ای ثبت نشده است.</p>;
  return (
    <DataTable searchable={false} rows={rows} rowKey={(e) => `${e.entity}-${e.id}-${e.metric}`}
      columns={[
        { key: "entity", header: "رکورد", render: (e) => { const p = recordPath(e.entity, e.id); const t = `${ENTITY_LABELS[e.entity] ?? e.entity} ${toFaDigits(e.id)}`; return p ? <Link className="link" to={p}>{t}</Link> : t; } },
        { key: "metric", header: "شاخص" },
        { key: "value", header: "مقدار", render: (e) => toFaDigits(String(e.value)) },
      ]} />
  );
}

function ModifyDialog({ suggestion, onClose, onDone }: { suggestion: AiSuggestion; onClose: () => void; onDone: () => void }) {
  const [orderId, setOrderId] = useState(String(suggestion.payload.proposed_action?.params.order_id ?? ""));
  const [fieldError, setFieldError] = useState<string | undefined>();
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const submit = async () => {
    const n = parseWhole(orderId);
    if (!n || n < 1) return setFieldError("شمارهٔ سفارش را درست وارد کنید.");
    setFieldError(undefined);
    setBusy(true);
    try {
      await api(`/ai/suggestions/${suggestion.id}/decide`, { method: "POST", body: { decision: "modify", params: { order_id: n } } });
      onDone();
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <FormDialog open title="اصلاح و اجرای پیشنهاد" onClose={onClose}>
      <Form onSubmit={submit} submitting={busy} error={error} onCancel={onClose} submitLabel="اصلاح و اجرا">
        <p className="muted">بعد از «اصلاح و اجرا»، درخواست خرید برای همین سفارش و با قواعد معمول سامانه ساخته می‌شود.</p>
        <TextField label="شمارهٔ سفارش" required numeric value={orderId} onChange={setOrderId} error={fieldError} />
      </Form>
    </FormDialog>
  );
}

function SuggestionCard({ s, onChanged }: { s: AiSuggestion; onChanged: () => void }) {
  const action = s.payload.proposed_action;
  const desc = describeAction(action);
  const [confirm, setConfirm] = useState<"approve" | "reject" | null>(null);
  const [modify, setModify] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const proposed = s.status === "proposed";
  const executable = !!action && (action.type === "acknowledge" || action.type === "create_purchase_request");

  const decide = async () => {
    if (!confirm) return;
    setBusy(true);
    setError(null);
    try {
      await api(`/ai/suggestions/${s.id}/decide`, { method: "POST", body: { decision: confirm } });
      setConfirm(null);
      onChanged();
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };

  const title = s.payload.title ?? s.payload.message ?? AI_KIND_LABELS[s.kind] ?? s.kind;
  return (
    <div className="stage-card">
      <h3>
        {title}
        <span className="badge" style={{ marginInlineStart: 8 }}>{AI_KIND_LABELS[s.kind] ?? s.kind}</span>
        <span className={`badge ${s.status === "approved" || s.status === "modified" ? "ok" : s.status === "rejected" ? "off" : "warn"}`} style={{ marginInlineStart: 8 }}>{AI_STATUS_LABELS[s.status] ?? s.status}</span>
      </h3>
      {s.payload.reasons && s.payload.reasons.length > 0 && (
        <ul style={{ margin: 0, paddingInlineStart: 18 }}>{s.payload.reasons.map((r) => <li key={r}>{toFaDigits(r)}</li>)}</ul>
      )}
      {!s.payload.reasons && s.payload.message && <p>{s.payload.message}</p>}
      <details>
        <summary>دلایل و داده‌های پشتیبان</summary>
        <EvidenceTable evidence={s.evidence} />
      </details>
      <p className="muted">
        {typeof s.payload.confidence === "number" && <>اطمینان مدل: {toFaDigits(Math.round(s.payload.confidence * 100))}٪ — </>}
        {formatDateTime(s.created_at)}{s.model === "stats" ? " — تحلیل آماری قطعی" : s.model ? ` — مدل: ${s.model}` : ""}
      </p>
      {desc && <p>عملیات پیشنهادی: <b>{desc.label}</b></p>}
      {error && <div className="form-error" role="alert">{error}</div>}
      {proposed && (
        <div className="row-actions">
          {executable && <Button variant="primary" onClick={() => { setError(null); setConfirm("approve"); }}>تأیید</Button>}
          {action?.type === "create_purchase_request" && <Button onClick={() => setModify(true)}>اصلاح</Button>}
          <Button variant="danger" onClick={() => { setError(null); setConfirm("reject"); }}>رد</Button>
        </div>
      )}
      <ConfirmDialog open={!!confirm} title={confirm === "approve" ? "تأیید پیشنهاد" : "رد پیشنهاد"} danger={confirm === "reject"} busy={busy}
        confirmLabel={confirm === "approve" ? "تأیید و اجرا" : "رد پیشنهاد"} onConfirm={() => void decide()} onCancel={() => setConfirm(null)}>
        <div className="preview-box" role="status">
          {confirm === "approve" ? (desc?.effect ?? "") : "پیشنهاد رد می‌شود و هیچ تغییری در سامانه انجام نمی‌شود."}
        </div>
        {error && <div className="form-error" role="alert" style={{ marginTop: 8 }}>{error}</div>}
      </ConfirmDialog>
      {modify && <ModifyDialog suggestion={s} onClose={() => setModify(false)} onDone={() => { setModify(false); onChanged(); }} />}
    </div>
  );
}

function Suggestions({ enabled }: { enabled: boolean }) {
  const [status, setStatus] = useState("proposed");
  const list = useServerList<AiSuggestion>("/ai/suggestions", 10, { status });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [analysis, setAnalysis] = useState<AnalyzeResult | null>(null);

  const runAnalyses = async () => {
    setBusy(true);
    setError(null);
    try {
      setAnalysis(await api<AnalyzeResult>("/ai/analyze", { method: "POST" }));
      list.reload();
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };

  const makeSummary = async () => {
    setBusy(true);
    setError(null);
    try {
      await api("/ai/summary", { method: "POST" });
      list.reload();
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };
  const pages = Math.max(1, Math.ceil(list.total / list.pageSize));
  return (
    <section aria-labelledby="sug-h" style={{ marginTop: 24 }}>
      <div className="page-head">
        <h2 id="sug-h">پیشنهادها</h2>
        <div className="row-actions">
          <select className="input filter" aria-label="وضعیت پیشنهاد" value={status} onChange={(e) => setStatus(e.target.value)}>
            <option value="">همهٔ وضعیت‌ها</option>
            {Object.entries(AI_STATUS_LABELS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
          </select>
          <Button disabled={busy} onClick={() => void runAnalyses()}>اجرای تحلیل‌های آماری</Button>
          <Button disabled={!enabled || busy} onClick={() => void makeSummary()}>ساخت خلاصهٔ امروز</Button>
        </div>
      </div>
      {(list.error || error) && <div className="form-error page-error" role="alert">{list.error ?? error}</div>}
      {analysis && (
        <div className="card" role="status" style={{ marginBottom: 12 }}>
          <b>{analysis.created > 0 ? `${toFaDigits(analysis.created)} پیشنهاد تازه ساخته شد.` : "پیشنهاد تازه‌ای ساخته نشد."}</b>
          <ul style={{ margin: "6px 0 0", paddingInlineStart: 18 }}>
            {analysis.analyses.map((a) => (
              <li key={a.name}>
                {a.label}: {a.status === "ok" ? (a.created > 0 ? `${toFaDigits(a.created)} پیشنهاد` : "مورد غیرعادی‌ای پیدا نشد") : a.status === "insufficient_data" ? `داده کافی نیست — ${a.reason ?? ""}` : "با خطا مواجه شد"}
              </li>
            ))}
          </ul>
        </div>
      )}
      {list.loading && <div role="status">در حال بارگذاری…</div>}
      {!list.loading && list.rows.length === 0 && <div className="card" role="status">پیشنهادی با این وضعیت وجود ندارد.</div>}
      <div className="step-grid">{list.rows.map((s) => <SuggestionCard key={s.id} s={s} onChanged={list.reload} />)}</div>
      {pages > 1 && (
        <div className="row-actions" style={{ marginTop: 12 }}>
          <Button disabled={list.page <= 1} onClick={() => list.setPage(list.page - 1)}>قبلی</Button>
          <span>صفحهٔ {toFaDigits(list.page)} از {toFaDigits(pages)}</span>
          <Button disabled={list.page >= pages} onClick={() => list.setPage(list.page + 1)}>بعدی</Button>
        </div>
      )}
    </section>
  );
}

export function AssistantPage() {
  const [status, setStatus] = useState<AiStatus | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    api<AiStatus>("/ai/status").then(setStatus).catch((e) => setError(errorMessage(e)));
  }, []);
  const enabled = !!status?.enabled;
  return (
    <>
      <div className="page-head">
        <h1 className="page-title">دستیار هوشمند</h1>
        {status?.enabled && status.model && <span className="badge ok">فعال — {status.model}</span>}
      </div>
      {error && <div className="form-error" role="alert">{error}</div>}
      {status && !status.enabled && (
        <div className="preview-box" role="status" style={{ marginBottom: 16 }}>
          دستیار فعلاً غیرفعال است. برای فعال‌سازی در فایل <span dir="ltr">.env</span> مقدار <span dir="ltr">AI_ENABLED=true</span> و کلید <span dir="ltr">AI_API_KEY</span> را بگذارید و سرویس را دوباره اجرا کنید. پیشنهادهای قبلی همچنان قابل مشاهده‌اند.
        </div>
      )}
      <Chat enabled={enabled} />
      <Suggestions enabled={enabled} />
    </>
  );
}

