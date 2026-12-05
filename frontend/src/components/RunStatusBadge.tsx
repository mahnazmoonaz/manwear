import { RUN_STATUS_LABELS } from "../i18n/production";

export function RunStatusBadge({ status }: { status: string }) {
  const tone = status === "completed" ? "ok" : status === "cancelled" ? "off" : "warn";
  return <span className={`badge ${tone}`}>{RUN_STATUS_LABELS[status] ?? status}</span>;
}
