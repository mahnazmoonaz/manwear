import { useMemo, useState } from "react";
import { BarChart } from "../components/BarChart";
import { DonutChart, type DonutItem } from "../components/DonutChart";
import { KpiCard } from "../components/KpiCard";
import { LineChart, type ChartSeries } from "../components/LineChart";
import { OrdersTable } from "../components/OrdersTable";
import { Badge } from "../components/Badge";
import { MATERIALS, ORDERS, SERIES } from "../data/sample";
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
  { label: "در انتظار", color: "var(--c-sales)", statuses: ["pending_approval", "approved", "waiting_purchase", "materials_allocated"] },
  { label: "در تولید", color: "var(--c-costs)", statuses: ["in_production", "qc"] },
  { label: "آماده/تحویل‌شده", color: "var(--c-profit)", statuses: ["ready", "delivered"] },
  { label: "بسته/لغو", color: "var(--c-muted)", statuses: ["closed", "cancelled"] },
];

export function DashboardPage({ onNavigate }: { onNavigate: (p: PageId) => void }) {
  const [period, setPeriod] = useState<Period>("daily");
  const [hidden, setHidden] = useState<Set<string>>(new Set());
  const points = SERIES[period];

  const stats = useMemo(() => {
    const w = WINDOW[period];
    const sales = points.map((p) => p.sales);
    const costs = points.map((p) => p.costs);
    const profit = points.map((p) => p.sales - p.costs);
    const orders = points.map((p) => p.orders);
    const cur = (a: number[]) => sum(a.slice(-w));
    const prev = (a: number[]) => sum(a.slice(-2 * w, -w));
    return {
      sales, costs, profit, orders,
      totals: { sales: cur(sales), costs: cur(costs), profit: cur(profit), orders: cur(orders) },
      deltas: {
        sales: pctChange(cur(sales), prev(sales)),
        costs: pctChange(cur(costs), prev(costs)),
        profit: pctChange(cur(profit), prev(profit)),
        orders: pctChange(cur(orders), prev(orders)),
      },
    };
  }, [points, period]);

  const lowStock = MATERIALS.filter((m) => m.stock < m.min);
  const margin = stats.totals.sales > 0 ? (stats.totals.profit / stats.totals.sales) * 100 : 0;

  const series: ChartSeries[] = [
    { key: "sales", label: "فروش", color: SALES, values: stats.sales },
    { key: "costs", label: "هزینه", color: COSTS, values: stats.costs },
    { key: "profit", label: "سود", color: PROFIT, values: stats.profit },
  ];
  const visible = series.filter((s) => !hidden.has(s.key));

  const toggle = (key: string) =>
    setHidden((h) => {
      const next = new Set(h);
      if (next.has(key)) next.delete(key);
      else if (series.length - next.size > 1) next.add(key); // دست‌کم یک سری باید نمایش داده شود
      return next;
    });

  const donut: DonutItem[] = STATUS_GROUPS.map((g) => ({
    label: g.label,
    color: g.color,
    value: ORDERS.filter((o) => g.statuses.includes(o.status)).length,
  }));

  const recent = [...ORDERS].sort((a, b) => b.id - a.id).slice(0, 5);

  return (
    <>
      <div className="page-head">
        <div>
          <h2 className="page-title">نمای کلی کسب‌وکار</h2>
          <span className="muted">KPIها بر اساس {WINDOW_LABEL[period]} محاسبه می‌شوند.</span>
        </div>
        <div className="tabs" role="tablist" aria-label="بازهٔ زمانی">
          {(Object.keys(PERIOD_LABELS) as Period[]).map((p) => (
            <button key={p} type="button" role="tab" aria-selected={period === p} className={`tab ${period === p ? "on" : ""}`} onClick={() => setPeriod(p)}>
              {PERIOD_LABELS[p]}
            </button>
          ))}
        </div>
      </div>

      <div className="grid-kpi">
        <KpiCard title="فروش" icon="sales" color={SALES} value={`${formatCompact(stats.totals.sales)} ریال`} delta={stats.deltas.sales} hint={PREV_LABEL[period]} spark={stats.sales} />
        <KpiCard title="هزینه" icon="cost" color={COSTS} value={`${formatCompact(stats.totals.costs)} ریال`} delta={stats.deltas.costs} invertDelta hint={PREV_LABEL[period]} spark={stats.costs} />
        <KpiCard title="سود" icon="profit" color={PROFIT} value={`${formatCompact(stats.totals.profit)} ریال`} delta={stats.deltas.profit} hint={`حاشیهٔ سود ${formatPercent(margin)}`} spark={stats.profit} />
        <KpiCard title="سفارش‌ها" icon="orders" color={ORDERS_COLOR} value={formatNumber(stats.totals.orders)} delta={stats.deltas.orders} hint={PREV_LABEL[period]} spark={stats.orders} />
        <KpiCard
          title="انبار" icon="inventory" color="var(--danger)"
          value={`${toFaDigits(lowStock.length)} از ${toFaDigits(MATERIALS.length)}`} delta={null}
          hint="ماده زیر حداقل موجودی" spark={MATERIALS.map((m) => m.stock / m.min)}
        />
      </div>

      <div className="grid-2">
        <section className="card" aria-labelledby="trend-h">
          <div className="card-head">
            <h3 id="trend-h">روند فروش، هزینه و سود ({PERIOD_LABELS[period]})</h3>
            <div className="legend-toggle">
              {series.map((s) => (
                <button key={s.key} type="button" className={`chip ${hidden.has(s.key) ? "off" : ""}`} aria-pressed={!hidden.has(s.key)} onClick={() => toggle(s.key)}>
                  <span className="dot" style={{ background: s.color }} />
                  {s.label}
                </button>
              ))}
            </div>
          </div>
          <LineChart labels={points.map((p) => p.label)} series={visible} formatValue={(n) => `${formatCompact(n)} ریال`} formatAxis={formatCompact} />
        </section>

        <section className="card" aria-labelledby="status-h">
          <div className="card-head"><h3 id="status-h">وضعیت سفارش‌ها</h3></div>
          <DonutChart items={donut} centerLabel="سفارش" />
        </section>
      </div>

      <div className="grid-2 even">
        <section className="card" aria-labelledby="orders-h">
          <div className="card-head"><h3 id="orders-h">تعداد سفارش ({PERIOD_LABELS[period]})</h3></div>
          <BarChart labels={points.map((p) => p.label)} values={stats.orders} color={ORDERS_COLOR} seriesLabel="سفارش" formatValue={(n) => formatNumber(n)} />
        </section>

        <section className="card" aria-labelledby="low-h">
          <div className="card-head">
            <h3 id="low-h">هشدار موجودی</h3>
            <button type="button" className="link-btn" onClick={() => onNavigate("inventory")}>مشاهدهٔ انبار</button>
          </div>
          {lowStock.length === 0 ? (
            <div className="table-empty">همهٔ مواد بالای حداقل موجودی هستند.</div>
          ) : (
            <ul className="low-list">
              {lowStock.map((m) => (
                <li key={m.id}>
                  <div className="low-row">
                    <span>{m.name}</span>
                    <Badge tone={m.stock < m.min / 2 ? "off" : "warn"}>{formatNumber(m.stock)} از {formatNumber(m.min)} {m.unit}</Badge>
                  </div>
                  <div className="bar"><span style={{ width: `${Math.min(100, (m.stock / m.min) * 100)}%` }} /></div>
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>

      <section className="card" aria-labelledby="recent-h">
        <div className="card-head">
          <h3 id="recent-h">آخرین سفارش‌ها</h3>
          <button type="button" className="link-btn" onClick={() => onNavigate("orders")}>همهٔ سفارش‌ها</button>
        </div>
        <OrdersTable rows={recent} pageSize={5} searchable={false} />
      </section>
    </>
  );
}
