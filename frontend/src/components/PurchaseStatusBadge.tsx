import { PURCHASE_STATUS_LABELS } from "../i18n/purchasing";

export function PurchaseStatusBadge({ status }: { status: string }) {
  const tone = status === "payable_recorded" || status === "received" ? "ok" : "warn";
  return <span className={`badge ${tone}`}>{PURCHASE_STATUS_LABELS[status] ?? status}</span>;
}
