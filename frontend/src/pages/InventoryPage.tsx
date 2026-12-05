import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, ApiError, errorMessage } from "../api/client";
import type { MaterialMove, Page, StockRow } from "../api/types";
import { useServerList } from "../api/useServerList";
import { useCan } from "../auth/AuthContext";
import { Button } from "../components/Button";
import { ConfirmDialog } from "../components/ConfirmDialog";
import { DataTable, type Column } from "../components/DataTable";
import { Form, TextAreaField, TextField } from "../components/Form";
import { FormDialog } from "../components/FormDialog";
import { toFaDigits } from "../i18n/digits";
import { formatDateTime, formatNumber, formatRial } from "../i18n/format";
import { parseQty, parseWhole } from "../lib/number";

const MOVE_LABELS: Record<string, string> = { receipt: "رسید", issue: "حواله", adjust: "اصلاح", return: "برگشت" };

function MovesDialog({ row, onClose }: { row: StockRow; onClose: () => void }) {
  const [page, setPage] = useState(1);
  const [data, setData] = useState<Page<MaterialMove> | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    api<Page<MaterialMove>>(`/materials/${row.material_id}/moves`, { query: { limit: 8, offset: (page - 1) * 8 } })
      .then(setData)
      .catch((e) => setError(errorMessage(e)));
  }, [row.material_id, page]);

  const columns: Column<MaterialMove>[] = [
    { key: "created_at", header: "زمان", render: (r) => formatDateTime(r.created_at) },
    { key: "type", header: "نوع", render: (r) => MOVE_LABELS[r.type] ?? r.type },
    { key: "qty", header: "تغییر", render: (r) => <span dir="ltr">{r.qty > 0 ? "+" : ""}{formatNumber(r.qty)}</span> },
    { key: "balance_after", header: "موجودی پس از حرکت", render: (r) => formatNumber(r.balance_after) },
    { key: "ref", header: "مرجع", render: (r) => (r.ref_type === "order" && r.ref_id ? <Link className="link" to={`/orders/${r.ref_id}`}>سفارش {toFaDigits(r.ref_id)}</Link> : "—") },
    { key: "unit_cost", header: "قیمت واحد", render: (r) => (r.unit_cost ? formatRial(r.unit_cost) : "—") },
    { key: "created_by_name", header: "کاربر", render: (r) => r.created_by_name ?? "—" },
  ];
  return (
    <FormDialog open title={`حرکات «${row.name}» (${row.unit})`} onClose={onClose}>
      {error && <div className="form-error" role="alert">{error}</div>}
      <DataTable
        columns={columns} rows={data?.items ?? []} rowKey={(r) => r.id} searchable={false} loading={!data && !error}
        emptyText="هنوز حرکتی ثبت نشده است."
        server={{ total: data?.total ?? 0, page, pageSize: 8, onPageChange: setPage, onSearch: () => {} }}
      />
      <div className="form-actions" style={{ marginTop: 12 }}><Button onClick={onClose}>بستن</Button></div>
    </FormDialog>
  );
}

