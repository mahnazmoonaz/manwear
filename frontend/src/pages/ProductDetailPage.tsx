import { useCallback, useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api, ApiError, errorMessage } from "../api/client";
import type { BomItem, Material, Page, Product, Variant } from "../api/types";
import { useCan } from "../auth/AuthContext";
import { Button } from "../components/Button";
import { ActiveBadge } from "../components/CatalogParts";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { DataTable, type Column } from "../components/DataTable";
import { Form, SelectField, TextAreaField, TextField } from "../components/Form";
import { FormDialog } from "../components/FormDialog";
import { formatNumber } from "../i18n/format";

type Errors = Record<string, string>;

export function ProductDetailPage() {
  const { id } = useParams();
  const pid = Number(id);
  const canWrite = useCan("product:write");
  const [product, setProduct] = useState<Product | null>(null);
  const [variants, setVariants] = useState<Variant[]>([]);
  const [bom, setBom] = useState<BomItem[]>([]);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);

  const load = useCallback(async () => {
    try {
      const [p, v, b] = await Promise.all([
        api<Product>(`/products/${pid}`),
        api<Variant[]>(`/products/${pid}/variants`),
        api<BomItem[]>(`/products/${pid}/bom`),
      ]);
      setProduct(p);
      setVariants(v);
      setBom(b);
      setLoadError(null);
    } catch (e) {
      setLoadError(errorMessage(e));
    } finally {
      setLoading(false);
    }
  }, [pid]);

  useEffect(() => {
    void load();
  }, [load]);

  // ---------- ویرایش محصول ----------
  const [editProduct, setEditProduct] = useState(false);
  const [pName, setPName] = useState("");
  const [pDesc, setPDesc] = useState("");
  const [pErrors, setPErrors] = useState<Errors>({});
  const [pFormError, setPFormError] = useState<string | null>(null);
  const [toggleProduct, setToggleProduct] = useState(false);

  // ---------- انواع ----------
  const [vEdit, setVEdit] = useState<Variant | "new" | null>(null);
  const [vSize, setVSize] = useState("");
  const [vColor, setVColor] = useState("");
  const [vSku, setVSku] = useState("");
  const [vErrors, setVErrors] = useState<Errors>({});
  const [vFormError, setVFormError] = useState<string | null>(null);
  const [vToggle, setVToggle] = useState<Variant | null>(null);

  // ---------- BOM ----------
  const [bEdit, setBEdit] = useState<BomItem | "new" | null>(null);
  const [bMaterial, setBMaterial] = useState("");
  const [bQty, setBQty] = useState("");
  const [bWaste, setBWaste] = useState("0");
  const [bErrors, setBErrors] = useState<Errors>({});
  const [bFormError, setBFormError] = useState<string | null>(null);
  const [bDelete, setBDelete] = useState<BomItem | null>(null);
  const [materials, setMaterials] = useState<Material[]>([]);

  const [busy, setBusy] = useState(false);

  /** اجرای یک عملیات نوشتنی با مدیریت خطا؛ در موفقیت فهرست‌ها دوباره بارگذاری می‌شوند. */
  const run = async (
    fn: () => Promise<unknown>,
    onFail: (message: string, fields: Errors) => void,
    onDone: () => void,
  ) => {
    setBusy(true);
    try {
      await fn();
      onDone();
      await load();
    } catch (e) {
      onFail(errorMessage(e), e instanceof ApiError ? e.fieldErrors : {});
    } finally {
      setBusy(false);
    }
  };

  const openProductForm = () => {
    if (!product) return;
    setPName(product.name);
    setPDesc(product.description ?? "");
    setPErrors({});
    setPFormError(null);
    setEditProduct(true);
  };
  const submitProduct = () => {
    if (!pName.trim()) return setPErrors({ name: "نام محصول را وارد کنید." });
    return run(
      () => api(`/products/${pid}`, { method: "PATCH", body: { name: pName, description: pDesc.trim() || null } }),
      (m, f) => (setPFormError(m), setPErrors(f)),
      () => setEditProduct(false),
    );
  };
  const confirmToggleProduct = () =>
    run(
      () => (product?.is_active ? api(`/products/${pid}`, { method: "DELETE" }) : api(`/products/${pid}`, { method: "PATCH", body: { is_active: true } })),
      (m) => setActionError(m),
      () => (setActionError(null), setToggleProduct(false)),
    ).finally(() => setToggleProduct(false));

  const openVariantForm = (t: Variant | "new") => {
    setVEdit(t);
    setVSize(t === "new" ? "" : t.size);
    setVColor(t === "new" ? "" : t.color);
    setVSku(t === "new" ? "" : t.sku);
    setVErrors({});
    setVFormError(null);
  };
  const submitVariant = () => {
    const e: Errors = {};
    if (!vSize.trim()) e.size = "سایز را وارد کنید.";
    if (!vColor.trim()) e.color = "رنگ را وارد کنید.";
    if (!vSku.trim()) e.sku = "کد sku را وارد کنید.";
    if (Object.keys(e).length) return setVErrors(e);
    const body = { size: vSize, color: vColor, sku: vSku };
    return run(
      () => (vEdit === "new" ? api(`/products/${pid}/variants`, { method: "POST", body }) : api(`/products/${pid}/variants/${(vEdit as Variant).id}`, { method: "PATCH", body })),
      (m, f) => (setVFormError(m), setVErrors(f)),
      () => setVEdit(null),
    );
  };
  const confirmToggleVariant = () => {
    const v = vToggle;
    if (!v) return;
    return run(
      () => (v.is_active ? api(`/products/${pid}/variants/${v.id}`, { method: "DELETE" }) : api(`/products/${pid}/variants/${v.id}`, { method: "PATCH", body: { is_active: true } })),
      (m) => setActionError(m),
      () => setActionError(null),
    ).finally(() => setVToggle(null));
  };

  const openBomForm = async (t: BomItem | "new") => {
    setBEdit(t);
    setBMaterial(t === "new" ? "" : String(t.material_id));
    setBQty(t === "new" ? "" : String(t.qty_per_unit));
    setBWaste(t === "new" ? "0" : String(t.waste_percent));
    setBErrors({});
    setBFormError(null);
    if (t === "new") {
      try {
        const page = await api<Page<Material>>("/materials", { query: { is_active: "true", limit: 200 } });
        setMaterials(page.items);
      } catch (e) {
        setBFormError(errorMessage(e));
      }
    }
  };
  const submitBom = () => {
    const e: Errors = {};
    if (bEdit === "new" && !bMaterial) e.material_id = "ماده را انتخاب کنید.";
    if (!bQty.trim() || Number.isNaN(Number(bQty)) || Number(bQty) <= 0) e.qty_per_unit = "عددی بزرگ‌تر از صفر وارد کنید.";
    if (bWaste.trim() === "" || Number.isNaN(Number(bWaste)) || Number(bWaste) < 0 || Number(bWaste) > 100) e.waste_percent = "عددی بین ۰ تا ۱۰۰ وارد کنید.";
    if (Object.keys(e).length) return setBErrors(e);
    return run(
      () =>
        bEdit === "new"
          ? api(`/products/${pid}/bom`, { method: "POST", body: { material_id: Number(bMaterial), qty_per_unit: Number(bQty), waste_percent: Number(bWaste) } })
          : api(`/products/${pid}/bom/${(bEdit as BomItem).id}`, { method: "PATCH", body: { qty_per_unit: Number(bQty), waste_percent: Number(bWaste) } }),
      (m, f) => (setBFormError(m), setBErrors(f)),
      () => setBEdit(null),
    );
  };
  const confirmDeleteBom = () => {
    const item = bDelete;
    if (!item) return;
    return run(
      () => api(`/products/${pid}/bom/${item.id}`, { method: "DELETE" }),
      (m) => setActionError(m),
      () => setActionError(null),
    ).finally(() => setBDelete(null));
  };

  if (loading) return <div role="status">در حال بارگذاری…</div>;
  if (loadError || !product) {
    return (
      <>
        <div className="form-error" role="alert">{loadError ?? "محصول پیدا نشد."}</div>
        <p><Link className="link" to="/products">بازگشت به فهرست محصولات</Link></p>
      </>
    );
  }

  const variantColumns: Column<Variant>[] = [
    { key: "sku", header: "sku", render: (r) => <span dir="ltr">{r.sku}</span> },
    { key: "size", header: "سایز" },
    { key: "color", header: "رنگ" },
    { key: "is_active", header: "وضعیت", render: (r) => <ActiveBadge active={r.is_active} />, searchText: () => "" },
  ];
  const bomColumns: Column<BomItem>[] = [
    { key: "material_name", header: "ماده", render: (r) => (<>{r.material_name}{!r.material_is_active && <> <span className="badge off">غیرفعال</span></>}</>) },
    { key: "qty_per_unit", header: "مصرف هر واحد", render: (r) => `${formatNumber(r.qty_per_unit)} ${r.material_unit}`, searchText: () => "" },
    { key: "waste_percent", header: "درصد ضایعات", render: (r) => `${formatNumber(r.waste_percent)}٪`, searchText: () => "" },
  ];
  if (canWrite) {
    variantColumns.push({
      key: "actions", header: "عملیات",
      render: (r) => (
        <div className="row-actions">
          <Button onClick={() => openVariantForm(r)}>ویرایش</Button>
          <Button onClick={() => setVToggle(r)}>{r.is_active ? "غیرفعال‌سازی" : "فعال‌سازی"}</Button>
        </div>
      ),
    });
    bomColumns.push({
      key: "actions", header: "عملیات",
      render: (r) => (
        <div className="row-actions">
          <Button onClick={() => void openBomForm(r)}>ویرایش</Button>
          <Button variant="danger" onClick={() => setBDelete(r)}>حذف</Button>
        </div>
      ),
    });
  }

  const usedMaterialIds = new Set(bom.map((b) => b.material_id));
  const availableMaterials = materials.filter((m) => !usedMaterialIds.has(m.id));
  const editingBom = bEdit && bEdit !== "new" ? bEdit : null;

  return (
    <>
      <p className="muted"><Link className="link" to="/products">محصولات</Link> / {product.name}</p>
      <div className="page-head">
        <h1 className="page-title">{product.name} <ActiveBadge active={product.is_active} /></h1>
        {canWrite && (
          <div className="row-actions">
            <Button onClick={openProductForm}>ویرایش محصول</Button>
            <Button onClick={() => setToggleProduct(true)}>{product.is_active ? "غیرفعال‌سازی" : "فعال‌سازی"}</Button>
          </div>
        )}
      </div>
      {product.description && <p className="muted">{product.description}</p>}
      {actionError && <div className="form-error page-error" role="alert">{actionError}</div>}

      <section className="section" aria-labelledby="variants-h">
        <div className="page-head">
          <h2 id="variants-h">انواع محصول (سایز و رنگ)</h2>
          {canWrite && product.is_active && <Button variant="primary" onClick={() => openVariantForm("new")}>نوع جدید</Button>}
        </div>
        <DataTable columns={variantColumns} rows={variants} rowKey={(r) => r.id} pageSize={50} emptyText="هنوز نوعی ثبت نشده است." />
      </section>

      <section className="section" aria-labelledby="bom-h">
        <div className="page-head">
          <h2 id="bom-h">BOM (مواد مصرفی هر واحد)</h2>
          {canWrite && product.is_active && <Button variant="primary" onClick={() => void openBomForm("new")}>ماده جدید</Button>}
        </div>
        <DataTable columns={bomColumns} rows={bom} rowKey={(r) => r.id} pageSize={50} emptyText="BOM این محصول هنوز خالی است." />
      </section>

      <FormDialog open={editProduct} title="ویرایش محصول" onClose={() => !busy && setEditProduct(false)}>
        <Form onSubmit={submitProduct} submitting={busy} error={pFormError} onCancel={() => setEditProduct(false)}>
          <TextField label="نام محصول" required value={pName} onChange={setPName} error={pErrors.name} maxLength={150} />
          <TextAreaField label="توضیحات" value={pDesc} onChange={setPDesc} error={pErrors.description} />
        </Form>
      </FormDialog>

      <FormDialog open={vEdit !== null} title={vEdit === "new" ? "نوع جدید" : "ویرایش نوع محصول"} onClose={() => !busy && setVEdit(null)}>
        <Form onSubmit={submitVariant} submitting={busy} error={vFormError} onCancel={() => setVEdit(null)}>
          <div className="form-grid">
            <TextField label="سایز" required value={vSize} onChange={setVSize} error={vErrors.size} maxLength={20} />
            <TextField label="رنگ" required value={vColor} onChange={setVColor} error={vErrors.color} maxLength={50} />
          </div>
          <TextField label="کد sku" required value={vSku} onChange={setVSku} error={vErrors.sku} dir="ltr" maxLength={80} hint="باید در کل سامانه یکتا باشد." />
        </Form>
      </FormDialog>

      <FormDialog open={bEdit !== null} title={bEdit === "new" ? "افزودن ماده به BOM" : `ویرایش مصرف «${editingBom?.material_name ?? ""}»`} onClose={() => !busy && setBEdit(null)}>
        <Form onSubmit={submitBom} submitting={busy} error={bFormError} onCancel={() => setBEdit(null)}>
          {bEdit === "new" && (
            <SelectField
              label="ماده اولیه" required value={bMaterial} onChange={setBMaterial} error={bErrors.material_id}
              placeholder="انتخاب کنید…"
              options={availableMaterials.map((m) => ({ value: String(m.id), label: `${m.name} (${m.unit})` }))}
              hint={availableMaterials.length === 0 ? "ماده فعالِ دیگری برای افزودن وجود ندارد؛ ابتدا از بخش «مواد اولیه» ماده بسازید." : undefined}
            />
          )}
          <div className="form-grid">
            <TextField label="مصرف هر واحد" required numeric value={bQty} onChange={setBQty} error={bErrors.qty_per_unit} />
            <TextField label="درصد ضایعات" numeric value={bWaste} onChange={setBWaste} error={bErrors.waste_percent} hint="عدد بین ۰ تا ۱۰۰" />
          </div>
        </Form>
      </FormDialog>

      <ConfirmDialog
        open={toggleProduct}
        title={product.is_active ? "غیرفعال‌سازی محصول" : "فعال‌سازی محصول"}
        danger={product.is_active}
        busy={busy}
        confirmLabel={product.is_active ? "غیرفعال کن" : "فعال کن"}
        onConfirm={confirmToggleProduct}
        onCancel={() => setToggleProduct(false)}
      >
        {product.is_active ? "محصول غیرفعال می‌شود (انواع و BOM آن می‌ماند) و تا فعال‌سازی دوباره نمی‌توان نوع یا ماده به آن افزود." : "محصول دوباره فعال می‌شود."}
      </ConfirmDialog>
      <ConfirmDialog
        open={vToggle !== null}
        title={vToggle?.is_active ? "غیرفعال‌سازی نوع محصول" : "فعال‌سازی نوع محصول"}
        danger={!!vToggle?.is_active}
        busy={busy}
        confirmLabel={vToggle?.is_active ? "غیرفعال کن" : "فعال کن"}
        onConfirm={confirmToggleVariant}
        onCancel={() => setVToggle(null)}
      >
        {vToggle?.is_active ? `نوع «${vToggle?.sku}» غیرفعال می‌شود و سابقه‌اش می‌ماند.` : `نوع «${vToggle?.sku}» دوباره فعال می‌شود.`}
      </ConfirmDialog>
      <ConfirmDialog
        open={bDelete !== null}
        title="حذف ماده از BOM"
        danger
        busy={busy}
        confirmLabel="حذف کن"
        onConfirm={confirmDeleteBom}
        onCancel={() => setBDelete(null)}
      >
        «{bDelete?.material_name}» از BOM این محصول برداشته می‌شود؛ سفارش‌های بعدی بدون آن محاسبه می‌شوند. این تغییر در لاگ ممیزی ثبت می‌شود.
      </ConfirmDialog>
    </>
  );
}
