import type { FinEntry } from "../api/types";

export const FIN_TYPE_LABELS: Record<string, string> = { income: "فروش", expense: "هزینه / خرید", receipt: "دریافت", payment: "پرداخت" };
export const FIN_STATUS_LABELS: Record<string, string> = { draft: "پیش‌نویس", approved: "تأییدشده", void: "باطل" };
export const STATE_LABELS: Record<"customer" | "supplier", Record<string, string>> = {
  customer: { debtor: "مشتری بدهکار است", creditor: "مشتری بستانکار است", settled: "تسویه" },
  supplier: { debtor: "تأمین‌کننده بدهکار است", creditor: "ما بدهکاریم", settled: "تسویه" },
};

/** اثر تأیید/ابطال یک سند بر مانده حساب، برای پیش‌نمایش قبل از تأیید */
export function effectText(e: Pick<FinEntry, "type" | "customer_name" | "supplier_name">, fmt: (n: number) => string, amount: number, reverse = false): string {
  const up = !reverse;
  const party = e.customer_name ?? e.supplier_name ?? "";
  const who = party ? `«${party}»` : "";
  switch (e.type) {
    case "income": return `${up ? "افزایش" : "کاهش"} بدهی مشتری ${who} به‌اندازهٔ ${fmt(amount)}`;
    case "receipt": return `${up ? "کاهش" : "افزایش"} بدهی مشتری ${who} به‌اندازهٔ ${fmt(amount)}`;
    case "expense": return `${up ? "افزایش" : "کاهش"} بدهی ما به تأمین‌کننده ${who} به‌اندازهٔ ${fmt(amount)}`;
    default: return `${up ? "کاهش" : "افزایش"} بدهی ما به تأمین‌کننده ${who} به‌اندازهٔ ${fmt(amount)}`;
  }
}
