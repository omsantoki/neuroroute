// Benchmark figures. Identity is carried by shape (filled = NeuroRoute, ring = fixed
// pipeline), never by hue; the board hue is never a data colour. Ink only.
import { useEffect, useRef, useState, type ReactNode } from "react";
import * as fmt from "../lib/format";
import { isNeuroRoute, paretoFront, systemLabel, type Point } from "../lib/metrics";
import type { Metrics } from "../lib/types";

function useWidth<T extends HTMLElement>(): [React.RefObject<T | null>, number] {
  const ref = useRef<T>(null);
  const [width, setWidth] = useState(640);
  useEffect(() => {
    if (!ref.current) return;
    const observer = new ResizeObserver(([entry]) => setWidth(Math.max(280, Math.floor(entry.contentRect.width))));
    observer.observe(ref.current);
    return () => observer.disconnect();
  }, []);
  return [ref, width];
}

function niceStep(span: number, target: number): number {
  const raw = span / target;
  const mag = 10 ** Math.floor(Math.log10(raw));
  const norm = raw / mag;
  return (norm < 1.5 ? 1 : norm < 3 ? 2 : norm < 7 ? 5 : 10) * mag;
}

function linearTicks(lo: number, hi: number, target = 5): number[] {
  const step = niceStep(hi - lo, target);
  const ticks: number[] = [];
  for (let v = Math.ceil(lo / step) * step; v <= hi + 1e-9; v += step) ticks.push(+v.toFixed(10));
  return ticks;
}

function logTicks(lo: number, hi: number): number[] {
  const ticks: number[] = [];
  for (let e = Math.floor(lo); e <= Math.ceil(hi); e++) {
    for (const m of [1, 2, 5]) {
      const v = m * 10 ** e;
      if (Math.log10(v) >= lo && Math.log10(v) <= hi) ticks.push(v);
    }
  }
  return ticks;
}

const TEXT = { fontFamily: "var(--font-display)", fontSize: 12, fill: "var(--ink-2)" } as const;
const LABEL = { fontFamily: "var(--font-display)", fontSize: 12.5, fill: "var(--ink)", fontWeight: 600 } as const;

interface Tip {
  x: number;
  y: number;
  content: ReactNode;
}

function TipBox({ tip, width }: { tip: Tip | null; width: number }) {
  if (!tip) return null;
  return (
    <div className="tip" style={{ left: Math.min(Math.max(0, tip.x - 100), width - 230), top: tip.y + 14 }}>
      {tip.content}
    </div>
  );
}

function Row({ k, v }: { k: string; v: string }) {
  return (
    <div className="tip__row">
      <span>{k}</span>
      <span>{v}</span>
    </div>
  );
}

// -- cost vs accuracy -------------------------------------------------------------------