export function InventoryPage() {
  const [belowOnly, setBelowOnly] = useState("");
  const list = useServerList<StockRow>("/stock", 10, { below_min: belowOnly });
  const canReceipt = useCan("stock:receipt");
  const canAdjust = useCan("sensitive.stock_adjust");
  const [alertCount, setAlertCount] = useState(0);
  const [moves, setMoves] = useState<StockRow | null>(null);
  const [mode, setMode] = useState<{ kind: "receipt" | "adjust"; row: StockRow } | null>(null);
  const [qty, setQty] = useState("");
  const [cost, setCost] = useState("");
  const [reason, setReason] = useState("");
  const [errors, setErrors] = useState<Record<string, string>>({});
  const [formError, setFormError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [confirmAdjust, setConfirmAdjust] = useState(false);

  useEffect(() => {
    api<Page<StockRow>>("/stock/alerts", { query: { limit: 1 } })
      .then((p) => setAlertCount(p.total))
      .catch(() => setAlertCount(0));
  }, [list.rows]);

  const open = (kind: "receipt" | "adjust", row: StockRow) => {
    setMode({ kind, row });
    setQty("");
    setCost("");
    setReason("");
    setErrors({});
    setFormError(null);
    setConfirmAdjust(false);
  };

  const validate = () => {
    const e: Record<string, string> = {};
    const isAdjust = mode?.kind === "adjust";
    const q = parseQty(qty, isAdjust);
    if (q === null || q === 0 || (!isAdjust && q <= 0)) e.qty = isAdjust ? "مقدار را وارد کنید (مثبت = افزایش، منفی = کاهش؛ حداکثر ۳ رقم اعشار)." : "مقدار مثبت وارد کنید (حداکثر ۳ رقم اعشار).";
    if (mode?.kind === "receipt" && !(parseWhole(cost) && parseWhole(cost)! > 0)) e.unit_cost = "قیمت واحد (ریال) را وارد کنید.";
    if (isAdjust && reason.trim().length < 3) e.reason = "علت اصلاح را بنویسید (حداقل ۳ نویسه).";
    if (isAdjust && q !== null && mode && mode.row.stock + q < 0) e.qty = "موجودی نمی‌تواند منفی شود.";
    setErrors(e);
    return Object.keys(e).length === 0;
  };

  const submit = async () => {
    if (!mode) return;
    setBusy(true);
    setFormError(null);
    try {
      const body =
        mode.kind === "receipt"
          ? { material_id: mode.row.material_id, qty: parseQty(qty), unit_cost: parseWhole(cost) }
          : { material_id: mode.row.material_id, qty: parseQty(qty, true), reason };
      await api(mode.kind === "receipt" ? "/stock/receipt" : "/stock/adjust", { method: "POST", body });
      setMode(null);
      setConfirmAdjust(false);
      list.reload();
    } catch (e) {
      if (e instanceof ApiError) setErrors(e.fieldErrors);
      setFormError(errorMessage(e));
      setConfirmAdjust(false);
    } finally {
      setBusy(false);
    }
  };

  const onFormSubmit = () => {
    if (!validate()) return;
    if (mode?.kind === "adjust") setConfirmAdjust(true); // اصلاح حساس: اول پیش‌نمایش اثر
    else void submit();
  };

  const columns: Column<StockRow>[] = [
    { key: "name", header: "ماده", render: (r) => (<>{r.name}{r.below_min && <> <span className="badge off">زیر حداقل</span></>}{!r.is_active && <> <span className="badge">غیرفعال</span></>}</>), searchText: (r) => r.name },
    { key: "unit", header: "واحد" },
    { key: "stock", header: "موجودی", render: (r) => formatNumber(r.stock) },
    { key: "reserved", header: "رزرو", render: (r) => formatNumber(r.reserved) },
    { key: "available", header: "قابل‌استفاده", render: (r) => formatNumber(r.available) },
    { key: "min_stock", header: "حداقل", render: (r) => formatNumber(r.min_stock) },
    {
      key: "actions", header: "عملیات",
      render: (r) => (
        <div className="row-actions">
          <Button onClick={() => setMoves(r)}>حرکات</Button>
          {canReceipt && r.is_active && <Button onClick={() => open("receipt", r)}>رسید</Button>}
          {canAdjust && <Button onClick={() => open("adjust", r)}>اصلاح موجودی</Button>}
        </div>
      ),
    },
  ];

  const isAdjust = mode?.kind === "adjust";
  const parsedAdjust = isAdjust ? parseQty(qty, true) : null;

  return (
    <>
      <div className="page-head"><h1 className="page-title">انبار</h1></div>
      {alertCount > 0 && <div className="form-error page-error" role="alert">هشدار: موجودی {toFaDigits(alertCount)} ماده کمتر از حداقل است.</div>}
      {list.error && <div className="form-error page-error" role="alert">{list.error}</div>}
      <DataTable
        columns={columns} rows={list.rows} rowKey={(r) => r.material_id} loading={list.loading}
        searchPlaceholder="جستجو در نام ماده…"
        toolbar={
          <select className="input filter" aria-label="نمایش" value={belowOnly} onChange={(e) => setBelowOnly(e.target.value)}>
            <option value="">همهٔ مواد</option>
            <option value="true">فقط زیر حداقل (هشدار)</option>
          </select>
        }
        server={{ total: list.total, page: list.page, pageSize: list.pageSize, onPageChange: list.setPage, onSearch: list.setQ }}
      />

      {moves && <MovesDialog row={moves} onClose={() => setMoves(null)} />}

      <FormDialog open={mode !== null} title={mode ? `${isAdjust ? "اصلاح موجودی" : "ثبت رسید"}: ${mode.row.name}` : ""} onClose={() => !busy && setMode(null)}>
        {mode && (
          <Form onSubmit={onFormSubmit} submitting={busy} error={formError} submitLabel={isAdjust ? "ادامه" : "ثبت رسید"} onCancel={() => setMode(null)}>
            <p className="muted">موجودی فعلی: {formatNumber(mode.row.stock)} {mode.row.unit}</p>
            <TextField label={isAdjust ? `مقدار اصلاح (${mode.row.unit}؛ منفی = کاهش)` : `مقدار (${mode.row.unit})`} numeric required value={qty} onChange={setQty} error={errors.qty} />
            {!isAdjust && <TextField label="قیمت واحد (ریال)" numeric required value={cost} onChange={setCost} error={errors.unit_cost} />}
            {isAdjust && <TextAreaField label="علت اصلاح" required value={reason} onChange={setReason} error={errors.reason} />}
          </Form>
        )}
      </FormDialog>

      <ConfirmDialog
        open={confirmAdjust} title="تأیید اصلاح موجودی" danger busy={busy} confirmLabel="ثبت اصلاح"
        onConfirm={() => void submit()} onCancel={() => setConfirmAdjust(false)}
      >
        {mode && parsedAdjust !== null && (
          <>موجودی «{mode.row.name}» از {formatNumber(mode.row.stock)} به {formatNumber(mode.row.stock + parsedAdjust)} {mode.row.unit} تغییر می‌کند. این عملیات حساس است و با علت در لاگ ممیزی ثبت می‌شود.</>
        )}
      </ConfirmDialog>
    </>
  );
}
