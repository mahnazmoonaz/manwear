import { toEnDigits } from "../i18n/digits";

/** عدد صحیح نامنفی از ورودی کاربر (ارقام فارسی و جداکنندهٔ هزارگان مجاز)؛ نامعتبر → null */
export function parseWhole(input: string): number | null {
  const cleaned = toEnDigits(input).replace(/[,\s]/g, "");
  return /^\d+$/.test(cleaned) ? Number(cleaned) : null;
}

/** مقدار اعشاری با حداکثر ۳ رقم اعشار (برای مقدار مواد)؛ signed=true علامت منفی را هم می‌پذیرد. نامعتبر → null */
export function parseQty(input: string, signed = false): number | null {
  const cleaned = toEnDigits(input).replace(/[,\s]/g, "").replace(/^−/, "-");
  const re = signed ? /^-?\d+(\.\d{1,3})?$/ : /^\d+(\.\d{1,3})?$/;
  return re.test(cleaned) ? Number(cleaned) : null;
}