export function CostAccuracy({ metrics, selected }: { metrics: Metrics; selected: string }) {
  const [ref, width] = useWidth<HTMLDivElement>();
  const [tip, setTip] = useState<Tip | null>(null);
  const height = width < 520 ? 360 : 440;
  const m = { l: 52, r: 20, t: 18, b: 46 };
  const points: Point[] = Object.entries(metrics).map(([name, s]) => ({
    name,
    cost: Math.max(s.overall.avg_cost_usd, 1e-7),
    accuracy: 100 * s.overall.accuracy,
  }));
  if (!points.length) return null;
  const lc = points.map((p) => Math.log10(p.cost));
  const lo = Math.min(...lc);
  const hi = Math.max(...lc);
  const pad = Math.max(0.15, 0.08 * (hi - lo));
  const x0 = lo - pad;
  const x1 = hi + pad;
  const accs = points.map((p) => p.accuracy);
  const y0 = Math.floor(Math.min(...accs) - 1.5);
  const y1 = Math.ceil(Math.max(...accs) + 2.5);
  const sx = (c: number) => m.l + ((Math.log10(c) - x0) / (x1 - x0)) * (width - m.l - m.r);
  const sy = (a: number) => m.t + (1 - (a - y0) / (y1 - y0)) * (height - m.t - m.b);
  const front = paretoFront(points);

  // Greedy label placement: try above, below, right, left; avoid points and placed labels.
  type Box = { x: number; y: number; w: number; h: number };
  const boxes: Box[] = points.map((p) => ({ x: sx(p.cost) - 15, y: sy(p.accuracy) - 10, w: 30, h: 20 }));
  // sample the Pareto line so labels avoid sitting on it
  const before = boxes.length;
  for (let i = 1; i < front.length; i++) {
    const [a, b] = [front[i - 1], front[i]];
    for (let t = 0.1; t < 1; t += 0.1) {
      const x = sx(a.cost) + t * (sx(b.cost) - sx(a.cost));
      const y = sy(a.accuracy) + t * (sy(b.accuracy) - sy(a.accuracy));
      boxes.push({ x: x - 3, y: y - 3, w: 6, h: 6 });
    }
  }
  const lineBoxes = boxes.length - before;
  const hit = (a: Box, b: Box) => a.x < b.x + b.w && b.x < a.x + a.w && a.y < b.y + b.h && b.y < a.y + a.h;
  // place right to left: the crowded expensive corner claims its spots first
  const order = points.map((_, i) => i).sort((i, j) => points[j].cost - points[i].cost);
  const placed = new Map<number, { text: string; box: Box }>();
  for (const i of order) placed.set(i, placeLabel(points[i]));
  const labels = points.map((_, i) => placed.get(i)!);
  function placeLabel(p: Point) {
    const text = systemLabel(p.name).replace("Fixed large + RAG + verifier", "Large + RAG + verifier");
    const w = text.length * 6.6 + 4;
    const h = 15;
    const cx = sx(p.cost);
    const cy = sy(p.accuracy);
    const clampX = (b: Box): Box => ({ ...b, x: Math.min(Math.max(b.x, m.l), width - m.r - b.w) });
    const candidates: Box[] = ([
      { x: cx - w / 2, y: cy - 12 - h, w, h },
      { x: cx - 17 - w, y: cy - h / 2, w, h },
      { x: cx + 17, y: cy - h / 2, w, h },
      { x: cx - w / 2, y: cy + 12, w, h },
      { x: cx + 10, y: cy + 10, w, h },
      { x: cx - 10 - w, y: cy + 10, w, h },
      { x: cx + 10, y: cy - 10 - h, w, h },
      { x: cx - 10 - w, y: cy - 10 - h, w, h },
      { x: cx - w / 2, y: cy - 30 - h, w, h },
      { x: cx - w / 2, y: cy + 30, w, h },
    ] as Box[]).map(clampX);
    const inside = (b: Box) => b.x >= m.l && b.x + b.w <= width - m.r + 4 && b.y >= 0 && b.y + b.h <= height - m.b;
    // nearest free spot first; then allow crossing the Pareto line, never another point or label
    const hard = boxes.slice(0, points.length).concat(boxes.slice(points.length + lineBoxes));
    const chosen =
      candidates.find((b) => inside(b) && !boxes.some((o) => hit(b, o))) ??
      candidates.find((b) => inside(b) && !hard.some((o) => hit(b, o))) ??
      candidates.find(inside) ??
      candidates[0];
    boxes.push(chosen);
    return { text, box: chosen };
  }

  return (
    <div ref={ref} style={{ position: "relative" }}>
      <ul className="legend" aria-label="Legend">
        <li>
          <span className="key key--dot" /> NeuroRoute modes
        </li>
        <li>
          <span className="key key--ring" /> Fixed pipelines
        </li>
        <li>
          <span className="key key--line" /> Pareto front
        </li>
      </ul>
      <svg width={width} height={height} role="img" aria-label="Average cost per query against accuracy for every system">
        {linearTicks(y0, y1, 5).map((t) => (
          <g key={`y${t}`}>
            <line x1={m.l} x2={width - m.r} y1={sy(t)} y2={sy(t)} stroke="var(--rule)" strokeOpacity="0.45" />
            <text x={m.l - 8} y={sy(t) + 4} textAnchor="end" {...TEXT}>
              {t}%
            </text>
          </g>
        ))}
        {logTicks(x0, x1).map((t) => (
          <g key={`x${t}`}>
            <line x1={sx(t)} x2={sx(t)} y1={m.t} y2={height - m.b} stroke="var(--rule)" strokeOpacity="0.45" />
            <text x={sx(t)} y={height - m.b + 18} textAnchor="middle" {...TEXT}>
              ${t >= 0.001 ? t.toFixed(3) : t.toFixed(4)}
            </text>
          </g>
        ))}
        <line x1={m.l} x2={width - m.r} y1={height - m.b} y2={height - m.b} stroke="var(--ink)" />
        <text x={(m.l + width - m.r) / 2} y={height - 6} textAnchor="middle" {...TEXT}>
          Average cost per query (USD, log scale)
        </text>
        <polyline
          points={front.map((p) => `${sx(p.cost)},${sy(p.accuracy)}`).join(" ")}
          fill="none"
          stroke="var(--ink-2)"
          strokeWidth="1.5"
        />
        {points.map((p) => {
          const ours = isNeuroRoute(p.name);
          const r = p.name === selected ? 8 : 6;
          return (
            <g key={p.name}>
              <circle
                cx={sx(p.cost)}
                cy={sy(p.accuracy)}
                r={r}
                fill={ours ? "var(--ink)" : "var(--field)"}
                stroke={ours ? "var(--field)" : "var(--ink)"}
                strokeWidth="2"
              />
              {ours ? null : <circle cx={sx(p.cost)} cy={sy(p.accuracy)} r={r + 2} fill="none" stroke="var(--field)" strokeWidth="2" />}
              <circle
                cx={sx(p.cost)}
                cy={sy(p.accuracy)}
                r="16"
                fill="transparent"
                tabIndex={0}
                aria-label={`${systemLabel(p.name)}: ${fmt.cost(p.cost)} per query, ${fmt.pct(p.accuracy)} accurate`}
                onMouseEnter={() => setTip({ x: sx(p.cost), y: sy(p.accuracy), content: pointTip(p, metrics) })}
                onFocus={() => setTip({ x: sx(p.cost), y: sy(p.accuracy), content: pointTip(p, metrics) })}
                onMouseLeave={() => setTip(null)}
                onBlur={() => setTip(null)}
                style={{ outline: "none" }}
              />
            </g>
          );
        })}
        {labels.map((l, i) => (
          <text
            key={i}
            x={l.box.x + 2}
            y={l.box.y + 12}
            {...LABEL}
            fontWeight={points[i].name === selected ? 800 : isNeuroRoute(points[i].name) ? 650 : 500}
            pointerEvents="none"
          >
            {l.text}
          </text>
        ))}
      </svg>
      <TipBox tip={tip} width={width} />
    </div>
  );
}

