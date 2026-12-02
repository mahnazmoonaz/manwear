import { useState } from "react";
import { api, ApiError, errorMessage } from "../api/client";
import type { Material } from "../api/types";
import { useServerList } from "../api/useServerList";
import { useCan } from "../auth/AuthContext";
import { Button } from "../components/Button";
import { ActiveBadge, ActiveFilterSelect } from "../components/CatalogParts";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { DataTable, type Column } from "../components/DataTable";
import { Form, TextField } from "../components/Form";
import { FormDialog } from "../components/FormDialog";
import { formatNumber } from "../i18n/format";

export function MaterialsPage() {
  const list = useServerList<Material>("/materials");
  const canWrite = useCan("material:write");
  const [editing, setEditing] = useState<Material | "new" | null>(null);
  const [toggle, setToggle] = useState<Material | null>(null);
  const [name, setName] = useState("");
  const [unit, setUnit] = useState("");
  const [minStock, setMinStock] = useState("0");
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);

  const openForm = (t: Material | "new") => {
    setEditing(t);
    setName(t === "new" ? "" : t.name);
    setUnit(t === "new" ? "" : t.unit);
    setMinStock(t === "new" ? "0" : String(t.min_stock));
    setErrors({});
    setFormError(null);
  };

  const submit = async () => {
    const e: Record<string, string> = {};
    if (!name.trim()) e.name = "نام را وارد کنید.";
    if (!unit.trim()) e.unit = "واحد را وارد کنید.";
    if (minStock.trim() === "" || Number.isNaN(Number(minStock)) || Number(minStock) < 0) e.min_stock = "عدد صفر یا بزرگ‌تر وارد کنید.";
    if (Object.keys(e).length) return setErrors(e);
    setBusy(true);
    setErrors({});
    setFormError(null);
    try {
      const body = { name, unit, min_stock: Number(minStock) };
      if (editing === "new") await api("/materials", { method: "POST", body });
      else if (editing) await api(`/materials/${editing.id}`, { method: "PATCH", body });
      setEditing(null);
      list.reload();
    } catch (err) {
      if (err instanceof ApiError) setErrors(err.fieldErrors);
      setFormError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };

  const confirmToggle = async () => {
    if (!toggle) return;
    setBusy(true);
    setActionError(null);
    try {
      if (toggle.is_active) await api(`/materials/${toggle.id}`, { method: "DELETE" });
      else await api(`/materials/${toggle.id}`, { method: "PATCH", body: { is_active: true } });
      list.reload();
    } catch (err) {
      setActionError(errorMessage(err));
    } finally {
      setToggle(null);
      setBusy(false);
    }
  };

  const columns: Column<Material>[] = [
    { key: "name", header: "نام ماده" },
    { key: "unit", header: "واحد" },
    { key: "min_stock", header: "حداقل موجودی", render: (r) => formatNumber(r.min_stock), searchText: () => "" },
    { key: "is_active", header: "وضعیت", render: (r) => <ActiveBadge active={r.is_active} />, searchText: () => "" },
  ];
  if (canWrite) {
    columns.push({
      key: "actions",
      header: "عملیات",
      render: (r) => (
        <div className="row-actions">
          <Button onClick={() => openForm(r)}>ویرایش</Button>
          <Button onClick={() => setToggle(r)}>{r.is_active ? "غیرفعال‌سازی" : "فعال‌سازی"}</Button>
        </div>
      ),
    });
  }

  return (
    <>
      <div className="page-head">
        <h1 className="page-title">مواد اولیه</h1>
        {canWrite && <Button variant="primary" onClick={() => openForm("new")}>ماده جدید</Button>}
      </div>
      {(list.error || actionError) && <div className="form-error page-error" role="alert">{list.error ?? actionError}</div>}
      <DataTable
        columns={columns}
        rows={list.rows}
        rowKey={(r) => r.id}
        loading={list.loading}
        searchPlaceholder="جستجو در نام ماده…"
        toolbar={<ActiveFilterSelect value={list.active} onChange={list.setActive} />}
        server={{ total: list.total, page: list.page, pageSize: list.pageSize, onPageChange: list.setPage, onSearch: list.setQ }}
      />
      <FormDialog open={editing !== null} title={editing === "new" ? "ماده جدید" : "ویرایش ماده"} onClose={() => !busy && setEditing(null)}>
        <Form onSubmit={submit} submitting={busy} error={formError} onCancel={() => setEditing(null)}>
          <TextField label="نام ماده" required value={name} onChange={setName} error={errors.name} maxLength={150} />
          <TextField label="واحد (مثلاً متر، عدد، کیلوگرم)" required value={unit} onChange={setUnit} error={errors.unit} maxLength={30} />
          <TextField label="حداقل موجودی" numeric value={minStock} onChange={setMinStock} error={errors.min_stock} hint="با کمتر شدن موجودی از این مقدار هشدار داده می‌شود." />
        </Form>
      </FormDialog>
      <ConfirmDialog
        open={toggle !== null}
        title={toggle?.is_active ? "غیرفعال‌سازی ماده" : "فعال‌سازی ماده"}
        danger={!!toggle?.is_active}
        busy={busy}
        confirmLabel={toggle?.is_active ? "غیرفعال کن" : "فعال کن"}
        onConfirm={confirmToggle}
        onCancel={() => setToggle(null)}
      >
        {toggle?.is_active
          ? `«${toggle?.name}» غیرفعال می‌شود؛ در BOM جدید قابل انتخاب نخواهد بود ولی سابقه‌اش می‌ماند.`
          : `«${toggle?.name}» دوباره فعال می‌شود.`}
      </ConfirmDialog>
    </>
  );
}
