import type { Step } from "../components/Stepper";

export const ORDER_STATUS_LABELS: Record<string, string> = {
  draft: "پیش‌نویس",
  pending_approval: "در انتظار تأیید",
  approved: "تأییدشده",
  materials_check: "بررسی مواد",
  waiting_purchase: "در انتظار خرید",
  materials_allocated: "مواد تخصیص‌یافته",
  in_production: "در حال تولید",
  qc: "کنترل کیفیت",
  rework: "دوباره‌کاری",
  ready: "آماده تحویل",
  delivered: "تحویل‌شده",
  closed: "بسته‌شده",
  cancelled: "لغوشده",
};

const MAIN_FLOW = [
  "draft", "pending_approval", "approved", "materials_check", "materials_allocated",
  "in_production", "qc", "ready", "delivered", "closed",
];

/** مراحل نوار وضعیت؛ «در انتظار خرید» و «دوباره‌کاری» فقط وقتی سفارش در آن‌هاست اضافه می‌شوند. */
export function orderSteps(status: string): Step[] {
  const keys = [...MAIN_FLOW];
  if (status === "waiting_purchase") keys.splice(keys.indexOf("materials_check") + 1, 0, "waiting_purchase");
  if (status === "rework") keys.splice(keys.indexOf("qc") + 1, 0, "rework");
  return keys.map((key) => ({ key, label: ORDER_STATUS_LABELS[key] }));
}
