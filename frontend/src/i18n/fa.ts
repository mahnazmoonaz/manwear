export type Role = "admin" | "manager" | "sales" | "warehouse" | "production" | "quality" | "accountant";

export const ROLE_LABELS: Record<Role, string> = {
  admin: "مدیر سامانه",
  manager: "مدیر",
  sales: "فروش",
  warehouse: "انبار",
  production: "تولید",
  quality: "کنترل کیفیت",
  accountant: "حسابدار",
};

export const HTTP_ERRORS: Record<number, string> = {
  400: "درخواست نامعتبر است.",
  401: "نشست شما منقضی شده است؛ دوباره وارد شوید.",
  403: "شما اجازهٔ انجام این کار را ندارید.",
  404: "مورد درخواستی پیدا نشد.",
  409: "این عملیات با وضعیت فعلی سازگار نیست.",
  422: "اطلاعات واردشده معتبر نیست.",
  429: "تعداد درخواست‌ها زیاد است؛ کمی بعد دوباره تلاش کنید.",
  500: "خطای داخلی سرور؛ لطفاً دوباره تلاش کنید.",
  502: "سرور در دسترس نیست.",
  503: "سرویس موقتاً در دسترس نیست.",
};
export const NETWORK_ERROR = "ارتباط با سرور برقرار نشد؛ اتصال اینترنت را بررسی کنید.";
export const UNKNOWN_ERROR = "خطای نامشخص رخ داد.";
