import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, errorMessage } from "../api/client";
import type { DashboardData } from "../api/types";
import { AiSummaryCard } from "../components/AiSummaryCard";
import { toFaDigits } from "../i18n/digits";
import { formatNumber, formatRial } from "../i18n/format";

const LEVEL_CLASS: Record<string, string> = { danger: "off", warning: "warn", info: "" };

export function DashboardPage() {
  const [data, setData] = useState<DashboardData | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    api<DashboardData>("/dashboard")
      .then(setData)
      .catch((e) => setError(errorMessage(e)));
  }, []);

  if (error) return <div className="form-error" role="alert">{error}</div>;
  if (!data) return <div role="status">در حال بارگذاری…</div>;
  const c = data.cards;

  const cards: { label: string; value: string; to?: string }[] = [
    { label: "سفارش‌های باز", value: formatNumber(c.open_orders), to: "/orders" },
    { label: "در حال تولید", value: formatNumber(c.in_production), to: "/production" },
  ];
  if (c.low_stock !== null) cards.push({ label: "موجودی کم", value: formatNumber(c.low_stock), to: "/inventory" });
  if (c.month_sales !== null) {
    cards.push({ label: `فروش ${toFaDigits(data.month.label)}`, value: formatRial(c.month_sales), to: "/reports" });
    cards.push({ label: `سفارش‌های تحویل‌شدهٔ ${toFaDigits(data.month.label)}`, value: formatNumber(c.month_orders) });
  }

  return (
    <>
      <div className="page-head"><h1 className="page-title">داشبورد</h1></div>
      <div className="summary-row" style={{ marginBottom: 24 }}>
        {cards.map((card) => (
          <div className="card" key={card.label}>
            <span className="muted">{card.label}</span>
            <b>{card.to ? <Link className="link" to={card.to}>{card.value}</Link> : card.value}</b>
          </div>
        ))}
      </div>

      <AiSummaryCard />

      <section aria-labelledby="alerts-h">
        <h2 id="alerts-h">هشدارها</h2>
        {data.alerts.length === 0 ? (
          <div className="card" role="status">هشداری وجود ندارد.</div>
        ) : (
          <div className="step-grid">
            {data.alerts.map((a) => (
              <div className="stage-card" key={a.code}>
                <h3>{a.title}<span className={`badge ${LEVEL_CLASS[a.level]}`}>{toFaDigits(a.count)}</span></h3>
                <ul style={{ margin: 0, paddingInlineStart: 18 }}>
                  {a.items.map((item) => (
                    <li key={item.label}><Link className="link" to={item.path}>{item.label}</Link></li>
                  ))}
                </ul>
                {a.count > a.items.length && <span className="muted">و {toFaDigits(a.count - a.items.length)} مورد دیگر</span>}
              </div>
            ))}
          </div>
        )}
      </section>
    </>
  );
}
