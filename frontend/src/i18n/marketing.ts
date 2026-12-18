export const LEAD_STATUS_LABELS: Record<string, string> = {
  new: "جدید", following: "در حال پیگیری", quoted: "پیش‌فاکتور شده", converted: "تبدیل‌شده", lost: "از دست رفته",
};
export const QUOTE_STATUS_LABELS: Record<string, string> = {
  draft: "پیش‌نویس", sent: "ارسال‌شده", accepted: "پذیرفته‌شده", rejected: "ردشده", converted: "تبدیل‌شده به سفارش",
};
export const CAMPAIGN_STATUS_LABELS: Record<string, string> = { draft: "پیش‌نویس", approved: "تأییدشده", sent: "ارسال‌شده" };

/** فقط برای نمایش دکمه‌ها؛ قاعدهٔ اصلی انتقال سرور است. «تبدیل‌شده» فقط با تبدیل پیش‌فاکتور. */
export const LEAD_NEXT: Record<string, string[]> = {
  new: ["following", "quoted", "lost"], following: ["quoted", "lost"], quoted: ["following", "lost"], converted: [], lost: ["following"],
};
export const QUOTE_ACTION_LABELS: Record<string, string> = {
  edit: "ویرایش", send: "ارسال به مشتری", accept: "ثبت تأیید مشتری", reject: "ثبت رد مشتری", convert: "تبدیل به سفارش",
};
