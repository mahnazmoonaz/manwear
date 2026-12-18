import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, errorMessage } from "../api/client";
import type { Campaign, Customer, Lead, Page, Product, QuoteDetail, QuoteRow, SalesAnalysis, Variant } from "../api/types";
import { useServerList } from "../api/useServerList";
import { useCan } from "../auth/AuthContext";
import { Button } from "../components/Button";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { DataTable, type Column } from "../components/DataTable";
import { Form, SelectField, TextAreaField, TextField } from "../components/Form";
import { FormDialog } from "../components/FormDialog";
import { JalaliDatePicker } from "../components/JalaliDatePicker";
import { toFaDigits } from "../i18n/digits";
import { formatDate, formatNumber, formatRial } from "../i18n/format";
import { CAMPAIGN_STATUS_LABELS, LEAD_NEXT, LEAD_STATUS_LABELS, QUOTE_ACTION_LABELS, QUOTE_STATUS_LABELS } from "../i18n/marketing";
import { jalaliMonthLength, jalaliToIso, todayJalali } from "../lib/jalali";
import { parseWhole } from "../lib/number";

const tone = (ok: boolean, off: boolean) => (ok ? "ok" : off ? "off" : "warn");
const Badge = ({ text, kind }: { text: string; kind: string }) => <span className={`badge ${kind}`}>{text}</span>;

// ====================== سرنخ‌ها ======================

