import { useState, type PointerEvent } from "react";
import { useElementWidth } from "../hooks/useElementWidth";
import { niceScale } from "../lib/scale";

interface Props {
  labels: string[];
  values: number[];
  color: string;
  height?: number;
  seriesLabel: string;
  formatValue: (n: number) => string;
}

const PAD = { l: 12, r: 44, t: 16, b: 30 };

/** نمودار ستونی SVG با تلتیپ (قدیمی‌ترین ستون سمت راست) */
export function BarChart({ labels, values, color, height = 260, seriesLabel, formatValue }: Props) {
  const [ref, width] = useElementWidth<HTMLDivElement>();
  const [rawHover, setHover] = useState<number | null>(null);
  const n = labels.length;
  const hover = rawHover !== null && rawHover < n ? rawHover : null; // بازه عوض شده باشد، نشانگر قدیمی نادیده گرفته می‌شود
  const innerW = Math.max(width - PAD.l - PAD.r, 10);
  const innerH = height - PAD.t - PAD.b;
  const scale = niceScale(Math.max(0, ...values));
  const band = innerW / n;
  const bx = (i: number) => PAD.l + (n - 1 - i) * band;
  const y = (v: number) => PAD.t + innerH - (v / scale.max) * innerH;
  const every = Math.max(1, Math.ceil(n / Math.max(1, Math.floor(innerW / 64))));

  const onMove = (e: PointerEvent<SVGSVGElement>) => {
    const rect = e.currentTarget.getBoundingClientRect();
    const t = (e.clientX - rect.left - PAD.l) / innerW;
    setHover(Math.min(n - 1, Math.max(0, Math.floor((1 - t) * n))));
  };
  const tipLeft = hover === null ? 0 : Math.min(Math.max(bx(hover) + band / 2, 80), Math.max(width - 80, 80));

  return (
    <div className="chart" ref={ref} style={{ height }}>
      <svg width={width} height={height} style={{ direction: "ltr", touchAction: "pan-y" }} onPointerMove={onMove} onPointerLeave={() => setHover(null)} role="img" aria-label="نمودار ستونی">
        {Array.from({ length: 5 }, (_, k) => {
          const v = scale.step * k;
          return (
            <g key={k}>
              <line x1={PAD.l} x2={PAD.l + innerW} y1={y(v)} y2={y(v)} className="grid-line" />
              <text x={PAD.l + innerW + 8} y={y(v) + 4} className="axis-text">{k === 0 ? "۰" : formatValue(v)}</text>
            </g>
          );
        })}
        {values.map((v, i) => (
          <rect
            key={i}
            x={bx(i) + band * 0.18}
            y={y(v)}
            width={Math.max(band * 0.64, 2)}
            height={Math.max(PAD.t + innerH - y(v), 0)}
            rx={3}
            style={{ fill: color }}
            opacity={hover === null || hover === i ? 1 : 0.45}
          />
        ))}
        {labels.map((l, i) =>
          i % every === 0 ? (
            <text key={i} x={bx(i) + band / 2} y={height - 8} textAnchor="middle" className="axis-text">{l}</text>
          ) : null,
        )}
      </svg>
      {hover !== null && (
        <div className="tooltip" style={{ left: tipLeft }}>
          <strong>{labels[hover]}</strong>
          <div className="tip-row">
            <span className="dot" style={{ background: color }} />
            {seriesLabel}: <b>{formatValue(values[hover])}</b>
          </div>
        </div>
      )}
    </div>
  );
}
