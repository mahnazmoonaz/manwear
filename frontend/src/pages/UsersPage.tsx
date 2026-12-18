import { useCallback, useEffect, useState } from "react";
import { api, errorMessage } from "../api/client";
import type { PermissionRow, RoleRow, UserRow } from "../api/types";
import { Button } from "../components/Button";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { DataTable, type Column } from "../components/DataTable";
import { Form, SelectField, TextAreaField, TextField } from "../components/Form";
import { FormDialog } from "../components/FormDialog";
import { toFaDigits } from "../i18n/digits";
import { formatDateTime } from "../i18n/format";
import { ROLE_LABELS, type Role } from "../i18n/fa";

const roleLabel = (name: string) => ROLE_LABELS[name as Role] ?? name;

function useLoad<T>(path: string) {
  const [data, setData] = useState<T[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const reload = useCallback(() => {
    setLoading(true);
    api<T[]>(path).then((d) => { setData(d); setError(null); }).catch((e) => setError(errorMessage(e))).finally(() => setLoading(false));
  }, [path]);
  useEffect(reload, [reload]);
  return { data, loading, error, reload };
}

// ====================== کاربران ======================

function UserDialog({ user, roles, onClose, onSaved }: { user: UserRow | null; roles: RoleRow[]; onClose: () => void; onSaved: () => void }) {
  const [username, setUsername] = useState(user?.username ?? "");
  const [fullName, setFullName] = useState(user?.full_name ?? "");
  const [roleId, setRoleId] = useState(user ? String(user.role_id) : "");
  const [password, setPassword] = useState("");
  const [active, setActive] = useState(user?.is_active ?? true);
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const submit = async () => {
    const e: Record<string, string> = {};
    if (!user && username.trim().length < 3) e.username = "نام کاربری حداقل ۳ نویسه است.";
    if (!roleId) e.role = "نقش را انتخاب کنید.";
    if ((!user || password) && password.length < 8) e.password = "رمز عبور حداقل ۸ نویسه است.";
    setErrors(e);
    if (Object.keys(e).length) return;
    setBusy(true);
    setError(null);
    try {
      if (user) {
        const body: Record<string, unknown> = { full_name: fullName.trim() || null, role_id: Number(roleId), is_active: active };
        if (password) body.password = password;
        await api(`/users/${user.id}`, { method: "PATCH", body });
      } else {
        await api("/users", { method: "POST", body: { username: username.trim(), password, full_name: fullName.trim() || null, role_id: Number(roleId) } });
      }
      onSaved();
    } catch (err) {
      setError(errorMessage(err));
    } finally {
      setBusy(false);
    }
  };
  return (
    <FormDialog open title={user ? `ویرایش کاربر ${user.username}` : "کاربر جدید"} onClose={onClose}>
      <Form onSubmit={submit} submitting={busy} error={error} onCancel={onClose}>
        {!user && <TextField label="نام کاربری" required dir="ltr" value={username} onChange={setUsername} error={errors.username} />}
        <TextField label="نام کامل" value={fullName} onChange={setFullName} />
        <SelectField label="نقش" required value={roleId} onChange={setRoleId} placeholder="انتخاب…" error={errors.role}
          options={roles.map((r) => ({ value: String(r.id), label: roleLabel(r.name) }))} />
        <TextField label={user ? "رمز عبور جدید" : "رمز عبور"} required={!user} type="password" dir="ltr" autoComplete="new-password"
          value={password} onChange={setPassword} error={errors.password} hint={user ? "اگر نمی‌خواهید رمز عوض شود خالی بگذارید." : "حداقل ۸ نویسه"} />
        {user && (
          <label className="field" style={{ flexDirection: "row", gap: 8, alignItems: "center" }}>
            <input type="checkbox" checked={active} onChange={(e) => setActive(e.target.checked)} /> کاربر فعال است
          </label>
        )}
      </Form>
    </FormDialog>
  );
}

function UsersTab() {
  const users = useLoad<UserRow>("/users");
  const roles = useLoad<RoleRow>("/roles");
  const [dialog, setDialog] = useState<{ user: UserRow | null } | null>(null);
  const [deactivating, setDeactivating] = useState<UserRow | null>(null);
  const [busy, setBusy] = useState(false);
  const [modalError, setModalError] = useState<string | null>(null);

  const deactivate = async () => {
    if (!deactivating) return;
    setBusy(true);
    setModalError(null);
    try {
      await api(`/users/${deactivating.id}`, { method: "DELETE" });
      setDeactivating(null);
      users.reload();
    } catch (e) {
      setModalError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };
  const columns: Column<UserRow>[] = [
    { key: "username", header: "نام کاربری" },
    { key: "full_name", header: "نام کامل", render: (r) => r.full_name ?? "—" },
    { key: "role_name", header: "نقش", render: (r) => roleLabel(r.role_name), searchText: (r) => roleLabel(r.role_name) },
    { key: "is_active", header: "وضعیت", render: (r) => <span className={`badge ${r.is_active ? "ok" : "off"}`}>{r.is_active ? "فعال" : "غیرفعال"}</span>, searchText: () => "" },
    { key: "created_at", header: "ساخته‌شده", render: (r) => formatDateTime(r.created_at), searchText: () => "" },
    {
      key: "actions", header: "عملیات", searchText: () => "",
      render: (r) => (
        <div className="row-actions">
          <Button onClick={() => setDialog({ user: r })}>ویرایش</Button>
          {r.is_active && <Button variant="danger" onClick={() => { setModalError(null); setDeactivating(r); }}>غیرفعال‌سازی</Button>}
        </div>
      ),
    },
  ];
  return (
    <>
      <div className="page-head"><span /><Button variant="primary" onClick={() => setDialog({ user: null })}>کاربر جدید</Button></div>
      {users.error && <div className="form-error page-error" role="alert">{users.error}</div>}
      <DataTable columns={columns} rows={users.data} rowKey={(r) => r.id} loading={users.loading} searchPlaceholder="جستجوی کاربر…" />
      {dialog && <UserDialog user={dialog.user} roles={roles.data} onClose={() => setDialog(null)} onSaved={() => { setDialog(null); users.reload(); }} />}
      <ConfirmDialog open={!!deactivating} title="غیرفعال‌سازی کاربر" danger busy={busy} confirmLabel="غیرفعال شود" onConfirm={() => void deactivate()} onCancel={() => setDeactivating(null)}>
        {deactivating && (
          <>
            <div className="preview-box" role="status">کاربر «{deactivating.username}» دیگر نمی‌تواند وارد شود. رکوردهای او و لاگ‌هایش پاک نمی‌شود.</div>
            {modalError && <div className="form-error" role="alert">{modalError}</div>}
          </>
        )}
      </ConfirmDialog>
    </>
  );
}

// ====================== نقش‌ها ======================

function RoleDialog({ role, permissions, onClose, onSaved }: { role: RoleRow | null; permissions: PermissionRow[]; onClose: () => void; onSaved: () => void }) {
  const [name, setName] = useState(role?.name ?? "");
  const [description, setDescription] = useState(role?.description ?? "");
  const [selected, setSelected] = useState<Set<string>>(new Set(role?.permissions ?? []));
  const [nameError, setNameError] = useState<string | undefined>();
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const toggle = (code: string) => setSelected((s) => { const n = new Set(s); if (n.has(code)) n.delete(code); else n.add(code); return n; });

  const submit = async () => {
    if (!role && !/^[a-z][a-z0-9_]{1,49}$/.test(name)) return setNameError("نام نقش با حروف کوچک لاتین، عدد و _ باشد (حداقل ۲ نویسه).");
    setNameError(undefined);
    setBusy(true);
    setError(null);
    try {
      const body = { description: description.trim() || null, permissions: [...selected].sort() };
      if (role) await api(`/roles/${role.id}`, { method: "PATCH", body });
      else await api("/roles", { method: "POST", body: { name, ...body } });
      onSaved();
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };
  return (
    <FormDialog open title={role ? `ویرایش نقش ${roleLabel(role.name)}` : "نقش جدید"} onClose={onClose}>
      <Form onSubmit={submit} submitting={busy} error={error} onCancel={onClose}>
        {!role && <TextField label="نام نقش (لاتین)" required dir="ltr" value={name} onChange={setName} error={nameError} />}
        <TextAreaField label="توضیح" value={description} onChange={setDescription} rows={2} />
        <fieldset style={{ border: "1px solid var(--line)", borderRadius: 8, padding: 12 }}>
          <legend>مجوزها ({toFaDigits(selected.size)})</legend>
          <div style={{ display: "grid", gap: 6, maxHeight: 280, overflow: "auto" }}>
            {permissions.map((p) => (
              <label key={p.code} style={{ display: "flex", gap: 8, alignItems: "center" }}>
                <input type="checkbox" checked={selected.has(p.code)} onChange={() => toggle(p.code)} />
                <span>{p.description ?? p.code} <span className="muted" dir="ltr">({p.code})</span></span>
              </label>
            ))}
          </div>
        </fieldset>
      </Form>
    </FormDialog>
  );
}

function RolesTab() {
  const roles = useLoad<RoleRow>("/roles");
  const perms = useLoad<PermissionRow>("/permissions");
  const [dialog, setDialog] = useState<{ role: RoleRow | null } | null>(null);
  const [deleting, setDeleting] = useState<RoleRow | null>(null);
  const [busy, setBusy] = useState(false);
  const [modalError, setModalError] = useState<string | null>(null);

  const remove = async () => {
    if (!deleting) return;
    setBusy(true);
    setModalError(null);
    try {
      await api(`/roles/${deleting.id}`, { method: "DELETE" });
      setDeleting(null);
      roles.reload();
    } catch (e) {
      setModalError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };
  const columns: Column<RoleRow>[] = [
    { key: "name", header: "نقش", render: (r) => <>{roleLabel(r.name)} <span className="muted" dir="ltr">({r.name})</span></>, searchText: (r) => `${roleLabel(r.name)} ${r.name}` },
    { key: "description", header: "توضیح", render: (r) => r.description ?? "—" },
    { key: "permissions", header: "تعداد مجوز", render: (r) => toFaDigits(r.permissions.length), searchText: () => "" },
    { key: "is_system", header: "نوع", render: (r) => (r.is_system ? <span className="badge">پایه</span> : "سفارشی"), searchText: () => "" },
    {
      key: "actions", header: "عملیات", searchText: () => "",
      render: (r) => (
        <div className="row-actions">
          <Button disabled={r.name === "admin"} onClick={() => setDialog({ role: r })}>ویرایش مجوزها</Button>
          {!r.is_system && <Button variant="danger" onClick={() => { setModalError(null); setDeleting(r); }}>حذف</Button>}
        </div>
      ),
    },
  ];
  return (
    <>
      <div className="page-head"><span /><Button variant="primary" onClick={() => setDialog({ role: null })}>نقش جدید</Button></div>
      {(roles.error || perms.error) && <div className="form-error page-error" role="alert">{roles.error ?? perms.error}</div>}
      <DataTable columns={columns} rows={roles.data} rowKey={(r) => r.id} loading={roles.loading} searchable={false} />
      {dialog && <RoleDialog role={dialog.role} permissions={perms.data} onClose={() => setDialog(null)} onSaved={() => { setDialog(null); roles.reload(); }} />}
      <ConfirmDialog open={!!deleting} title="حذف نقش" danger busy={busy} confirmLabel="حذف نقش" onConfirm={() => void remove()} onCancel={() => setDeleting(null)}>
        {deleting && (
          <>
            <div className="preview-box" role="status">نقش «{deleting.name}» حذف می‌شود. نقش‌های پایه یا نقشی که به کاربر داده شده حذف نمی‌شود.</div>
            {modalError && <div className="form-error" role="alert">{modalError}</div>}
          </>
        )}
      </ConfirmDialog>
    </>
  );
}

export function UsersPage() {
  const [tab, setTab] = useState<"users" | "roles">("users");
  return (
    <>
      <div className="page-head">
        <h1 className="page-title">کاربران و نقش‌ها</h1>
        <div className="row-actions" role="tablist" aria-label="کاربران و نقش‌ها">
          <Button role="tab" aria-selected={tab === "users"} variant={tab === "users" ? "primary" : "default"} onClick={() => setTab("users")}>کاربران</Button>
          <Button role="tab" aria-selected={tab === "roles"} variant={tab === "roles" ? "primary" : "default"} onClick={() => setTab("roles")}>نقش‌ها و مجوزها</Button>
        </div>
      </div>
      {tab === "users" ? <UsersTab /> : <RolesTab />}
    </>
  );
}
