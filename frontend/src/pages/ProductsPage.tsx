import { useState } from "react";
import { Link } from "react-router-dom";
import { api, ApiError, errorMessage } from "../api/client";
import type { Product } from "../api/types";
import { useServerList } from "../api/useServerList";
import { useCan } from "../auth/AuthContext";
import { Button } from "../components/Button";
import { ActiveBadge, ActiveFilterSelect } from "../components/CatalogParts";
import { DataTable, type Column } from "../components/DataTable";
import { Form, TextAreaField, TextField } from "../components/Form";
import { FormDialog } from "../components/FormDialog";

export function ProductsPage() {
  const list = useServerList<Product>("/products");
  const canWrite = useCan("product:write");
  const [open, setOpen] = useState(false);
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const submit = async () => {
    if (!name.trim()) return setErrors({ name: "نام محصول را وارد کنید." });
    setBusy(true);
    setErrors({});
    setFormError(null);
    try {
      await api("/products", { method: "POST", body: { name, description: description.trim() || null } });
      setOpen(false);
      setName("");
      setDescription("");
      list.reload();
    } catch (e) {
      if (e instanceof ApiError) setErrors(e.fieldErrors);
      setFormError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };

  const columns: Column<Product>[] = [
    { key: "name", header: "نام محصول", render: (r) => <Link className="link" to={`/products/${r.id}`}>{r.name}</Link>, searchText: (r) => r.name },
    { key: "description", header: "توضیحات", render: (r) => r.description ?? "—" },
    { key: "is_active", header: "وضعیت", render: (r) => <ActiveBadge active={r.is_active} /> },
  ];

  return (
    <>
      <div className="page-head">
        <h1 className="page-title">محصولات و BOM</h1>
        {canWrite && <Button variant="primary" onClick={() => { setOpen(true); setErrors({}); setFormError(null); }}>محصول جدید</Button>}
      </div>
      {list.error && <div className="form-error page-error" role="alert">{list.error}</div>}
      <DataTable
        columns={columns}
        rows={list.rows}
        rowKey={(r) => r.id}
        loading={list.loading}
        searchPlaceholder="جستجو در نام محصول…"
        toolbar={<ActiveFilterSelect value={list.active} onChange={list.setActive} />}
        server={{ total: list.total, page: list.page, pageSize: list.pageSize, onPageChange: list.setPage, onSearch: list.setQ }}
      />
      <FormDialog open={open} title="محصول جدید" onClose={() => !busy && setOpen(false)}>
        <Form onSubmit={submit} submitting={busy} error={formError} onCancel={() => setOpen(false)}>
          <TextField label="نام محصول" required value={name} onChange={setName} error={errors.name} maxLength={150} />
          <TextAreaField label="توضیحات" value={description} onChange={setDescription} error={errors.description} />
        </Form>
      </FormDialog>
    </>
  );
}
