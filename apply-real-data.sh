#!/usr/bin/env bash
# اتصال داشبورد مدیریتی به داده‌های واقعی — از ریشهٔ پروژهٔ manwear اجرا کنید:  bash apply-real-data.sh
set -e
D=frontend/src/features/management-dashboard
[ -d "$D/pages" ] && [ -f frontend/src/api/client.ts ] || { echo "اسکریپت را در ریشهٔ پروژهٔ manwear اجرا کنید (پوشهٔ $D پیدا نشد)."; exit 1; }
B=../mdash-before-realdata
mkdir -p "$B"
for f in types.ts lib/labels.ts hooks/useAsync.ts data/api.ts pages/DashboardPage.tsx; do
  [ -f "$D/$f" ] && { mkdir -p "$B/$(dirname "$f")"; cp "$D/$f" "$B/$f"; }
done
mkdir -p "$D/hooks" "$D/data" "$D/pages" "$D/lib"

cat > "$D/types.ts" <<'MDASH_EOF'
export type Period = "daily" | "monthly" | "yearly";

export interface SeriesPoint {
  label: string;
  sales: number; // ریال
  costs: number; // ریال
  orders: number;
}

export type OrderStatus =
  | "draft" | "pending_approval" | "approved" | "materials_check" | "waiting_purchase"
  | "materials_allocated" | "in_production" | "qc" | "rework" | "ready" | "delivered"
  | "closed" | "cancelled";

export interface OrderRow {
  id: number;
  customer: string;
  status: OrderStatus;
  dueDate: string; // شمسی، مثل ۱۴۰۵/۰۹/۲۰
  total: number; // ریال
  items: number;
}

export interface MaterialRow {
  id: number;
  name: string;
  unit: string;
  stock: number;
  reserved: number;
  min: number;
}

export type NotificationLevel = "danger" | "warning" | "info" | "success";

export interface AppNotification {
  id: number;
  level: NotificationLevel;
  title: string;
  body: string;
  time: string;
  read: boolean;
}

export type PageId = "dashboard" | "orders" | "inventory" | "notifications";
MDASH_EOF

cat > "$D/lib/labels.ts" <<'MDASH_EOF'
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
MDASH_EOF

cat > "$D/hooks/useAsync.ts" <<'MDASH_EOF'
import { useCallback, useEffect, useState } from "react";
import { errorMessage } from "../../../api/client";

export interface AsyncState<T> {
  data: T | null;
  error: string | null;
  loading: boolean;
  reload: () => void;
}

