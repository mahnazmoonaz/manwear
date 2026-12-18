const FA = "۰۱۲۳۴۵۶۷۸۹";

export const toFaDigits = (v: string | number): string => String(v).replace(/\d/g, (d) => FA[Number(d)]);

export const toEnDigits = (v: string): string =>
  v.replace(/[۰-۹]/g, (d) => String(FA.indexOf(d))).replace(/[٠-٩]/g, (d) => String(d.charCodeAt(0) - 1632));

/** عدد با جداکنندهٔ هزارگان و ارقام فارسی */
export function formatNumber(n: number, digits = 0): string {
  return toFaDigits(n.toLocaleString("en-US", { maximumFractionDigits: digits }).replace(/,/g, "٬").replace(/\./g, "٫"));
}

export const formatRial = (n: number): string => `${formatNumber(n)} ریال`;

/** مبلغ کوتاه‌شده: «۴٫۲ میلیارد»، «۱۲۰ میلیون» */
export function formatCompact(n: number): string {
  const a = Math.abs(n);
  if (a >= 1e9) return `${formatNumber(n / 1e9, 1)} میلیارد`;
  if (a >= 1e6) return `${formatNumber(n / 1e6, 0)} میلیون`;
  return formatNumber(n);
}

export const formatPercent = (n: number, digits = 1): string => `${formatNumber(n, digits)}٪`;