function LeadDialog({ lead, onClose, onSaved }: { lead: Lead | null; onClose: () => void; onSaved: () => void }) {
  const [contact, setContact] = useState(lead?.contact ?? "");
  const [source, setSource] = useState(lead?.source ?? "");
  const [error, setError] = useState<string | null>(null);
  const [fieldError, setFieldError] = useState<string | undefined>();
  const [busy, setBusy] = useState(false);
  const submit = async () => {
    if (contact.trim().length < 3) return setFieldError("راه تماس را وارد کنید (حداقل ۳ نویسه).");
    setFieldError(undefined);
    setBusy(true);
    try {
      const body = { contact: contact.trim(), source: source.trim() || null };
      if (lead) await api(`/leads/${lead.id}`, { method: "PATCH", body });
      else await api("/leads", { method: "POST", body });
      onSaved();
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <FormDialog open title={lead ? "ویرایش سرنخ" : "سرنخ جدید"} onClose={onClose}>
      <Form onSubmit={submit} submitting={busy} error={error} onCancel={onClose}>
        <TextField label="راه تماس (تلفن یا شناسه)" required value={contact} onChange={setContact} error={fieldError} />
        <TextField label="منبع آشنایی" value={source} onChange={setSource} hint="مثلاً اینستاگرام، معرفی دوستان، نمایشگاه" />
      </Form>
    </FormDialog>
  );
}

function LeadsTab() {
  const [status, setStatus] = useState("");
  const list = useServerList<Lead>("/leads", 10, { status });
  const [dialog, setDialog] = useState<{ lead: Lead | null } | null>(null);
  const [error, setError] = useState<string | null>(null);

  const move = async (lead: Lead, to: string) => {
    setError(null);
    try {
      await api(`/leads/${lead.id}/status`, { method: "POST", body: { status: to } });
      list.reload();
    } catch (e) {
      setError(errorMessage(e));
    }
  };
  const columns: Column<Lead>[] = [
    { key: "contact", header: "راه تماس" },
    { key: "source", header: "منبع", render: (r) => r.source ?? "—" },
    { key: "status", header: "وضعیت", render: (r) => <Badge text={LEAD_STATUS_LABELS[r.status] ?? r.status} kind={tone(r.status === "converted", r.status === "lost")} /> },
    { key: "created_at", header: "تاریخ ثبت", render: (r) => formatDate(r.created_at.slice(0, 10)), searchText: () => "" },
    {
      key: "actions", header: "پیگیری", searchText: () => "",
      render: (r) => (
        <div className="row-actions">
          {(LEAD_NEXT[r.status] ?? []).map((to) => <Button key={to} onClick={() => void move(r, to)}>{LEAD_STATUS_LABELS[to]}</Button>)}
          <Button variant="ghost" onClick={() => setDialog({ lead: r })}>ویرایش</Button>
        </div>
      ),
    },
  ];
  return (
    <>
      <div className="page-head">
        <select className="input filter" aria-label="وضعیت سرنخ" value={status} onChange={(e) => setStatus(e.target.value)}>
          <option value="">همهٔ وضعیت‌ها</option>
          {Object.entries(LEAD_STATUS_LABELS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
        </select>
        <Button variant="primary" onClick={() => setDialog({ lead: null })}>سرنخ جدید</Button>
      </div>
      {(list.error || error) && <div className="form-error page-error" role="alert">{list.error ?? error}</div>}
      <DataTable columns={columns} rows={list.rows} rowKey={(r) => r.id} loading={list.loading} searchPlaceholder="جستجو در راه تماس…"
        server={{ total: list.total, page: list.page, pageSize: list.pageSize, onPageChange: list.setPage, onSearch: list.setQ }} emptyText="سرنخی ثبت نشده است." />
      {dialog && <LeadDialog lead={dialog.lead} onClose={() => setDialog(null)} onSaved={() => { setDialog(null); list.reload(); }} />}
    </>
  );
}

// ====================== پیش‌فاکتورها ======================

interface ItemRow { key: number; productId: string; variantId: string; qty: string; price: string }
let nextKey = 1;
const emptyItem = (): ItemRow => ({ key: nextKey++, productId: "", variantId: "", qty: "1", price: "" });

function QuoteDialog({ quote, onClose, onSaved }: { quote: QuoteDetail | null; onClose: () => void; onSaved: () => void }) {
  const [leads, setLeads] = useState<Lead[]>([]);
  const [customers, setCustomers] = useState<Customer[]>([]);
  const [products, setProducts] = useState<Product[]>([]);
  const [variants, setVariants] = useState<Record<string, Variant[]>>({});
  const [leadId, setLeadId] = useState("");
  const [customerId, setCustomerId] = useState("");
  const [rows, setRows] = useState<ItemRow[]>(quote ? quote.items.map((i) => ({ key: nextKey++, productId: "", variantId: String(i.variant_id), qty: String(i.qty), price: String(i.unit_price) })) : [emptyItem()]);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [rowErrors, setRowErrors] = useState<Record<number, string>>({});
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const loadVariants = async (productId: string) => {
    if (!productId || variants[productId]) return;
    try {
      const v = await api<Variant[]>(`/products/${productId}/variants`, { query: { is_active: "true" } });
      setVariants((prev) => ({ ...prev, [productId]: v }));
    } catch (e) {
      setError(errorMessage(e));
    }
  };
  useEffect(() => {
    (async () => {
      try {
        const [l, c, p] = await Promise.all([
          quote ? Promise.resolve({ items: [] as Lead[] }) : api<Page<Lead>>("/leads", { query: { limit: 200 } }),
          quote ? Promise.resolve({ items: [] as Customer[] }) : api<Page<Customer>>("/customers", { query: { is_active: "true", limit: 200 } }),
          api<Page<Product>>("/products", { query: { is_active: "true", limit: 200 } }),
        ]);
        setLeads(l.items.filter((x) => x.status !== "converted" && x.status !== "lost"));
        setCustomers(c.items);
        setProducts(p.items);
      } catch (e) {
        setError(errorMessage(e));
      }
    })();
  }, [quote]);

  const setRow = (key: number, patch: Partial<ItemRow>) => setRows((rs) => rs.map((r) => (r.key === key ? { ...r, ...patch } : r)));
  const total = rows.reduce((s, r) => s + (parseWhole(r.qty) ?? 0) * (parseWhole(r.price) ?? 0), 0);

  const submit = async () => {
    const e: Record<string, string> = {};
    const re: Record<number, string> = {};
    if (!quote && !leadId && !customerId) e.party = "یک سرنخ یا یک مشتری انتخاب کنید.";
    if (!quote && leadId && customerId) e.party = "فقط یکی از سرنخ یا مشتری را انتخاب کنید.";
    const seen = new Set<string>();
    for (const r of rows) {
      const qty = parseWhole(r.qty);
      const price = parseWhole(r.price);
      if (!r.variantId) re[r.key] = "نوع محصول را انتخاب کنید.";
      else if (seen.has(r.variantId)) re[r.key] = "این نوع محصول قبلاً آمده است.";
      else if (!qty || qty < 1) re[r.key] = "تعداد باید عددی صحیح و حداقل ۱ باشد.";
      else if (!price || price < 1) re[r.key] = "قیمت واحد (ریال) را وارد کنید.";
      seen.add(r.variantId);
    }
    setErrors(e);
    setRowErrors(re);
    if (Object.keys(e).length || Object.keys(re).length) return;
    setBusy(true);
    setError(null);
    try {
      const items = rows.map((r) => ({ variant_id: Number(r.variantId), qty: parseWhole(r.qty), unit_price: parseWhole(r.price) }));
      if (quote) await api(`/quotes/${quote.id}`, { method: "PATCH", body: { items } });
      else await api("/quotes", { method: "POST", body: { lead_id: leadId ? Number(leadId) : null, customer_id: customerId ? Number(customerId) : null, items } });
      onSaved();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <FormDialog open title={quote ? `ویرایش پیش‌فاکتور ${toFaDigits(quote.id)}` : "پیش‌فاکتور جدید"} onClose={onClose}>
      <Form onSubmit={submit} submitting={busy} error={error} onCancel={onClose}>
        {!quote && (
          <div className="form-grid">
            <SelectField label="سرنخ" value={leadId} onChange={setLeadId} placeholder="—" error={errors.party}
              options={leads.map((l) => ({ value: String(l.id), label: l.contact }))} />
            <SelectField label="یا مشتری" value={customerId} onChange={setCustomerId} placeholder="—"
              options={customers.map((c) => ({ value: String(c.id), label: c.name }))} />
          </div>
        )}
        {quote && <p className="muted">طرف حساب: {quote.party_name}. در ویرایش، کل اقلام جایگزین می‌شود.</p>}
        {rows.map((r) => (
          <div key={r.key}>
            <div className="item-row">
              <SelectField label="محصول" value={r.productId} placeholder="انتخاب…"
                onChange={(v) => { setRow(r.key, { productId: v, variantId: "" }); void loadVariants(v); }}
                options={products.map((p) => ({ value: String(p.id), label: p.name }))} />
              <SelectField label="نوع (سایز / رنگ)" value={r.variantId} placeholder="انتخاب…" disabled={!r.productId && !quote}
                onChange={(v) => setRow(r.key, { variantId: v })}
                options={r.productId ? (variants[r.productId] ?? []).map((v) => ({ value: String(v.id), label: `${v.size} / ${v.color} (${v.sku})` }))
                  : quote ? (() => { const it = quote.items.find((i) => String(i.variant_id) === r.variantId); return it ? [{ value: r.variantId, label: `${it.product_name} — ${it.size} / ${it.color} (${it.sku})` }] : []; })() : []} />
              <TextField label="تعداد" numeric value={r.qty} onChange={(v) => setRow(r.key, { qty: v })} />
              <TextField label="قیمت واحد (ریال)" numeric value={r.price} onChange={(v) => setRow(r.key, { price: v })} />
              <Button variant="ghost" aria-label="حذف ردیف" disabled={rows.length === 1} onClick={() => setRows((rs) => rs.filter((x) => x.key !== r.key))}>حذف</Button>
            </div>
            {rowErrors[r.key] && <div className="error" role="alert">{rowErrors[r.key]}</div>}
          </div>
        ))}
        <div className="total-bar">
          <Button onClick={() => setRows((rs) => [...rs, emptyItem()])}>افزودن قلم</Button>
          <span>جمع کل: {formatRial(total)}</span>
        </div>
      </Form>
    </FormDialog>
  );
}

function QuoteDetailDialog({ id, onClose, onChanged }: { id: number; onClose: () => void; onChanged: () => void }) {
  const [q, setQ] = useState<QuoteDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [editing, setEditing] = useState(false);
  const [converting, setConverting] = useState(false);
  const [dueDate, setDueDate] = useState("");
  const [customers, setCustomers] = useState<Customer[]>([]);
  const [customerId, setCustomerId] = useState("");
  const [orderId, setOrderId] = useState<number | null>(null);

  const load = () => api<QuoteDetail>(`/quotes/${id}`).then(setQ).catch((e) => setError(errorMessage(e)));
  useEffect(() => { void load(); /* eslint-disable-next-line react-hooks/exhaustive-deps */ }, [id]);

  const act = async (action: string) => {
    if (action === "edit") return setEditing(true);
    if (action === "convert") {
      if (!q?.customer_id) {
        try { setCustomers((await api<Page<Customer>>("/customers", { query: { is_active: "true", limit: 200 } })).items); } catch (e) { setError(errorMessage(e)); }
      }
      return setConverting(true);
    }
    setBusy(true);
    setError(null);
    try {
      setQ(await api<QuoteDetail>(`/quotes/${id}/${action}`, { method: "POST" }));
      onChanged();
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };

  const convert = async () => {
    if (!dueDate) return setError("موعد تحویل را انتخاب کنید.");
    if (!q?.customer_id && !customerId) return setError("مشتری را انتخاب کنید.");
    setBusy(true);
    setError(null);
    try {
      const body: Record<string, unknown> = { due_date: dueDate };
      if (!q?.customer_id) body.customer_id = Number(customerId);
      const r = await api<{ quote: QuoteDetail; order_id: number }>(`/quotes/${id}/convert`, { method: "POST", body });
      setQ(r.quote);
      setOrderId(r.order_id);
      setConverting(false);
      onChanged();
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };

  if (editing && q) return <QuoteDialog quote={q} onClose={() => setEditing(false)} onSaved={() => { setEditing(false); void load(); onChanged(); }} />;
  return (
    <FormDialog open title={`پیش‌فاکتور ${toFaDigits(id)}`} onClose={onClose}>
      {error && <div className="form-error" role="alert">{error}</div>}
      {!q ? <div role="status">در حال بارگذاری…</div> : (
        <>
          <p>طرف حساب: <b>{q.party_name}</b> — وضعیت: <Badge text={QUOTE_STATUS_LABELS[q.status] ?? q.status} kind={tone(q.status === "converted", q.status === "rejected")} /></p>
          <DataTable searchable={false} rows={q.items} rowKey={(i) => i.id}
            columns={[
              { key: "product_name", header: "محصول", render: (i) => `${i.product_name} — ${i.size} / ${i.color}` },
              { key: "qty", header: "تعداد", render: (i) => formatNumber(i.qty) },
              { key: "unit_price", header: "قیمت واحد", render: (i) => formatRial(i.unit_price) },
              { key: "line_total", header: "جمع", render: (i) => formatRial(i.line_total) },
            ]} />
          <div className="total-bar"><span>جمع کل</span><span>{formatRial(q.total)}</span></div>
          {orderId && <div className="preview-box" role="status">سفارش پیش‌نویس <Link className="link" to={`/orders/${orderId}`}>شمارهٔ {toFaDigits(orderId)}</Link> ساخته شد.</div>}
          {converting && (
            <div className="preview-box" style={{ marginTop: 8 }}>
              <p>با تبدیل، یک سفارش پیش‌نویس با همین اقلام و قیمت‌ها ساخته می‌شود (جمع {formatRial(q.total)}).</p>
              <div className="form-grid">
                <JalaliDatePicker label="موعد تحویل" required value={dueDate} onChange={setDueDate} />
                {!q.customer_id && <SelectField label="مشتری" required value={customerId} onChange={setCustomerId} placeholder="انتخاب…" options={customers.map((c) => ({ value: String(c.id), label: c.name }))} />}
              </div>
              <div className="form-actions"><Button variant="primary" disabled={busy} onClick={() => void convert()}>ساخت سفارش</Button><Button onClick={() => setConverting(false)}>انصراف</Button></div>
            </div>
          )}
          {!converting && (
            <div className="form-actions">
              {q.actions.map((a) => <Button key={a} variant={a === "convert" || a === "send" ? "primary" : "default"} disabled={busy} onClick={() => void act(a)}>{QUOTE_ACTION_LABELS[a] ?? a}</Button>)}
              <Button onClick={onClose}>بستن</Button>
            </div>
          )}
        </>
      )}
    </FormDialog>
  );
}

function QuotesTab() {
  const [status, setStatus] = useState("");
  const list = useServerList<QuoteRow>("/quotes", 10, { status });
  const [creating, setCreating] = useState(false);
  const [openId, setOpenId] = useState<number | null>(null);
  const columns: Column<QuoteRow>[] = [
    { key: "id", header: "شماره", render: (r) => toFaDigits(r.id) },
    { key: "party_name", header: "طرف حساب" },
    { key: "total", header: "مبلغ کل", render: (r) => formatRial(r.total) },
    { key: "status", header: "وضعیت", render: (r) => <Badge text={QUOTE_STATUS_LABELS[r.status] ?? r.status} kind={tone(r.status === "converted", r.status === "rejected")} /> },
    { key: "created_at", header: "تاریخ", render: (r) => formatDate(r.created_at.slice(0, 10)) },
    { key: "open", header: "", render: (r) => <Button onClick={() => setOpenId(r.id)}>مشاهده</Button> },
  ];
  return (
    <>
      <div className="page-head">
        <select className="input filter" aria-label="وضعیت پیش‌فاکتور" value={status} onChange={(e) => setStatus(e.target.value)}>
          <option value="">همهٔ وضعیت‌ها</option>
          {Object.entries(QUOTE_STATUS_LABELS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
        </select>
        <Button variant="primary" onClick={() => setCreating(true)}>پیش‌فاکتور جدید</Button>
      </div>
      {list.error && <div className="form-error page-error" role="alert">{list.error}</div>}
      <DataTable columns={columns} rows={list.rows} rowKey={(r) => r.id} loading={list.loading} searchable={false}
        server={{ total: list.total, page: list.page, pageSize: list.pageSize, onPageChange: list.setPage, onSearch: list.setQ }} emptyText="پیش‌فاکتوری ثبت نشده است." />
      {creating && <QuoteDialog quote={null} onClose={() => setCreating(false)} onSaved={() => { setCreating(false); list.reload(); }} />}
      {openId !== null && <QuoteDetailDialog id={openId} onClose={() => setOpenId(null)} onChanged={list.reload} />}
    </>
  );
}

// ====================== کمپین‌ها ======================

function CampaignDialog({ campaign, onClose, onSaved }: { campaign: Campaign | null; onClose: () => void; onSaved: () => void }) {
  const [content, setContent] = useState(campaign?.content ?? "");
  const [fieldError, setFieldError] = useState<string | undefined>();
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const submit = async () => {
    if (content.trim().length < 3) return setFieldError("متن کمپین را بنویسید.");
    setFieldError(undefined);
    setBusy(true);
    try {
      if (campaign) await api(`/campaigns/${campaign.id}`, { method: "PATCH", body: { content: content.trim() } });
      else await api("/campaigns", { method: "POST", body: { content: content.trim() } });
      onSaved();
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <FormDialog open title={campaign ? "ویرایش پیش‌نویس کمپین" : "کمپین جدید"} onClose={onClose}>
      <Form onSubmit={submit} submitting={busy} error={error} onCancel={onClose}>
        <TextAreaField label="متن کمپین" required rows={6} value={content} onChange={setContent} error={fieldError} />
      </Form>
    </FormDialog>
  );
}

function CampaignsTab() {
  const [status, setStatus] = useState("");
  const list = useServerList<Campaign>("/campaigns", 10, { status });
  const canSend = useCan("marketing.send");
  const [dialog, setDialog] = useState<{ campaign: Campaign | null } | null>(null);
  const [confirm, setConfirm] = useState<{ campaign: Campaign; action: "approve" | "send" } | null>(null);
  const [busy, setBusy] = useState(false);
  const [modalError, setModalError] = useState<string | null>(null);

  const run = async () => {
    if (!confirm) return;
    setBusy(true);
    setModalError(null);
    try {
      await api(`/campaigns/${confirm.campaign.id}/${confirm.action}`, { method: "POST" });
      setConfirm(null);
      list.reload();
    } catch (e) {
      setModalError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };
  const columns: Column<Campaign>[] = [
    { key: "id", header: "شماره", render: (r) => toFaDigits(r.id) },
    { key: "content", header: "متن", render: (r) => (r.content.length > 80 ? `${r.content.slice(0, 80)}…` : r.content) },
    { key: "status", header: "وضعیت", render: (r) => <Badge text={CAMPAIGN_STATUS_LABELS[r.status] ?? r.status} kind={tone(r.status === "sent", false)} /> },
    {
      key: "actions", header: "عملیات",
      render: (r) => (
        <div className="row-actions">
          {r.status === "draft" && <Button onClick={() => setDialog({ campaign: r })}>ویرایش</Button>}
          {r.status === "draft" && canSend && <Button variant="primary" onClick={() => setConfirm({ campaign: r, action: "approve" })}>تأیید</Button>}
          {r.status === "approved" && canSend && <Button variant="primary" onClick={() => setConfirm({ campaign: r, action: "send" })}>ثبت ارسال</Button>}
        </div>
      ),
    },
  ];
  return (
    <>
      <div className="page-head">
        <select className="input filter" aria-label="وضعیت کمپین" value={status} onChange={(e) => setStatus(e.target.value)}>
          <option value="">همهٔ وضعیت‌ها</option>
          {Object.entries(CAMPAIGN_STATUS_LABELS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
        </select>
        <Button variant="primary" onClick={() => setDialog({ campaign: null })}>کمپین جدید</Button>
      </div>
      <p className="muted">ارسال پیام انبوه فعلاً فقط وضعیت «ارسال‌شده» را ثبت می‌کند و پیامی فرستاده نمی‌شود.</p>
      {list.error && <div className="form-error page-error" role="alert">{list.error}</div>}
      <DataTable columns={columns} rows={list.rows} rowKey={(r) => r.id} loading={list.loading} searchable={false}
        server={{ total: list.total, page: list.page, pageSize: list.pageSize, onPageChange: list.setPage, onSearch: list.setQ }} emptyText="کمپینی ثبت نشده است." />
      {dialog && <CampaignDialog campaign={dialog.campaign} onClose={() => setDialog(null)} onSaved={() => { setDialog(null); list.reload(); }} />}
      <ConfirmDialog open={!!confirm} title={confirm?.action === "approve" ? "تأیید محتوای کمپین" : "ثبت ارسال کمپین"} busy={busy}
        confirmLabel={confirm?.action === "approve" ? "تأیید محتوا" : "ثبت ارسال"} onConfirm={() => void run()} onCancel={() => setConfirm(null)}>
        {confirm && (
          <>
            <div className="preview-box" role="status">{confirm.campaign.content}</div>
            <p className="muted">{confirm.action === "approve" ? "بعد از تأیید، متن دیگر قابل ویرایش نیست." : "فقط وضعیت «ارسال‌شده» ثبت می‌شود؛ پیامی فرستاده نمی‌شود."}</p>
            {modalError && <div className="form-error" role="alert">{modalError}</div>}
          </>
        )}
      </ConfirmDialog>
    </>
  );
}

// ====================== تحلیل فروش ======================

function monthBounds() {
  const t = todayJalali();
  return { from: jalaliToIso({ jy: t.jy, jm: t.jm, jd: 1 }), to: jalaliToIso({ jy: t.jy, jm: t.jm, jd: jalaliMonthLength(t.jy, t.jm) }) };
}

function AnalysisTab() {
  const [range, setRange] = useState(monthBounds);
  const [data, setData] = useState<SalesAnalysis | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const show = async () => {
    setBusy(true);
    setError(null);
    try {
      setData(await api<SalesAnalysis>("/marketing/analysis", { query: { from: range.from, to: range.to } }));
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <>
      <div className="card">
        <div className="form-grid">
          <JalaliDatePicker label="از تاریخ" required value={range.from} onChange={(v) => setRange((r) => ({ ...r, from: v }))} />
          <JalaliDatePicker label="تا تاریخ" required value={range.to} onChange={(v) => setRange((r) => ({ ...r, to: v }))} />
        </div>
        {error && <div className="form-error" role="alert" style={{ marginTop: 12 }}>{error}</div>}
        <div className="form-actions" style={{ marginTop: 12 }}><Button variant="primary" disabled={busy} onClick={() => void show()}>نمایش تحلیل</Button></div>
        <p className="muted">فروش بر پایهٔ سفارش‌های تحویل‌شده در بازه است؛ مشتری تکراری یعنی دست‌کم ۲ سفارش تحویل‌شده.</p>
      </div>
      {data && (
        <>
          <div className="summary-row" style={{ margin: "16px 0" }}>
            <div className="card"><span className="muted">سرنخ‌های ثبت‌شده در بازه</span><b>{formatNumber(data.leads_total)}</b></div>
            <div className="card"><span className="muted">نرخ تبدیل سرنخ</span><b>{data.lead_conversion_rate === null ? "—" : `${toFaDigits(Math.round(data.lead_conversion_rate * 100))}٪`}</b></div>
          </div>
          <h2>پرفروش‌ترین محصولات</h2>
          <DataTable searchable={false} rows={data.top_products} rowKey={(r) => r.product_name} emptyText="در این بازه فروشی نبوده است."
            columns={[{ key: "product_name", header: "محصول" }, { key: "qty", header: "تعداد", render: (r) => formatNumber(r.qty) }, { key: "amount", header: "مبلغ", render: (r) => formatRial(r.amount) }]} />
          <h2 style={{ marginTop: 24 }}>مشتریان تکراری</h2>
          <DataTable searchable={false} rows={data.repeat_customers} rowKey={(r) => r.customer_id} emptyText="مشتری تکراری در این بازه نبوده است."
            columns={[{ key: "customer_name", header: "مشتری" }, { key: "orders_count", header: "تعداد سفارش", render: (r) => formatNumber(r.orders_count) }, { key: "amount", header: "مبلغ", render: (r) => formatRial(r.amount) }]} />
          <h2 style={{ marginTop: 24 }}>سرنخ‌ها به تفکیک منبع</h2>
          <DataTable searchable={false} rows={data.leads_by_source} rowKey={(r) => r.key} emptyText="سرنخی ثبت نشده است."
            columns={[{ key: "key", header: "منبع" }, { key: "count", header: "تعداد", render: (r) => formatNumber(r.count) }]} />
          <h2 style={{ marginTop: 24 }}>سرنخ‌ها به تفکیک وضعیت</h2>
          <DataTable searchable={false} rows={data.leads_by_status} rowKey={(r) => r.key}
            columns={[{ key: "key", header: "وضعیت", render: (r) => LEAD_STATUS_LABELS[r.key] ?? r.key }, { key: "count", header: "تعداد", render: (r) => formatNumber(r.count) }]} />
        </>
      )}
    </>
  );
}

// ====================== صفحه ======================

type Tab = "leads" | "quotes" | "campaigns" | "analysis";
const TABS: { key: Tab; label: string; permission: string }[] = [
  { key: "leads", label: "سرنخ‌ها", permission: "lead:manage" },
  { key: "quotes", label: "پیش‌فاکتورها", permission: "quote:manage" },
  { key: "campaigns", label: "کمپین‌ها", permission: "campaign:manage" },
  { key: "analysis", label: "تحلیل فروش", permission: "report:sales" },
];

export function MarketingPage() {
  const perms = { "lead:manage": useCan("lead:manage"), "quote:manage": useCan("quote:manage"), "campaign:manage": useCan("campaign:manage"), "report:sales": useCan("report:sales") } as Record<string, boolean>;
  const allowed = TABS.filter((t) => perms[t.permission]);
  const [tab, setTab] = useState<Tab | null>(null);
  const current = allowed.find((t) => t.key === tab)?.key ?? allowed[0]?.key;
  if (!current) return <div className="card" role="alert">شما به این بخش دسترسی ندارید.</div>;
  return (
    <>
      <div className="page-head">
        <h1 className="page-title">بازاریابی</h1>
        <div className="row-actions" role="tablist" aria-label="بخش‌های بازاریابی">
          {allowed.map((t) => <Button key={t.key} role="tab" aria-selected={current === t.key} variant={current === t.key ? "primary" : "default"} onClick={() => setTab(t.key)}>{t.label}</Button>)}
        </div>
      </div>
      {current === "leads" ? <LeadsTab /> : current === "quotes" ? <QuotesTab /> : current === "campaigns" ? <CampaignsTab /> : <AnalysisTab />}
    </>
  );
}