/** اجرای یک درخواست async و نگهداری نتیجه/خطا؛ با تغییر deps دوباره بارگذاری می‌شود. */
export function useAsync<T>(fn: () => Promise<T>, deps: readonly unknown[]): AsyncState<T> {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [tick, setTick] = useState(0);

  useEffect(() => {
    let stale = false;
    setLoading(true);
    setData(null);
    fn()
      .then((d) => {
        if (stale) return;
        setData(d);
        setError(null);
      })
      .catch((e) => !stale && setError(errorMessage(e)))
      .finally(() => !stale && setLoading(false));
    return () => {
      stale = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, tick]);

  const reload = useCallback(() => setTick((t) => t + 1), []);
  return { data, error, loading, reload };
}
MDASH_EOF

cat > "$D/data/api.ts" <<'MDASH_EOF'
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
MDASH_EOF

cat > "$D/pages/DashboardPage.tsx" <<'MDASH_EOF'
import { useMemo, useState, type ReactNode } from "react";
import { Badge } from "../components/Badge";
import { BarChart } from "../components/BarChart";
import { DonutChart, type DonutItem } from "../components/DonutChart";
import { KpiCard } from "../components/KpiCard";
import { LineChart, type ChartSeries } from "../components/LineChart";
import { OrdersTable } from "../components/OrdersTable";
import { fetchOrders, fetchSeries, fetchStock } from "../data/api";
import { useAsync, type AsyncState } from "../hooks/useAsync";
import { formatCompact, formatNumber, formatPercent, toFaDigits } from "../lib/format";
import { PERIOD_LABELS } from "../lib/labels";
import type { OrderStatus, PageId, Period } from "../types";

const WINDOW: Record<Period, number> = { daily: 7, monthly: 3, yearly: 1 };
const WINDOW_LABEL: Record<Period, string> = { daily: "۷ روز اخیر", monthly: "۳ ماه اخیر", yearly: "سال جاری" };
const PREV_LABEL: Record<Period, string> = { daily: "نسبت به ۷ روز قبل", monthly: "نسبت به ۳ ماه قبل", yearly: "نسبت به سال قبل" };

const SALES = "var(--c-sales)";
const COSTS = "var(--c-costs)";
const PROFIT = "var(--c-profit)";
const ORDERS_COLOR = "var(--c-orders)";

const sum = (a: number[]) => a.reduce((s, v) => s + v, 0);
const pctChange = (cur: number, prev: number) => (prev > 0 ? ((cur - prev) / prev) * 100 : null);

const STATUS_GROUPS: { label: string; color: string; statuses: OrderStatus[] }[] = [
  { label: "در انتظار", color: "var(--c-sales)", statuses: ["draft", "pending_approval", "approved", "materials_check", "waiting_purchase", "materials_allocated"] },
  { label: "در تولید", color: "var(--c-costs)", statuses: ["in_production", "qc", "rework"] },
  { label: "آماده/تحویل‌شده", color: "var(--c-profit)", statuses: ["ready", "delivered"] },
  { label: "بسته/لغو", color: "var(--c-muted)", statuses: ["closed", "cancelled"] },
];

/** نمایش حالت بارگذاری/خطا برای هر بخش؛ هر بخش مستقل از بقیه است */
function Async<T>({ state, children }: { state: AsyncState<T>; children: (data: T) => ReactNode }) {
  if (state.error) {
    return (
      <div className="form-error" role="alert">
        {state.error}{" "}
        <button type="button" className="link-btn" onClick={state.reload}>تلاش دوباره</button>
      </div>
    );
  }
  if (state.data === null) return <div className="table-empty" role="status">در حال بارگذاری…</div>;
  return <>{children(state.data)}</>;
}

export function DashboardPage({ onNavigate }: { onNavigate: (p: PageId) => void }) {
  const [period, setPeriod] = useState<Period>("daily");
  const [hidden, setHidden] = useState<Set<string>>(new Set());

  const series = useAsync(() => fetchSeries(period), [period]);
  const orders = useAsync(fetchOrders, []);
  const stock = useAsync(fetchStock, []);

  const points = series.data?.points;
  const stats = useMemo(() => {
    const pts = points ?? [];
    const w = WINDOW[period];
    const sales = pts.map((p) => p.sales);
    const costs = pts.map((p) => p.costs);
    const profit = pts.map((p) => p.sales - p.costs);
    const ord = pts.map((p) => p.orders);
    const cur = (a: number[]) => sum(a.slice(-w));
    const prev = (a: number[]) => sum(a.slice(-2 * w, -w));
    return {
      labels: pts.map((p) => p.label),
      sales, costs, profit, orders: ord,
      totals: { sales: cur(sales), costs: cur(costs), profit: cur(profit), orders: cur(ord) },
      deltas: {
        sales: pctChange(cur(sales), prev(sales)),
        costs: pctChange(cur(costs), prev(costs)),
        profit: pctChange(cur(profit), prev(profit)),
        orders: pctChange(cur(ord), prev(ord)),
      },
    };
  }, [points, period]);

  const margin = stats.totals.sales > 0 ? (stats.totals.profit / stats.totals.sales) * 100 : 0;

  const lines: ChartSeries[] = [
    { key: "sales", label: "فروش", color: SALES, values: stats.sales },
    { key: "costs", label: "هزینه", color: COSTS, values: stats.costs },
    { key: "profit", label: "سود", color: PROFIT, values: stats.profit },
  ];
  const visible = lines.filter((s) => !hidden.has(s.key));

  const toggle = (key: string) =>
    setHidden((h) => {
      const next = new Set(h);
      if (next.has(key)) next.delete(key);
      else if (lines.length - next.size > 1) next.add(key); // دست‌کم یک سری باید نمایش داده شود
      return next;
    });

  const donutFor = (counts: Record<OrderStatus, number>): DonutItem[] =>
    STATUS_GROUPS.map((g) => ({ label: g.label, color: g.color, value: g.statuses.reduce((s, k) => s + (counts[k] ?? 0), 0) }));

  return (
    <>
      <div className="page-head">
        <div>
          <h2 className="page-title">نمای کلی کسب‌وکار</h2>
          <span className="muted">بر اساس سفارش‌های تحویل‌شده؛ KPIها برای {WINDOW_LABEL[period]} محاسبه می‌شوند.</span>
        </div>
        <div className="tabs" role="tablist" aria-label="بازهٔ زمانی">
          {(Object.keys(PERIOD_LABELS) as Period[]).map((p) => (
            <button key={p} type="button" role="tab" aria-selected={period === p} className={`tab ${period === p ? "on" : ""}`} onClick={() => setPeriod(p)}>
              {PERIOD_LABELS[p]}
            </button>
          ))}
        </div>
      </div>

      <Async state={series}>
        {(s) => (
          <>
            {s.uncosted > 0 && (
              <div className="preview-box" role="status">
                برای {toFaDigits(s.uncosted)} سفارش تحویل‌شده بهای ثابت‌شده پیدا نشد؛ هزینهٔ آن‌ها صفر حساب شده است.
              </div>
            )}
            {s.warned > 0 && (
              <div className="preview-box" role="status">
                برای {toFaDigits(s.warned)} سفارش، نرخ دستمزد یا سربار کامل تعریف نشده بود؛ هزینهٔ آن‌ها کمتر از واقعیت است.
              </div>
            )}
            <div className="grid-kpi">
              <KpiCard title="فروش" icon="sales" color={SALES} value={`${formatCompact(stats.totals.sales)} ریال`} delta={stats.deltas.sales} hint={PREV_LABEL[period]} spark={stats.sales} />
              <KpiCard title="هزینه" icon="cost" color={COSTS} value={`${formatCompact(stats.totals.costs)} ریال`} delta={stats.deltas.costs} invertDelta hint={PREV_LABEL[period]} spark={stats.costs} />
              <KpiCard title="سود" icon="profit" color={PROFIT} value={`${formatCompact(stats.totals.profit)} ریال`} delta={stats.deltas.profit} hint={`حاشیهٔ سود ${formatPercent(margin)}`} spark={stats.profit} />
              <KpiCard title="سفارش‌ها" icon="orders" color={ORDERS_COLOR} value={formatNumber(stats.totals.orders)} delta={stats.deltas.orders} hint={PREV_LABEL[period]} spark={stats.orders} />
              <KpiCard
                title="انبار" icon="inventory" color="var(--danger)"
                value={stock.data ? `${toFaDigits(stock.data.lowCount)} از ${toFaDigits(stock.data.total)}` : "—"} delta={null}
                hint="ماده زیر حداقل موجودی" spark={stock.data ? stock.data.low.map((m) => m.stock / m.min) : []}
              />
            </div>
          </>
        )}
      </Async>

      <div className="grid-2">
        <section className="card" aria-labelledby="trend-h">
          <div className="card-head">
            <h3 id="trend-h">روند فروش، هزینه و سود ({PERIOD_LABELS[period]})</h3>
            <div className="legend-toggle">
              {lines.map((s) => (
                <button key={s.key} type="button" className={`chip ${hidden.has(s.key) ? "off" : ""}`} aria-pressed={!hidden.has(s.key)} onClick={() => toggle(s.key)}>
                  <span className="dot" style={{ background: s.color }} />
                  {s.label}
                </button>
              ))}
            </div>
          </div>
          <Async state={series}>
            {() => <LineChart labels={stats.labels} series={visible} formatValue={(n) => `${formatCompact(n)} ریال`} formatAxis={formatCompact} />}
          </Async>
        </section>

        <section className="card" aria-labelledby="status-h">
          <div className="card-head"><h3 id="status-h">وضعیت سفارش‌ها</h3></div>
          <Async state={orders}>{(o) => <DonutChart items={donutFor(o.counts)} centerLabel="سفارش" />}</Async>
        </section>
      </div>

      <div className="grid-2 even">
        <section className="card" aria-labelledby="orders-h">
          <div className="card-head"><h3 id="orders-h">سفارش‌های تحویل‌شده ({PERIOD_LABELS[period]})</h3></div>
          <Async state={series}>
            {() => <BarChart labels={stats.labels} values={stats.orders} color={ORDERS_COLOR} seriesLabel="سفارش" formatValue={(n) => formatNumber(n)} />}
          </Async>
        </section>

        <section className="card" aria-labelledby="low-h">
          <div className="card-head">
            <h3 id="low-h">هشدار موجودی</h3>
            <button type="button" className="link-btn" onClick={() => onNavigate("inventory")}>مشاهدهٔ انبار</button>
          </div>
          <Async state={stock}>
            {(st) =>
              st.low.length === 0 ? (
                <div className="table-empty">همهٔ مواد بالای حداقل موجودی هستند.</div>
              ) : (
                <>
                  <ul className="low-list">
                    {st.low.map((m) => (
                      <li key={m.id}>
                        <div className="low-row">
                          <span>{m.name}</span>
                          <Badge tone={m.stock < m.min / 2 ? "off" : "warn"}>{formatNumber(m.stock)} از {formatNumber(m.min)} {m.unit}</Badge>
                        </div>
                        <div className="bar"><span style={{ width: `${Math.min(100, (m.stock / m.min) * 100)}%` }} /></div>
                      </li>
                    ))}
                  </ul>
                  {st.lowCount > st.low.length && <p className="muted">و {toFaDigits(st.lowCount - st.low.length)} مورد دیگر</p>}
                </>
              )
            }
          </Async>
        </section>
      </div>

      <section className="card" aria-labelledby="recent-h">
        <div className="card-head">
          <h3 id="recent-h">آخرین سفارش‌ها</h3>
          <button type="button" className="link-btn" onClick={() => onNavigate("orders")}>همهٔ سفارش‌ها</button>
        </div>
        <Async state={orders}>{(o) => <OrdersTable rows={o.recent} pageSize={5} searchable={false} />}</Async>
      </section>
    </>
  );
}
MDASH_EOF

echo "انجام شد. نسخهٔ قبلی فایل‌ها در $B ذخیره شد."
echo "حالا: cd frontend && npm run build"
