import { Icon, type IconName } from "./Icon";
import { formatNumber } from "../lib/format";

interface Props {
  title: string;
  value: string;
  icon: IconName;
  color: string; // مثل var(--c-sales)
  /** درصد تغییر نسبت به دورهٔ قبل؛ null = نمایش داده نشود */
  delta: number | null;
  /** برای هزینه، افزایش بد است */
  invertDelta?: boolean;
  hint: string;
  spark: number[];
}

function Sparkline({ values, color }: { values: number[]; color: string }) {
  const w = 120;
  const h = 36;
  if (values.length < 2) return null;
  const min = Math.min(...values);
  const max = Math.max(...values);
  const span = max - min || 1;
  // سمت راست = قدیمی‌ترین (RTL)
  const pts = values.map((v, i) => {
    const x = w - (i / (values.length - 1)) * w;
    const y = h - 4 - ((v - min) / span) * (h - 8);
    return `${x.toFixed(1)},${y.toFixed(1)}`;
  });
  return (
    <svg className="spark" viewBox={`0 0 ${w} ${h}`} preserveAspectRatio="none" aria-hidden="true" style={{ direction: "ltr" }}>
      <polyline points={pts.join(" ")} fill="none" style={{ stroke: color }} strokeWidth={2} strokeLinejoin="round" strokeLinecap="round" />
    </svg>
  );
}

export function KpiCard({ title, value, icon, color, delta, invertDelta, hint, spark }: Props) {
  const good = delta === null ? true : invertDelta ? delta <= 0 : delta >= 0;
  return (
    <div className="card kpi">
      <div className="kpi-head">
        <span className="kpi-icon" style={{ color }}>
          <Icon name={icon} />
        </span>
        <span className="muted">{title}</span>
      </div>
      <b className="kpi-value">{value}</b>
      <div className="kpi-foot">
        {delta !== null && (
          <span className={`delta ${good ? "good" : "bad"}`}>
            <Icon name={delta >= 0 ? "up" : "down"} size={14} />
            {formatNumber(Math.abs(delta), 1)}٪
          </span>
        )}
        <span className="muted kpi-hint">{hint}</span>
      </div>
      <Sparkline values={spark} color={color} />
    </div>
  );
}
