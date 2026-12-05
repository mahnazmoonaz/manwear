import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api, errorMessage } from "../api/client";
import type { OrderDetail, Page, RunDetail, RunRow } from "../api/types";
import { useCan } from "../auth/AuthContext";
import { toFaDigits } from "../i18n/digits";
import { Button } from "./Button";
import { ConfirmDialog } from "./ConfirmDialog";

const HAS_RUN = new Set(["in_production", "qc", "rework", "ready", "delivered", "closed"]);

/** شروع تولید برای سفارش «مواد تخصیص‌یافته» و لینک به صفحهٔ تولید. */
export function ProductionSection({ order, onOrderChanged }: { order: OrderDetail; onOrderChanged: (o: OrderDetail) => void }) {
  const canRead = useCan("production:read");
  const navigate = useNavigate();
  const [runId, setRunId] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [confirm, setConfirm] = useState(false);
  const [busy, setBusy] = useState(false);
  const canStart = order.actions.includes("start_production");
  const showLink = canRead && HAS_RUN.has(order.status);

  useEffect(() => {
    if (!showLink) return;
    api<Page<RunRow>>("/runs", { query: { order_id: order.id, limit: 1 } })
      .then((p) => setRunId(p.items[0]?.id ?? null))
      .catch(() => setRunId(null));
  }, [showLink, order.id, order.status]);

  const start = async () => {
    setBusy(true);
    setError(null);
    try {
      const run = await api<RunDetail>("/runs", { method: "POST", body: { order_id: order.id } });
      onOrderChanged(await api<OrderDetail>(`/orders/${order.id}`));
      navigate(`/production/${run.id}`);
    } catch (e) {
      setError(errorMessage(e));
    } finally {
      setBusy(false);
      setConfirm(false);
    }
  };

  if (!canStart && !(showLink && runId)) return null;
  return (
    <section className="section" aria-labelledby="prod-h">
      <div className="page-head">
        <h2 id="prod-h">تولید</h2>
        <div className="row-actions">
          {canStart && <Button variant="primary" disabled={busy} onClick={() => setConfirm(true)}>شروع تولید</Button>}
          {showLink && runId && <Link className="btn" to={`/production/${runId}`}>مشاهدهٔ تولید {toFaDigits(runId)}</Link>}
        </div>
      </div>
      {error && <div className="form-error page-error" role="alert">{error}</div>}
      <ConfirmDialog open={confirm} title="شروع تولید" busy={busy} confirmLabel="شروع" onConfirm={() => void start()} onCancel={() => setConfirm(false)}>
        سفارش به «در حال تولید» می‌رود و مراحل برش، دوخت، اتو و بسته‌بندی به ترتیب ثبت می‌شود.
      </ConfirmDialog>
    </section>
  );
}
