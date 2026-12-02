import { toFaDigits } from "./digits";
import { formatJalaliNumeric, isoToJalali } from "../lib/jalali";

/** عدد با جداکنندهٔ هزارگان و ارقام فارسی */
export function formatNumber(n: number | null | undefined): string {
  if (n === null || n === undefined || Number.isNaN(n)) return "—";
  return toFaDigits(n.toLocaleString("en-US", { maximumFractionDigits: 4 }).replace(/,/g, "٬").replace(/\./g, "٫"));
}

/** مبلغ ریالی (BIGINT در دیتابیس؛ اینجا فقط نمایش) */
export function formatRial(n: number | null | undefined): string {
  if (n === null || n === undefined) return "—";
  return `${formatNumber(n)} ریال`;
}

/** تاریخ ISO (میلادی) → «۱۴۰۵/۰۹/۰۹» */
export function formatDate(iso: string | null | undefined): string {
  if (!iso) return "—";
  const j = isoToJalali(iso);
  return j ? toFaDigits(formatJalaliNumeric(j)) : "—";
}

/** زمان UTC از سرور → تاریخ و ساعت محلی با ارقام فارسی */
export function formatDateTime(isoUtc: string | null | undefined): string {
  if (!isoUtc) return "—";
  const d = new Date(/[zZ]|[+-]\d{2}:?\d{2}$/.test(isoUtc) ? isoUtc : `${isoUtc}Z`);
  if (Number.isNaN(d.getTime())) return "—";
  const date = formatDate(`${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`);
  const time = toFaDigits(`${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`);
  return `${date} ${time}`;
}
