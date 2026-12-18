import { useState, type PointerEvent } from "react";
import { useElementWidth } from "../hooks/useElementWidth";
import { niceScale } from "../lib/scale";

export interface ChartSeries {
  key: string;
  label: string;
  color: string;
  values: number[];
}

interface Props {
  labels: string[];
  series: ChartSeries[];
  height?: number;
  formatValue: (n: number) => string;
  formatAxis?: (n: number) => string;
}

const PAD = { l: 12, r: 72, t: 16, b: 30 };

/** نمودار خطی SVG با تلتیپ؛ قدیمی‌ترین نقطه سمت راست است (RTL) */
export function LineChart({ labels, series, height = 320, formatValue, formatAxis = formatValue }: Props) {
  const [ref, width] = useElementWidth<HTMLDivElement>();
  const [rawHover, setHover] = useState<number | null>(null);
  const n = labels.length;
  const hover = rawHover !== null && rawHover < n ? rawHover : null; // بازه عوض شده باشد، نشانگر قدیمی نادیده گرفته می‌شود
  const innerW = Math.max(width - PAD.l - PAD.r, 10);
  const innerH = height - PAD.t - PAD.b;
  const maxV = Math.max(0, ...series.flatMap((s) => s.values));
  const scale = niceScale(maxV);
  const x = (i: number) => (n > 1 ? PAD.l + ((n - 1 - i) / (n - 1)) * innerW : PAD.l + innerW / 2);
  const y = (v: number) => PAD.t + innerH - (Math.max(v, 0) / scale.max) * innerH;
  const every = Math.max(1, Math.ceil(n / Math.max(1, Math.floor(innerW / 64))));

  const onMove = (e: PointerEvent<SVGSVGElement>) => {
    const rect = e.currentTarget.getBoundingClientRect();
    const t = (e.clientX - rect.left - PAD.l) / innerW;
    setHover(Math.min(n - 1, Math.max(0, Math.round((1 - t) * (n - 1)))));
  };

  const tipLeft = hover === null ? 0 : Math.min(Math.max(x(hover), 90), Math.max(width - 90, 90));

  return (
    <div className="chart" ref={ref} style={{ height }}>
      <svg width={width} height={height} style={{ direction: "ltr", touchAction: "pan-y" }} onPointerMove={onMove} onPointerLeave={() => setHover(null)} role="img" aria-label="نمودار خطی">
        {Array.from({ length: 5 }, (_, k) => {
          const v = scale.step * k;
          return (
            <g key={k}>
              <line x1={PAD.l} x2={PAD.l + innerW} y1={y(v)} y2={y(v)} className="grid-line" />
              <text x={PAD.l + innerW + 8} y={y(v) + 4} className="axis-text">{k === 0 ? "۰" : formatAxis(v)}</text>
            </g>
          );
        })}
        {labels.map((l, i) =>
          i % every === 0 ? (
            <text key={i} x={x(i)} y={height - 8} textAnchor="middle" className="axis-text">{l}</text>
          ) : null,
        )}
        {series.map((s) => {
          const line = s.values.map((v, i) => `${i === 0 ? "M" : "L"}${x(i).toFixed(1)},${y(v).toFixed(1)}`).join(" ");
          const area = `${line} L${x(n - 1).toFixed(1)},${y(0).toFixed(1)} L${x(0).toFixed(1)},${y(0).toFixed(1)} Z`;
          return (
            <g key={s.key}>
              <path d={area} style={{ fill: s.color }} opacity={0.08} />
              <path d={line} fill="none" style={{ stroke: s.color }} strokeWidth={2.4} strokeLinejoin="round" strokeLinecap="round" />
            </g>
          );
        })}
        {hover !== null && (
          <g>
            <line x1={x(hover)} x2={x(hover)} y1={PAD.t} y2={PAD.t + innerH} className="cursor-line" />
            {series.map((s) => (
              <circle key={s.key} cx={x(hover)} cy={y(s.values[hover])} r={5} style={{ fill: s.color }} stroke="var(--surface)" strokeWidth={2} />
            ))}
          </g>
        )}
      </svg>
      {hover !== null && (
        <div className="tooltip" style={{ left: tipLeft }}>
          <strong>{labels[hover]}</strong>
          {series.map((s) => (
            <div key={s.key} className="tip-row">
              <span className="dot" style={{ background: s.color }} />
              {s.label}: <b>{formatValue(s.values[hover])}</b>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
