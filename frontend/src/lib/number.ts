import { toEnDigits } from "../i18n/digits";

/** عدد صحیح نامنفی از ورودی کاربر (ارقام فارسی و جداکنندهٔ هزارگان مجاز)؛ نامعتبر → null */
export function parseWhole(input: string): number | null {
  const cleaned = toEnDigits(input).replace(/[,\s]/g, "");
  return /^\d+$/.test(cleaned) ? Number(cleaned) : null;
}
