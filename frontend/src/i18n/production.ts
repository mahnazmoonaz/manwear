export const RUN_STATUS_LABELS: Record<string, string> = {
  in_progress: "در حال تولید",
  qc: "کنترل کیفیت",
  rework: "دوباره‌کاری",
  completed: "تکمیل‌شده",
  cancelled: "لغوشده",
};
export const DECISION_LABELS: Record<string, string> = { rework: "دوباره‌کاری", accept: "پذیرش", reject: "رد (ضایعات)" };
export const PRODUCTION_STEPS: { code: string; name: string }[] = [
  { code: "cutting", name: "برش" },
  { code: "sewing", name: "دوخت" },
  { code: "ironing", name: "اتو" },
  { code: "packaging", name: "بسته‌بندی" },
];
export const percent = (rate: number | null) =>
  rate === null ? "—" : `${String(Math.round(rate * 1000) / 10).replace(/\d/g, (d) => "۰۱۲۳۴۵۶۷۸۹"[Number(d)]).replace(".", "٫")}٪`;
