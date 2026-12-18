import type { AppNotification, MaterialRow, OrderRow, Period, SeriesPoint } from "../types";
import { toFaDigits } from "../lib/format";

/** تولید‌کنندهٔ عدد تصادفی با seed ثابت تا داده‌ها در هر بار اجرا یکسان باشند */
function mulberry32(seed: number) {
  let a = seed;
  return () => {
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

const round = (n: number, step: number) => Math.round(n / step) * step;
export const JALALI_MONTHS = ["فروردین", "اردیبهشت", "خرداد", "تیر", "مرداد", "شهریور", "مهر", "آبان", "آذر", "دی", "بهمن", "اسفند"];

function build(labels: string[], baseSales: (i: number) => number, seed: number, orderValue: number): SeriesPoint[] {
  const rnd = mulberry32(seed);
  return labels.map((label, i) => {
    const sales = round(baseSales(i) * (0.86 + rnd() * 0.28), 100_000);
    const costs = round(sales * (0.6 + rnd() * 0.12), 100_000);
    const orders = Math.max(1, Math.round(sales / orderValue + rnd() * 2));
    return { label, sales, costs, orders };
  });
}

// ۳۰ روز آذر ۱۴۰۵؛ جمعه‌ها فروش کمتر است
const DAILY = build(
  Array.from({ length: 30 }, (_, i) => `${toFaDigits(i + 1)} آذر`),
  (i) => (i % 7 === 6 ? 45_000_000 : 150_000_000) * (1 + i / 90),
  11,
  38_000_000,
);

// ۱۲ ماه ۱۴۰۵ با الگوی فصلی (اوج در اسفند و آبان)
const SEASON = [1.0, 0.95, 0.9, 0.85, 0.92, 1.02, 1.15, 1.25, 1.3, 1.1, 1.05, 1.4];
const MONTHLY = build(JALALI_MONTHS, (i) => 3_900_000_000 * SEASON[i], 23, 41_000_000);

const YEAR_BASE = [18_500_000_000, 24_000_000_000, 29_500_000_000, 37_000_000_000, 45_500_000_000, 52_000_000_000];
const YEARLY = build(
  ["۱۴۰۰", "۱۴۰۱", "۱۴۰۲", "۱۴۰۳", "۱۴۰۴", "۱۴۰۵"],
  (i) => YEAR_BASE[i],
  37,
  44_000_000,
);

export const SERIES: Record<Period, SeriesPoint[]> = { daily: DAILY, monthly: MONTHLY, yearly: YEARLY };

export const ORDERS: OrderRow[] = [
  { id: 1042, customer: "مهناز سرحدی", status: "in_production", dueDate: "۱۴۰۵/۰۹/۲۸", total: 624_000_000, items: 3 },
  { id: 1041, customer: "علی رضایی", status: "ready", dueDate: "۱۴۰۵/۰۹/۲۴", total: 186_000_000, items: 2 },
  { id: 1040, customer: "فروشگاه پوشاک آرین", status: "waiting_purchase", dueDate: "۱۴۰۵/۱۰/۰۵", total: 912_500_000, items: 5 },
  { id: 1039, customer: "امید کیانی", status: "delivered", dueDate: "۱۴۰۵/۰۹/۱۵", total: 74_000_000, items: 1 },
  { id: 1038, customer: "بوتیک نگین", status: "qc", dueDate: "۱۴۰۵/۰۹/۲۲", total: 338_000_000, items: 4 },
  { id: 1037, customer: "رضا محمدی", status: "approved", dueDate: "۱۴۰۵/۱۰/۱۲", total: 129_000_000, items: 2 },
  { id: 1036, customer: "پوشاک ایران‌مد", status: "pending_approval", dueDate: "۱۴۰۵/۱۰/۱۸", total: 1_240_000_000, items: 7 },
  { id: 1035, customer: "سمیرا فتحی", status: "closed", dueDate: "۱۴۰۵/۰۹/۰۸", total: 96_000_000, items: 1 },
  { id: 1034, customer: "حسین کاظمی", status: "materials_allocated", dueDate: "۱۴۰۵/۰۹/۳۰", total: 255_000_000, items: 3 },
  { id: 1033, customer: "فروشگاه زرین", status: "cancelled", dueDate: "۱۴۰۵/۰۹/۱۰", total: 58_000_000, items: 1 },
  { id: 1032, customer: "نیلوفر صادقی", status: "delivered", dueDate: "۱۴۰۵/۰۹/۱۲", total: 142_000_000, items: 2 },
  { id: 1031, customer: "کیان مرادی", status: "in_production", dueDate: "۱۴۰۵/۱۰/۰۲", total: 470_000_000, items: 4 },
  { id: 1030, customer: "بوتیک رز", status: "closed", dueDate: "۱۴۰۵/۰۹/۰۳", total: 211_000_000, items: 3 },
  { id: 1029, customer: "مهدی نوری", status: "ready", dueDate: "۱۴۰۵/۰۹/۲۶", total: 168_000_000, items: 2 },
];

export const MATERIALS: MaterialRow[] = [
  { id: 1, name: "پارچه پشمی", unit: "متر", stock: 420, reserved: 150, min: 300 },
  { id: 2, name: "پارچه کتان", unit: "متر", stock: 610, reserved: 90, min: 250 },
  { id: 3, name: "آستر", unit: "متر", stock: 85, reserved: 40, min: 200 },
  { id: 4, name: "دکمه", unit: "عدد", stock: 3200, reserved: 840, min: 2000 },
  { id: 5, name: "زیپ", unit: "عدد", stock: 150, reserved: 60, min: 300 },
  { id: 6, name: "نخ دوخت", unit: "حلقه", stock: 60, reserved: 20, min: 80 },
  { id: 7, name: "پد شانه", unit: "جفت", stock: 480, reserved: 120, min: 150 },
  { id: 8, name: "برچسب برند", unit: "عدد", stock: 5400, reserved: 700, min: 1500 },
  { id: 9, name: "کاور لباس", unit: "عدد", stock: 920, reserved: 200, min: 400 },
];

export const INITIAL_NOTIFICATIONS: AppNotification[] = [
  { id: 1, level: "danger", title: "سفارش دارای تأخیر", body: "سفارش ۱۰۳۶ از موعد تحویل عقب است.", time: "۱۰ دقیقه پیش", read: false },
  { id: 2, level: "warning", title: "موجودی کمتر از حداقل", body: "آستر، زیپ و نخ دوخت زیر حداقل موجودی هستند.", time: "۱ ساعت پیش", read: false },
  { id: 3, level: "info", title: "سفارش منتظر تأیید قیمت", body: "سفارش ۱۰۳۶ برای تأیید قیمت منتظر مدیر است.", time: "۳ ساعت پیش", read: false },
  { id: 4, level: "success", title: "سفارش تحویل شد", body: "سفارش ۱۰۳۹ تحویل و تسویه شد.", time: "دیروز", read: true },
  { id: 5, level: "warning", title: "کنترل کیفیت ردشده", body: "تولید سفارش ۱۰۳۸ منتظر تصمیم مدیر است.", time: "دیروز", read: true },
];

/** اعلان‌های شبیه‌سازی‌شده که به‌صورت دوره‌ای وارد می‌شوند */
export const INCOMING_POOL: Omit<AppNotification, "id" | "read" | "time">[] = [
  { level: "info", title: "رسید کالا", body: "۱۲۰ متر پارچه پشمی از «پارچه‌فروشی نور» دریافت شد." },
  { level: "success", title: "پرداخت ثبت شد", body: "دریافت ۱۸۰ میلیون ریال برای سفارش ۱۰۴۱ ثبت شد." },
  { level: "warning", title: "هشدار مصرف", body: "نرخ ضایعات مرحلهٔ دوخت از ۸٪ گذشته است." },
  { level: "danger", title: "موجودی بحرانی", body: "زیپ به کمتر از ۵۰٪ حداقل موجودی رسید." },
];
