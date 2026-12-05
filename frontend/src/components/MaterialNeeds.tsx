import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, errorMessage } from "../api/client";
import type { Needs, OrderDetail, Page, PurchaseRequest } from "../api/types";
import { useCan } from "../auth/AuthContext";
import { toFaDigits } from "../i18n/digits";
import { formatNumber } from "../i18n/format";
import { PURCHASE_STATUS_LABELS } from "../i18n/purchasing";
import { Button } from "./Button";
import { ConfirmDialog } from "./ConfirmDialog";

const VISIBLE = new Set(["approved", "materials_check", "waiting_purchase", "materials_allocated"]);

interface Props {
  order: OrderDetail;
  onOrderChanged: (order: OrderDetail) => void;
}

/** نیاز مواد سفارش، کسری، و دکمه‌های «محاسبه نیاز مواد» و «حواله مواد» (فقط اگر سرور اجازه می‌دهد). */
export function MaterialNeeds({ order, onOrderChanged }: Props) {
  const canRead = useCan("stock:read");
  const canSeePurchases = useCan("purchase:read");
  const [requests, setRequests] = useState<PurchaseRequest[]>([]);
  const [needs, setNeeds] = useState<Needs | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [confirmAllocate, setConfirmAllocate] = useState(false);
  const visible = canRead && VISIBLE.has(order.status);

  useEffect(() => {
    if (!visible) return;
    let stale = false;
    api<Needs>(`/orders/${order.id}/material-needs`)
      .then((n) => !stale && (setNeeds(n), setError(null)))
      .catch((e) => !stale && setError(errorMessage(e)));
    return () => {
      stale = true;
    };
  }, [visible, order.id, order.status]);

  const loadRequests = useCallback(() => {
    if (!canSeePurchases) return;
    api<Page<PurchaseRequest>>("/purchase-requests", { query: { order_id: order.id, limit: 20 } })
      .then((p) => setRequests(p.items))
      .catch(() => setRequests([]));
  }, [canSeePurchases, order.id]);

  useEffect(() => {
    if (visible) loadRequests();
  }, [visible, loadRequests, order.status]);

  const createRequest = async () => {
    setBusy(true);
    setError(null);
    try {
      await api("/purchase-requests", { method: "POST", body: { order_id: order.id } });
      loadRequests();
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
    }
  };

  const run = useCallback(
    async (path: "material-needs" | "allocate") => {
      setBusy(true);
      setError(null);
      try {
        setNeeds(await api<Needs>(`/orders/${order.id}/${path}`, { method: "POST" }));
        onOrderChanged(await api<OrderDetail>(`/orders/${order.id}`));
      } catch (e) {
        setError(errorMessage(e));
      } finally {
        setBusy(false);
        setConfirmAllocate(false);
      }
    },
    [order.id, onOrderChanged],
  );

  if (!visible) return null;
  const shortages = needs?.lines.filter((l) => l.shortfall > 0) ?? [];

  return (
    <section className="section" aria-labelledby="needs-h">
      <div className="page-head">
        <h2 id="needs-h">نیاز مواد</h2>
        <div className="row-actions">
          {order.actions.includes("check_materials") && (
            <Button variant="primary" disabled={busy} onClick={() => void run("material-needs")}>محاسبه نیاز مواد</Button>
          )}
          {order.actions.includes("request_purchase") && (
            <Button disabled={busy || (needs !== null && needs.sufficient)} onClick={() => void createRequest()}>ثبت درخواست خرید</Button>
          )}
          {order.actions.includes("allocate") && (
            <Button disabled={busy || (needs !== null && !needs.sufficient)} onClick={() => setConfirmAllocate(true)}>حواله مواد</Button>
          )}
        </div>
      </div>
      {error && <div className="form-error page-error" role="alert">{error}</div>}
      {requests.length > 0 && (
        <ul aria-label="درخواست‌های خرید این سفارش">
          {requests.map((r) => (
            <li key={r.id}>
              درخواست خرید {toFaDigits(r.id)} — {PURCHASE_STATUS_LABELS[r.status] ?? r.status}{" "}
              <Link className="link" to={r.purchase_order_id ? `/purchasing/orders/${r.purchase_order_id}` : "/purchasing"}>
                {r.purchase_order_id ? `سفارش خرید ${toFaDigits(r.purchase_order_id)}` : "مشاهده در بخش خرید"}
              </Link>
            </li>
          ))}
        </ul>
      )}
      {needs && (
        <>
          {needs.lines.length > 0 && (
            <p role="status">
              {shortages.length === 0 ? (
                <span className="badge ok">موجودی کافی است{needs.has_reservation ? " (مواد رزرو شده)" : ""}</span>
              ) : (
                <span className="badge off">کسری دارد: {shortages.map((l) => `${l.material_name} (${formatNumber(l.shortfall)} ${l.unit})`).join("، ")}</span>
              )}
            </p>
          )}
          <div className="table-wrap">
            <table className="data">
              <thead>
                <tr>
                  <th scope="col">ماده</th><th scope="col">نیاز</th><th scope="col">حواله‌شده</th><th scope="col">موجودی</th>
                  <th scope="col">رزرو دیگران</th><th scope="col">قابل‌استفاده</th><th scope="col">کسری</th>
                </tr>
              </thead>
              <tbody>
                {needs.lines.map((l) => (
                  <tr key={l.material_id}>
                    <td>{l.material_name} ({l.unit})</td>
                    <td>{formatNumber(l.required)}</td>
                    <td>{formatNumber(l.issued)}</td>
                    <td>{formatNumber(l.stock)}</td>
                    <td>{formatNumber(l.reserved_by_others)}</td>
                    <td>{formatNumber(l.available)}</td>
                    <td style={l.shortfall > 0 ? { color: "var(--danger)", fontWeight: 700 } : undefined}>{formatNumber(l.shortfall)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
      <ConfirmDialog
        open={confirmAllocate} title="حواله مواد به سفارش" busy={busy} confirmLabel="ثبت حواله"
        onConfirm={() => void run("allocate")} onCancel={() => setConfirmAllocate(false)}
      >
        مواد باقی‌ماندهٔ این سفارش از انبار خارج و سفارش به «مواد تخصیص‌یافته» منتقل می‌شود. هر ماده یک حرکت «حواله» در دفتر انبار و لاگ ممیزی دارد.
      </ConfirmDialog>
    </section>
  );
}