function pointTip(p: Point, metrics: Metrics) {
  const o = metrics[p.name].overall;
  return (
    <>
      <strong>{systemLabel(p.name)}</strong>
      <Row k="Avg cost / query" v={fmt.cost(o.avg_cost_usd)} />
      <Row k="Accuracy" v={fmt.pct(100 * o.accuracy)} />
      <Row k="p50 latency" v={fmt.seconds(o.p50_latency_ms)} />
      <Row k="Escalated" v={fmt.pct(o.escalated_pct, 0)} />
    </>
  );
}

// -- latency: p50 to p95 per system ----------------------------------------------------------

export function LatencyRange({ metrics, selected }: { metrics: Metrics; selected: string }) {
  const [ref, width] = useWidth<HTMLDivElement>();
  const [tip, setTip] = useState<Tip | null>(null);
  const systems = Object.keys(metrics);
  const labelW = width < 480 ? 132 : 196;
  const rowH = 36;
  const m = { t: 8, b: 40, r: 20 };
  const height = m.t + systems.length * rowH + m.b;
  const max = Math.max(...systems.map((s) => metrics[s].overall.p95_latency_ms)) / 1000;
  const ticks = linearTicks(0, max * 1.04, width < 480 ? 3 : 6);
  const xMax = Math.max(ticks[ticks.length - 1], max);
  const sx = (s: number) => labelW + (s / xMax) * (width - labelW - m.r);

  return (
    <div ref={ref} style={{ position: "relative" }}>
      <ul className="legend" aria-label="Legend">
        <li>
          <span className="key key--dot" /> p50 (median)
        </li>
        <li>
          <span className="key key--ring" /> p95
        </li>
      </ul>
      <svg width={width} height={height} role="img" aria-label="Median and 95th percentile latency per system">
        {ticks.map((t) => (
          <g key={t}>
            <line x1={sx(t)} x2={sx(t)} y1={m.t} y2={height - m.b} stroke="var(--rule)" strokeOpacity="0.45" />
            <text x={sx(t)} y={height - m.b + 18} textAnchor="middle" {...TEXT}>
              {t} s
            </text>
          </g>
        ))}
        <text x={(labelW + width - m.r) / 2} y={height - 4} textAnchor="middle" {...TEXT}>
          Latency per query (seconds)
        </text>
        {systems.map((s, i) => {
          const o = metrics[s].overall;
          const y = m.t + i * rowH + rowH / 2;
          const p50 = o.p50_latency_ms / 1000;
          const p95 = o.p95_latency_ms / 1000;
          const content = (
            <>
              <strong>{systemLabel(s)}</strong>
              <Row k="p50" v={fmt.seconds(o.p50_latency_ms)} />
              <Row k="p95" v={fmt.seconds(o.p95_latency_ms)} />
              <Row k="mean" v={fmt.seconds(o.avg_latency_ms)} />
            </>
          );
          return (
            <g
              key={s}
              tabIndex={0}
              aria-label={`${systemLabel(s)}: p50 ${fmt.seconds(o.p50_latency_ms)}, p95 ${fmt.seconds(o.p95_latency_ms)}`}
              onMouseEnter={() => setTip({ x: sx(p95), y, content })}
              onFocus={() => setTip({ x: sx(p95), y, content })}
              onMouseLeave={() => setTip(null)}
              onBlur={() => setTip(null)}
              style={{ outline: "none" }}
            >
              <rect x="0" y={y - rowH / 2} width={width} height={rowH} fill="transparent" />
              <text x="0" y={y + 4} {...LABEL} fontSize={width < 480 ? 11.5 : 12.5} fontWeight={s === selected ? 800 : isNeuroRoute(s) ? 650 : 500}>
                {systemLabel(s).replace("Fixed large + RAG + verifier", width < 480 ? "Large+RAG+verify" : "Fixed large + RAG + verifier")}
              </text>
              <line x1={sx(p50)} x2={sx(p95)} y1={y} y2={y} stroke="var(--ink-2)" strokeWidth="2" strokeLinecap="round" />
              <circle cx={sx(p95)} cy={y} r="5" fill="var(--field)" stroke="var(--ink)" strokeWidth="2" />
              <circle cx={sx(p50)} cy={y} r="5.5" fill="var(--ink)" stroke="var(--field)" strokeWidth="2" />
            </g>
          );
        })}
      </svg>
      <TipBox tip={tip} width={width} />
    </div>
  );
}

