import type { OrderStatus } from "../types";
import type { Tone } from "../components/Badge";

export const ORDER_STATUS_LABELS: Record<OrderStatus, string> = {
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

export const ORDER_STATUS_TONE: Record<OrderStatus, Tone> = {
  draft: "muted",
  pending_approval: "info",
  approved: "info",
  materials_check: "info",
  waiting_purchase: "warn",
  materials_allocated: "info",
  in_production: "warn",
  qc: "warn",
  rework: "warn",
  ready: "ok",
  delivered: "ok",
  closed: "muted",
  cancelled: "off",
};

export const PERIOD_LABELS = { daily: "روزانه", monthly: "ماهانه", yearly: "سالانه" } as const;
