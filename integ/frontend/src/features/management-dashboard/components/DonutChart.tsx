import { useState } from "react";
import { formatNumber } from "../lib/format";

export interface DonutItem {
  label: string;
  value: number;
  color: string;
}

const R = 58;
const C = 2 * Math.PI * R;

export function DonutChart({ items, centerLabel }: { items: DonutItem[]; centerLabel: string }) {
  const [active, setActive] = useState<number | null>(null);
  const total = items.reduce((s, i) => s + i.value, 0);
  let offset = 0;
  const shown = active === null ? total : items[active].value;

  return (
    <div className="donut">
      <svg viewBox="0 0 160 160" width={160} height={160} role="img" aria-label="نمودار دایره‌ای" style={{ direction: "ltr" }}>
        <g transform="rotate(-90 80 80)">
          {items.map((it, i) => {
            const len = total > 0 ? (it.value / total) * C : 0;
            const seg = (
              <circle
                key={it.label}
                cx={80}
                cy={80}
                r={R}
                fill="none"
                style={{ stroke: it.color }}
                strokeWidth={active === i ? 26 : 22}
                strokeDasharray={`${len} ${C - len}`}
                strokeDashoffset={-offset}
                opacity={active === null || active === i ? 1 : 0.4}
                onMouseEnter={() => setActive(i)}
                onMouseLeave={() => setActive(null)}
              />
            );
            offset += len;
            return seg;
          })}
        </g>
        <text x={80} y={80} textAnchor="middle" className="donut-value">{formatNumber(shown)}</text>
        <text x={80} y={100} textAnchor="middle" className="axis-text">{active === null ? centerLabel : items[active].label}</text>
      </svg>
      <ul className="legend">
        {items.map((it, i) => (
          <li key={it.label} onMouseEnter={() => setActive(i)} onMouseLeave={() => setActive(null)} className={active === i ? "on" : ""}>
            <span className="dot" style={{ background: it.color }} />
            {it.label}
            <b>{formatNumber(it.value)}</b>
          </li>
        ))}
      </ul>
    </div>
  );
}