// -- escalation rate ---------------------------------------------------------------------------

export function EscalationBars({ metrics, selected }: { metrics: Metrics; selected: string }) {
  const [ref, width] = useWidth<HTMLDivElement>();
  const systems = Object.keys(metrics);
  const labelW = width < 480 ? 132 : 196;
  const rowH = 34;
  const barH = 16;
  const right = 52;
  const height = systems.length * rowH + 8;
  const sx = (v: number) => (v / 100) * (width - labelW - right);

  return (
    <div ref={ref}>
      <svg width={width} height={height} role="img" aria-label="Share of queries escalated per system">
        {systems.map((s, i) => {
          const v = metrics[s].overall.escalated_pct;
          const y = 4 + i * rowH;
          const w = sx(v);
          const r = Math.min(4, w);
          const top = y + (rowH - barH) / 2;
          return (
            <g key={s}>
              <text x="0" y={y + rowH / 2 + 4} {...LABEL} fontSize={width < 480 ? 11.5 : 12.5} fontWeight={s === selected ? 800 : isNeuroRoute(s) ? 650 : 500}>
                {systemLabel(s).replace("Fixed large + RAG + verifier", width < 480 ? "Large+RAG+verify" : "Fixed large + RAG + verifier")}
              </text>
              <line x1={labelW} x2={labelW} y1={y + 4} y2={y + rowH - 4} stroke="var(--ink)" />
              {w > 0 ? (
                <path
                  d={`M${labelW} ${top} H${labelW + w - r} Q${labelW + w} ${top} ${labelW + w} ${top + r} V${top + barH - r} Q${labelW + w} ${top + barH} ${labelW + w - r} ${top + barH} H${labelW} Z`}
                  fill="var(--ink)"
                />
              ) : null}
              <text x={labelW + w + 8} y={y + rowH / 2 + 4} {...TEXT} fill="var(--ink)" style={{ fontVariantNumeric: "tabular-nums" }}>
                {fmt.pct(v, 0)}
              </text>
            </g>
          );
        })}
      </svg>
    </div>
  );
}

