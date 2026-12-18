import { useMemo, useState } from "react";
import type { AuditEntry } from "../api/types";
import { useServerList } from "../api/useServerList";
import { Button } from "../components/Button";
import { DataTable, type Column } from "../components/DataTable";
import { FormDialog } from "../components/FormDialog";
import { JalaliDatePicker } from "../components/JalaliDatePicker";
import { toEnDigits, toFaDigits } from "../i18n/digits";
import { formatDateTime } from "../i18n/format";

// روز کامل به وقت ایران (UTC+03:30)
const startOf = (iso: string) => (iso ? `${iso}T00:00:00+03:30` : "");
const endOf = (iso: string) => (iso ? `${iso}T23:59:59+03:30` : "");

export function AuditPage() {
  const [entity, setEntity] = useState("");
  const [userId, setUserId] = useState("");
  const [from, setFrom] = useState("");
  const [to, setTo] = useState("");
  const [detail, setDetail] = useState<AuditEntry | null>(null);
  const extra = useMemo(() => {
    const uid = toEnDigits(userId).trim();
    return { entity: entity.trim(), user: /^\d+$/.test(uid) ? uid : "", from: startOf(from), to: endOf(to) };
  }, [entity, userId, from, to]);
  const list = useServerList<AuditEntry>("/audit", 20, extra);

  const columns: Column<AuditEntry>[] = [
    { key: "at", header: "زمان", render: (r) => formatDateTime(r.at) },
    { key: "user_id", header: "کاربر (شناسه)", render: (r) => (r.user_id ? toFaDigits(r.user_id) : "—") },
    { key: "action", header: "عملیات", render: (r) => <span dir="ltr">{r.action}</span> },
    { key: "entity", header: "موجودیت", render: (r) => <>{r.entity}{r.entity_id ? ` #${toFaDigits(r.entity_id)}` : ""}</> },
    { key: "result", header: "نتیجه", render: (r) => <span className={`badge ${r.result === "success" ? "ok" : "off"}`}>{r.result === "success" ? "موفق" : r.result}</span> },
    { key: "detail", header: "", render: (r) => <Button onClick={() => setDetail(r)}>جزئیات</Button> },
  ];
  return (
    <>
      <h1 className="page-title">لاگ ممیزی</h1>
      <div className="card" style={{ marginBottom: 16 }}>
        <div className="form-grid">
          <div className="field"><label htmlFor="aud-entity">موجودیت (مثلاً order)</label><input id="aud-entity" className="input" dir="ltr" value={entity} onChange={(e) => setEntity(e.target.value)} /></div>
          <div className="field"><label htmlFor="aud-user">شناسه کاربر</label><input id="aud-user" className="input num" inputMode="numeric" value={userId} onChange={(e) => setUserId(toEnDigits(e.target.value))} /></div>
          <JalaliDatePicker label="از تاریخ" value={from} onChange={setFrom} />
          <JalaliDatePicker label="تا تاریخ" value={to} onChange={setTo} />
        </div>
        {(from || to || entity || userId) && <div style={{ marginTop: 8 }}><Button onClick={() => { setEntity(""); setUserId(""); setFrom(""); setTo(""); }}>پاک کردن فیلترها</Button></div>}
      </div>
      {list.error && <div className="form-error page-error" role="alert">{list.error}</div>}
      <DataTable columns={columns} rows={list.rows} rowKey={(r) => r.id} loading={list.loading} searchable={false}
        server={{ total: list.total, page: list.page, pageSize: list.pageSize, onPageChange: list.setPage, onSearch: list.setQ }} emptyText="لاگی با این فیلترها پیدا نشد." />
      {detail && (
        <FormDialog open title={`${detail.action} — ${detail.entity}${detail.entity_id ? ` #${toFaDigits(detail.entity_id)}` : ""}`} onClose={() => setDetail(null)}>
          <p className="muted">{formatDateTime(detail.at)}{detail.ip ? ` — IP: ${detail.ip}` : ""}</p>
          <h3>قبل</h3>
          <pre dir="ltr" style={{ overflow: "auto", maxHeight: 220 }}>{detail.before ? JSON.stringify(detail.before, null, 2) : "—"}</pre>
          <h3>بعد</h3>
          <pre dir="ltr" style={{ overflow: "auto", maxHeight: 220 }}>{detail.after ? JSON.stringify(detail.after, null, 2) : "—"}</pre>
          <div className="form-actions"><Button onClick={() => setDetail(null)}>بستن</Button></div>
        </FormDialog>
      )}
    </>
  );
}
