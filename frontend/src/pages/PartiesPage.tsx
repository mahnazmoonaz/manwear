import { useState } from "react";
import { api, ApiError, errorMessage } from "../api/client";
import type { Party } from "../api/types";
import { useServerList } from "../api/useServerList";
import { useCan } from "../auth/AuthContext";
import { Button } from "../components/Button";
import { ActiveBadge, ActiveFilterSelect } from "../components/CatalogParts";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { DataTable, type Column } from "../components/DataTable";
import { Form, TextAreaField, TextField } from "../components/Form";
import { FormDialog } from "../components/FormDialog";
import { toFaDigits } from "../i18n/digits";

interface Props {
  path: "/customers" | "/suppliers";
  title: string;
  singular: string;
  writePermission: string;
}

/** صفحهٔ مشترک مشتریان و تأمین‌کنندگان (ساختار داده یکسان است). */
export function PartiesPage({ path, title, singular, writePermission }: Props) {
  const list = useServerList<Party>(path);
  const canWrite = useCan(writePermission);
  const [editing, setEditing] = useState<Party | "new" | null>(null);
  const [toggle, setToggle] = useState<Party | null>(null);
  const [name, setName] = useState("");
  const [phone, setPhone] = useState("");
  const [address, setAddress] = useState("");
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);

  const openForm = (target: Party | "new") => {
    setEditing(target);
    setName(target === "new" ? "" : target.name);
    setPhone(target === "new" ? "" : target.phone ?? "");
    setAddress(target === "new" ? "" : target.address ?? "");
    setErrors({});
    setFormError(null);
  };

  const submit = async () => {
    if (!name.trim()) {
      setErrors({ name: "نام را وارد کنید." });
      return;
    }
    setBusy(true);
    setErrors({});
    setFormError(null);
    try {
      const body = { name, phone: phone.trim() || null, address: address.trim() || null };
      if (editing === "new") await api(path, { method: "POST", body });
      else if (editing) await api(`${path}/${editing.id}`, { method: "PATCH", body });
      setEditing(null);
      list.reload();
    } catch (e) {
      if (e instanceof ApiError) setErrors(e.fieldErrors);
      setFormError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };

  const confirmToggle = async () => {
    if (!toggle) return;
    setBusy(true);
    setActionError(null);
    try {
      if (toggle.is_active) await api(`${path}/${toggle.id}`, { method: "DELETE" });
      else await api(`${path}/${toggle.id}`, { method: "PATCH", body: { is_active: true } });
      setToggle(null);
      list.reload();
    } catch (e) {
      setActionError(errorMessage(e));
      setToggle(null);
    } finally {
      setBusy(false);
    }
  };

  const columns: Column<Party>[] = [
    { key: "name", header: "نام" },
    { key: "phone", header: "تلفن", render: (r) => (r.phone ? <span dir="ltr">{toFaDigits(r.phone)}</span> : "—") },
    { key: "address", header: "نشانی", render: (r) => r.address ?? "—" },
    { key: "is_active", header: "وضعیت", render: (r) => <ActiveBadge active={r.is_active} /> },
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
        <h1 className="page-title">{title}</h1>
        {canWrite && <Button variant="primary" onClick={() => openForm("new")}>{singular} جدید</Button>}
      </div>
      {(list.error || actionError) && <div className="form-error page-error" role="alert">{list.error ?? actionError}</div>}
      <DataTable
        columns={columns}
        rows={list.rows}
        rowKey={(r) => r.id}
        loading={list.loading}
        searchPlaceholder="جستجو در نام یا تلفن…"
        toolbar={<ActiveFilterSelect value={list.active} onChange={list.setActive} />}
        server={{ total: list.total, page: list.page, pageSize: list.pageSize, onPageChange: list.setPage, onSearch: list.setQ }}
      />

      <FormDialog open={editing !== null} title={editing === "new" ? `${singular} جدید` : `ویرایش ${singular}`} onClose={() => !busy && setEditing(null)}>
        <Form onSubmit={submit} submitting={busy} error={formError} onCancel={() => setEditing(null)}>
          <TextField label="نام" required value={name} onChange={setName} error={errors.name} maxLength={150} />
          <TextField label="تلفن" value={phone} onChange={setPhone} error={errors.phone} dir="ltr" inputMode="tel" />
          <TextAreaField label="نشانی" value={address} onChange={setAddress} error={errors.address} />
        </Form>
      </FormDialog>

      <ConfirmDialog
        open={toggle !== null}
        title={toggle?.is_active ? `غیرفعال‌سازی ${singular}` : `فعال‌سازی ${singular}`}
        danger={!!toggle?.is_active}
        busy={busy}
        confirmLabel={toggle?.is_active ? "غیرفعال کن" : "فعال کن"}
        onConfirm={confirmToggle}
        onCancel={() => setToggle(null)}
      >
        {toggle?.is_active
          ? `«${toggle?.name}» غیرفعال می‌شود ولی اطلاعات و سابقهٔ آن پاک نمی‌شود و بعداً می‌توان دوباره فعالش کرد.`
          : `«${toggle?.name}» دوباره فعال می‌شود.`}
      </ConfirmDialog>
    </>
  );
}