// -- accuracy per category: a shaded table --------------------------------------------------

export function CategoryTable({ metrics, selected }: { metrics: Metrics; selected: string }) {
  const systems = Object.keys(metrics);
  const cats = [...new Set(systems.flatMap((s) => Object.keys(metrics[s].by_category)))].sort();
  const values = systems.flatMap((s) => cats.map((c) => metrics[s].by_category[c]).filter((v) => v?.n).map((v) => 100 * v.accuracy));
  const lo = Math.min(...values, 100);
  // shading marks the shortfall from 100%: perfect cells stay clear, the weakest is darkest
  const shade = (v: number) => (v >= 100 ? 0 : 0.05 + 0.27 * ((100 - v) / Math.max(1, 100 - lo)));
  return (
    <div className="table-wrap">
      <table className="spec spec--compact">
        <thead>
          <tr>
            <th scope="col">Category</th>
            <th scope="col" className="num">
              Items
            </th>
            {systems.map((s) => (
              <th scope="col" className="num" key={s} style={{ fontWeight: s === selected ? 800 : undefined }}>
                {systemLabel(s).replace("NeuroRoute ", "NR ").replace("Fixed large + RAG + verifier", "Large + RAG + verifier")}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {cats.map((c) => {
            const n = Math.max(...systems.map((s) => metrics[s].by_category[c]?.n ?? 0));
            return (
              <tr key={c}>
                <th scope="row">{c}</th>
                <td className="num">{n}</td>
                {systems.map((s) => {
                  const cell = metrics[s].by_category[c];
                  if (!cell?.n) return <td key={s} className="num">n/a</td>;
                  const v = 100 * cell.accuracy;
                  const a = shade(v);
                  return (
                    <td
                      key={s}
                      className="num"
                      style={{ background: `rgb(23 22 20 / ${a.toFixed(3)})` }}
                    >
                      {v.toFixed(0)}%
                    </td>
                  );
                })}
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}
