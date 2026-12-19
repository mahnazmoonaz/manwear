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
