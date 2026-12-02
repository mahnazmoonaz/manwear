import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api, errorMessage } from "../api/client";
import type { Customer, OrderDetail, Page, Product, Variant } from "../api/types";
import { Button } from "../components/Button";
import { Form, SelectField, TextAreaField, TextField } from "../components/Form";
import { JalaliDatePicker } from "../components/JalaliDatePicker";
import { formatRial } from "../i18n/format";
import { parseWhole } from "../lib/number";
import { OrderStatusBadge } from "./OrdersPage";

interface Row {
  key: number;
  productId: string;
  variantId: string;
  qty: string;
  price: string;
}
let nextKey = 1;
const emptyRow = (): Row => ({ key: nextKey++, productId: "", variantId: "", qty: "1", price: "" });

/** فرم ثبت سفارش جدید و ویرایش سفارش پیش‌نویس (/orders/new و /orders/:id/edit) */
export function OrderFormPage() {
  const { id } = useParams();
  const editId = id ? Number(id) : null;
  const navigate = useNavigate();

  const [customers, setCustomers] = useState<Customer[]>([]);
  const [products, setProducts] = useState<Product[]>([]);
  const [variants, setVariants] = useState<Record<string, Variant[]>>({});
  const [customerId, setCustomerId] = useState("");
  const [dueDate, setDueDate] = useState("");
  const [note, setNote] = useState("");
  const [rows, setRows] = useState<Row[]>([emptyRow()]);
  const [existing, setExisting] = useState<OrderDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [rowErrors, setRowErrors] = useState<Record<number, string>>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const loadVariants = async (productId: string) => {
    if (!productId || variants[productId]) return;
    try {
      const v = await api<Variant[]>(`/products/${productId}/variants`, { query: { is_active: "true" } });
      setVariants((prev) => ({ ...prev, [productId]: v }));
    } catch (e) {
      setFormError(errorMessage(e));
    }
  };

  useEffect(() => {
    (async () => {
      try {
        const [c, p] = await Promise.all([
          api<Page<Customer>>("/customers", { query: { is_active: "true", limit: 200 } }),
          api<Page<Product>>("/products", { query: { is_active: "true", limit: 200 } }),
        ]);
        setCustomers(c.items);
        setProducts(p.items);
        if (editId) {
          const o = await api<OrderDetail>(`/orders/${editId}`);
          setExisting(o);
          setCustomerId(String(o.customer_id));
          setDueDate(o.due_date ?? "");
          setNote(o.note ?? "");
          setRows(o.items.map((i) => ({ key: nextKey++, productId: String(i.product_id), variantId: String(i.variant_id), qty: String(i.qty), price: String(i.unit_price) })));
          await Promise.all([...new Set(o.items.map((i) => i.product_id))].map(async (pid) => {
            const v = await api<Variant[]>(`/products/${pid}/variants`, { query: { is_active: "true" } });
            setVariants((prev) => ({ ...prev, [String(pid)]: v }));
          }));
        }
      } catch (e) {
        setLoadError(errorMessage(e));
      } finally {
        setLoading(false);
      }
    })();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [editId]);

  const setRow = (key: number, patch: Partial<Row>) => setRows((rs) => rs.map((r) => (r.key === key ? { ...r, ...patch } : r)));
  const total = rows.reduce((sum, r) => sum + (parseWhole(r.qty) ?? 0) * (parseWhole(r.price) ?? 0), 0);

  const submit = async () => {
    const e: Record<string, string> = {};
    const re: Record<number, string> = {};
    if (!customerId) e.customer_id = "مشتری را انتخاب کنید.";
    if (!dueDate) e.due_date = "موعد تحویل را انتخاب کنید.";
    const seen = new Set<string>();
    for (const r of rows) {
      const qty = parseWhole(r.qty);
      const price = parseWhole(r.price);
      if (!r.variantId) re[r.key] = "نوع محصول را انتخاب کنید.";
      else if (seen.has(r.variantId)) re[r.key] = "این نوع محصول قبلاً در سفارش آمده است.";
      else if (!qty || qty < 1) re[r.key] = "تعداد باید عددی صحیح و حداقل ۱ باشد.";
      else if (!price || price < 1) re[r.key] = "قیمت واحد (ریال) را وارد کنید.";
      seen.add(r.variantId);
    }
    if (Object.keys(e).length || Object.keys(re).length) {
      setErrors(e);
      setRowErrors(re);
      return;
    }
    setErrors({});
    setRowErrors({});
    setFormError(null);
    setBusy(true);
    try {
      const body = {
        customer_id: Number(customerId),
        due_date: dueDate,
        note: note.trim() || null,
        items: rows.map((r) => ({ variant_id: Number(r.variantId), qty: parseWhole(r.qty), unit_price: parseWhole(r.price) })),
      };
      const saved = editId
        ? await api<OrderDetail>(`/orders/${editId}`, { method: "PATCH", body })
        : await api<OrderDetail>("/orders", { method: "POST", body });
      navigate(`/orders/${saved.id}`);
    } catch (err) {
      setFormError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  if (loading) return <div role="status">در حال بارگذاری…</div>;
  if (loadError) return <div className="form-error" role="alert">{loadError}</div>;
  if (existing && !existing.actions.includes("edit")) {
    return (
      <>
        <div className="form-error" role="alert">این سفارش (<OrderStatusBadge status={existing.status} />) قابل ویرایش نیست؛ فقط سفارش پیش‌نویس ویرایش می‌شود.</div>
        <p><Link className="link" to={`/orders/${existing.id}`}>بازگشت به سفارش</Link></p>
      </>
    );
  }

  return (
    <>
      <p className="muted"><Link className="link" to="/orders">سفارش‌ها</Link> / {editId ? "ویرایش" : "سفارش جدید"}</p>
      <h1 className="page-title">{editId ? "ویرایش سفارش" : "سفارش جدید"}</h1>
      <div className="card">
        <Form onSubmit={submit} submitting={busy} error={formError} submitLabel={editId ? "ذخیره تغییرات" : "ثبت سفارش"} onCancel={() => navigate(editId ? `/orders/${editId}` : "/orders")}>
          <div className="form-grid">
            <SelectField label="مشتری" required value={customerId} onChange={setCustomerId} error={errors.customer_id} placeholder="انتخاب کنید…"
              options={customers.map((c) => ({ value: String(c.id), label: c.name }))} />
            <JalaliDatePicker label="موعد تحویل" required value={dueDate} onChange={setDueDate} error={errors.due_date} />
          </div>
          <TextAreaField label="یادداشت" value={note} onChange={setNote} />

          <div>
            <h2 style={{ fontSize: 17 }}>اقلام سفارش</h2>
            {rows.map((r) => (
              <div key={r.key}>
                <div className="item-row">
                  <SelectField label="محصول" value={r.productId} placeholder="انتخاب…"
                    onChange={(v) => { setRow(r.key, { productId: v, variantId: "" }); void loadVariants(v); }}
                    options={products.map((p) => ({ value: String(p.id), label: p.name }))} />
                  <SelectField label="نوع (سایز / رنگ)" value={r.variantId} placeholder="انتخاب…" disabled={!r.productId}
                    onChange={(v) => setRow(r.key, { variantId: v })}
                    options={(variants[r.productId] ?? []).map((v) => ({ value: String(v.id), label: `${v.size} / ${v.color} (${v.sku})` }))} />
                  <TextField label="تعداد" numeric value={r.qty} onChange={(v) => setRow(r.key, { qty: v })} />
                  <TextField label="قیمت واحد (ریال)" numeric value={r.price} onChange={(v) => setRow(r.key, { price: v })} />
                  <Button variant="ghost" aria-label="حذف ردیف" disabled={rows.length === 1} onClick={() => setRows((rs) => rs.filter((x) => x.key !== r.key))}>حذف</Button>
                </div>
                {rowErrors[r.key] && <div className="error" role="alert">{rowErrors[r.key]}</div>}
              </div>
            ))}
            <div className="total-bar">
              <Button onClick={() => setRows((rs) => [...rs, emptyRow()])}>افزودن قلم</Button>
              <span>جمع کل: {formatRial(total)}</span>
            </div>
          </div>
        </Form>
      </div>
    </>
  );
}
