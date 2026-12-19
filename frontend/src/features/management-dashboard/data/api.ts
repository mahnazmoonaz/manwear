import { api } from "../../../api/client";
import type { CostRow, OrderRow as ApiOrder, Page, SalesReport, StockRow } from "../../../api/types";
import { JALALI_MONTHS, formatJalaliNumeric, isoToJalali, jalaliMonthLength, jalaliToIso, todayJalali } from "../../../lib/jalali";
import { toFaDigits } from "../lib/format";
import { ORDER_STATUS_LABELS } from "../lib/labels";
import type { MaterialRow, OrderRow, OrderStatus, Period, SeriesPoint } from "../types";

// ---------- بازه‌ها ----------

interface Bucket { label: string; from: string; to: string }
interface Plan { buckets: Bucket[]; chunks: { from: string; to: string }[] }

const pad = (n: number) => String(n).padStart(2, "0");
const isoOf = (d: Date) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;

/** روزانه: ۳۰ روز اخیر | ماهانه: ۱۲ ماه شمسی اخیر | سالانه: ۶ سال شمسی اخیر (هر درخواست حداکثر ۳۶۶ روز) */
function planFor(period: Period): Plan {
  if (period === "daily") {
    const now = new Date();
    const buckets: Bucket[] = [];
    for (let i = 29; i >= 0; i--) {
      const iso = isoOf(new Date(now.getFullYear(), now.getMonth(), now.getDate() - i));
      const j = isoToJalali(iso);
      buckets.push({ label: j ? `${toFaDigits(j.jd)} ${JALALI_MONTHS[j.jm - 1]}` : iso, from: iso, to: iso });
    }
    return { buckets, chunks: [{ from: buckets[0].from, to: buckets[29].to }] };
  }
  const t = todayJalali();
  const buckets: Bucket[] = [];
  if (period === "monthly") {
    for (let i = 11; i >= 0; i--) {
      const idx = t.jy * 12 + (t.jm - 1) - i;
      const jy = Math.floor(idx / 12);
      const jm = (idx % 12) + 1;
      buckets.push({
        label: i === 11 || jm === 1 ? `${JALALI_MONTHS[jm - 1]} ${toFaDigits(jy)}` : JALALI_MONTHS[jm - 1],
        from: jalaliToIso({ jy, jm, jd: 1 }),
        to: jalaliToIso({ jy, jm, jd: jalaliMonthLength(jy, jm) }),
      });
    }
    return { buckets, chunks: [{ from: buckets[0].from, to: buckets[11].to }] };
  }
  for (let i = 5; i >= 0; i--) {
    const jy = t.jy - i;
    buckets.push({ label: toFaDigits(jy), from: jalaliToIso({ jy, jm: 1, jd: 1 }), to: jalaliToIso({ jy, jm: 12, jd: jalaliMonthLength(jy, 12) }) });
  }
  return { buckets, chunks: buckets.map((b) => ({ from: b.from, to: b.to })) };
}

// ---------- بهای تمام‌شدهٔ سفارش‌ها (کش کوتاه‌مدت) ----------

interface CostInfo { total: number; warn: boolean }
let costCache: { at: number; map: Map<number, CostInfo> } | null = null;

async function loadCosts(): Promise<Map<number, CostInfo>> {
  if (costCache && Date.now() - costCache.at < 60_000) return costCache.map;
  const map = new Map<number, CostInfo>();
  let offset = 0;
  for (let guard = 0; guard < 50; guard++) {
    const page = await api<Page<CostRow>>("/costing/orders", { query: { limit: 200, offset } });
    for (const c of page.items) map.set(c.order_id, { total: c.total_cost, warn: c.has_warnings });
    offset += page.items.length;
    if (page.items.length === 0 || offset >= page.total) break;
  }
  costCache = { at: Date.now(), map };
  return map;
}

// ---------- فروش و هزینه ----------

export interface SeriesResult {
  points: SeriesPoint[];
  /** سفارش تحویل‌شده‌ای که بهای ثابت‌شده نداشت (هزینه‌اش صفر حساب شده) */
  uncosted: number;
  /** سفارش‌هایی که نرخ دستمزد/سربارشان کامل نبود (هزینه کمتر از واقعیت) */
  warned: number;
}

/** فروش = گزارش فروش (سفارش‌های تحویل‌شده)، هزینه = بهای ثابت‌شدهٔ همان سفارش‌ها، سود = فروش − هزینه */
export async function fetchSeries(period: Period): Promise<SeriesResult> {
  const plan = planFor(period);
  const [costs, reports] = await Promise.all([
    loadCosts(),
    Promise.all(plan.chunks.map((c) => api<SalesReport>("/reports/sales", { query: { from: c.from, to: c.to } }))),
  ]);
  const points: SeriesPoint[] = plan.buckets.map((b) => ({ label: b.label, sales: 0, costs: 0, orders: 0 }));
  let uncosted = 0;
  let warned = 0;
  for (const report of reports) {
    for (const row of report.rows) {
      const i = plan.buckets.findIndex((b) => row.delivered_date >= b.from && row.delivered_date <= b.to);
      if (i < 0) continue;
      points[i].sales += row.amount;
      points[i].orders += 1;
      const cost = costs.get(row.order_id);
      if (!cost) uncosted += 1;
      else {
        points[i].costs += cost.total;
        if (cost.warn) warned += 1;
      }
    }
  }
  return { points, uncosted, warned };
}

// ---------- سفارش‌ها ----------

const jalaliText = (iso: string | null): string => {
  const j = iso ? isoToJalali(iso) : null;
  return j ? toFaDigits(formatJalaliNumeric(j)) : "—";
};

const toOrderRow = (o: ApiOrder): OrderRow => ({
  id: o.id,
  customer: o.customer_name,
  status: o.status as OrderStatus,
  dueDate: jalaliText(o.due_date),
  total: o.total_price,
  items: o.items_count,
});

export interface OrdersResult {
  recent: OrderRow[];
  counts: Record<OrderStatus, number>;
}

export async function fetchOrders(): Promise<OrdersResult> {
  const statuses = Object.keys(ORDER_STATUS_LABELS) as OrderStatus[];
  const [recent, counts] = await Promise.all([
    api<Page<ApiOrder>>("/orders", { query: { limit: 5 } }),
    Promise.all(
      statuses.map(async (s) => [s, (await api<Page<ApiOrder>>("/orders", { query: { status: s, limit: 1 } })).total] as const),
    ),
  ]);
  return { recent: recent.items.map(toOrderRow), counts: Object.fromEntries(counts) as Record<OrderStatus, number> };
}

// ---------- انبار ----------

const toMaterial = (s: StockRow): MaterialRow => ({
  id: s.material_id,
  name: s.name,
  unit: s.unit,
  stock: s.stock,
  reserved: s.reserved,
  min: s.min_stock,
});

export interface StockResult {
  low: MaterialRow[];
  lowCount: number;
  total: number;
}

export async function fetchStock(): Promise<StockResult> {
  const [low, all] = await Promise.all([
    api<Page<StockRow>>("/stock", { query: { below_min: true, is_active: true, limit: 50 } }),
    api<Page<StockRow>>("/stock", { query: { is_active: true, limit: 1 } }),
  ]);
  return { low: low.items.map(toMaterial), lowCount: low.total, total: all.total };
}
