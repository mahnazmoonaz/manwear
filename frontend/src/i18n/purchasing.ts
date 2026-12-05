import type { Step } from "../components/Stepper";

export const PURCHASE_STATUS_LABELS: Record<string, string> = {
  requested: "درخواست‌شده",
  approved: "تأییدشده",
  partially_received: "دریافت جزئی",
  received: "دریافت‌شده",
  payable_recorded: "بدهی ثبت‌شده",
};

export const PURCHASE_STEPS: Step[] = Object.entries(PURCHASE_STATUS_LABELS).map(([key, label]) => ({ key, label }));
