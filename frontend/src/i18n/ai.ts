export const AI_KIND_LABELS: Record<string, string> = {
  reorder: "سفارش مجدد مواد", delay_risk: "ریسک تأخیر", anomaly: "ناهنجاری", priority: "اولویت تولید", summary: "خلاصه", marketing_text: "متن تبلیغاتی",
};
export const AI_STATUS_LABELS: Record<string, string> = {
  proposed: "منتظر تصمیم", approved: "تأییدشده", rejected: "ردشده", modified: "اصلاح و اجراشده", expired: "منقضی‌شده",
};
export const ENTITY_LABELS: Record<string, string> = {
  order: "سفارش", material: "ماده", customer: "مشتری", supplier: "تأمین‌کننده", production_run: "تولید",
};
export const TOOL_LABELS: Record<string, string> = {
  get_orders: "سفارش‌ها", get_stock: "موجودی انبار", get_material_needs: "نیاز مواد", get_production_status: "وضعیت تولید",
  get_sales_summary: "خلاصه فروش", get_financial_summary: "خلاصه مالی", get_customers_summary: "خلاصه مشتریان",
};

/** مسیر صفحهٔ هر رکورد؛ برای موجودیت‌های بدون صفحهٔ جزئیات null */
export function recordPath(entity: string, id: number): string | null {
  if (entity === "order") return `/orders/${id}`;
  if (entity === "production_run") return `/production/${id}`;
  return null;
}

/** توضیح اثر عملیات پیشنهادی، برای پیش‌نمایش قبل از تأیید */
export function describeAction(action?: { type: string; params: Record<string, unknown> }): { label: string; effect: string } | null {
  if (!action) return null;
  if (action.type === "acknowledge") return { label: "فقط ثبت مشاهده", effect: "هیچ داده‌ای در سامانه تغییر نمی‌کند؛ فقط ثبت می‌شود که این پیشنهاد را دیده‌اید." };
  if (action.type === "create_purchase_request") {
    return {
      label: `ساخت درخواست خرید برای سفارش ${String(action.params.order_id ?? "؟")}`,
      effect: "یک درخواست خرید از کسری مواد همان سفارش ساخته می‌شود. اگر سفارش در انتظار خرید نباشد یا کسری نداشته باشد، سامانه آن را رد می‌کند.",
    };
  }
  return { label: action.type, effect: "این عملیات در این نسخه قابل اجرا نیست." };
}
