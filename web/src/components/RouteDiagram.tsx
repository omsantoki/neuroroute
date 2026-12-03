import { useId, useMemo, useState } from "react";
import * as fmt from "../lib/format";
import { buildRouteDag, type DagNode } from "../lib/routeDag";
import type { RouteResult } from "../lib/types";

const W = 212;
const H = 86;
const GAP_X = 52;
const GAP_Y = 16;
const PAD = 10;
const BAND = 10;

const ROLE_NAMES = { answer: "Answering attempt", escalated: "Escalated from", context: "Context / conversion" };

const fit = (text: string, chars: number) => (text.length > chars ? `${text.slice(0, chars - 1)}…` : text);

function shortModel(model: string): string {
  return model.includes(":") ? model.slice(model.indexOf(":") + 1) : model;
}

/** Functional block diagram of the route that ran: left to right in execution order. */
export function RouteDiagram({ result, compact = false }: { result: RouteResult; compact?: boolean }) {
  const dag = useMemo(() => buildRouteDag(result), [result]);
  const uid = useId().replace(/:/g, "");
  const [focus, setFocus] = useState<DagNode | null>(null);

  const pos = new Map<string, { x: number; y: number }>();
  const perLayer = new Map<number, number>();
  for (const n of dag.nodes) perLayer.set(n.layer, (perLayer.get(n.layer) ?? 0) + 1);
  for (const n of dag.nodes) {
    const offset = ((dag.tallest - (perLayer.get(n.layer) ?? 1)) / 2) * (H + GAP_Y);
    pos.set(n.id, { x: PAD + n.layer * (W + GAP_X), y: PAD + 26 + offset + n.row * (H + GAP_Y) });
  }
  const width = PAD * 2 + dag.layers * W + Math.max(0, dag.layers - 1) * GAP_X;
  const height = PAD * 2 + 26 + dag.tallest * H + Math.max(0, dag.tallest - 1) * GAP_Y;
  const labelled = new Set<string>();

  if (!dag.nodes.length) return <p className="hint">This route recorded no nodes.</p>;

  return (
    <div className="figure">
      {!compact ? (
        <ul className="legend" aria-label="Legend">
          <li>
            <span className="key key--answer" /> {ROLE_NAMES.answer}
          </li>
          <li>
            <span className="key key--escalated" /> {ROLE_NAMES.escalated}
          </li>
          <li>
            <span className="key key--context" /> {ROLE_NAMES.context}
          </li>
          <li>
            <span className="key key--edge" /> Escalation
          </li>
        </ul>
      ) : null}
      <div className="diagram-scroll" style={{ position: "relative" }}>
        <svg
          width={width}
          height={height}
          viewBox={`0 0 ${width} ${height}`}
          role="img"
          aria-label={`Execution diagram with ${dag.nodes.length} nodes and ${result.escalations} escalation${result.escalations === 1 ? "" : "s"}`}
        >
          <defs>
            <pattern id={`hatch-${uid}`} width="5" height="5" patternUnits="userSpaceOnUse" patternTransform="rotate(45)">
              <rect width="1.6" height="5" fill="var(--ink)" />
            </pattern>
            <marker id={`arrow-${uid}`} viewBox="0 0 8 8" refX="7.5" refY="4" markerWidth="7" markerHeight="7" orient="auto">
              <path d="M0 0 L8 4 L0 8 z" fill="var(--ink)" />
            </marker>
          </defs>

          {dag.edges.map((e, i) => {
            const a = pos.get(e.source);
            const b = pos.get(e.target);
            if (!a || !b) return null;
            const x1 = a.x + W;
            const y1 = a.y + H / 2;
            const x2 = b.x - 2;
            const y2 = b.y + H / 2;
            const mid = x1 + (x2 - x1) / 2;
            const escalation = e.kind === "escalation";
            const showTag = escalation && !labelled.has(e.source);
            if (showTag) labelled.add(e.source);
            return (
              <g key={i}>
                <path
                  d={`M${x1} ${y1} H${mid} V${y2} H${x2}`}
                  fill="none"
                  stroke={escalation ? "var(--ink)" : "var(--rule)"}
                  strokeWidth={escalation ? 2 : 1.25}
                  strokeDasharray={escalation ? "6 4" : undefined}
                  markerEnd={`url(#arrow-${uid})`}
                />
                {showTag ? (
                  <g transform={`translate(${mid - 38} ${PAD})`}>
                    <rect width="76" height="18" fill="var(--ink)" />
                    <text x="38" y="12.5" textAnchor="middle" fill="var(--milk)" fontFamily="var(--font-display)" fontSize="10" fontWeight="700" letterSpacing="1.2">
                      ESCALATE
                    </text>
                  </g>
                ) : null}
              </g>
            );
          })}

          {dag.nodes.map((n) => {
            const p = pos.get(n.id)!;
            const solid = n.role === "answer" && n.executed;
            const textFill = solid ? "var(--milk)" : n.executed ? "var(--ink)" : "var(--ink-2)";
            const reading = n.executed
              ? [fmt.cost(n.costUsd), fmt.seconds(n.latencyMs, 1), n.confidence !== null ? `c ${fmt.conf(n.confidence)}` : null]
                  .filter(Boolean)
                  .join(" · ")
              : "not run";
            const textX = n.role === "escalated" || n.error ? BAND + 10 : 10;
            return (
              <g
                key={n.id}
                transform={`translate(${p.x} ${p.y})`}
                tabIndex={0}
                role="img"
                aria-label={`${n.id}, ${n.kind}${n.model ? `, ${shortModel(n.model)}` : ""}, ${ROLE_NAMES[n.role]}, ${reading}${n.error ? `, error: ${n.error}` : ""}`}
                onMouseEnter={() => setFocus(n)}
                onMouseLeave={() => setFocus(null)}
                onFocus={() => setFocus(n)}
                onBlur={() => setFocus(null)}
                style={{ cursor: "default", outline: "none" }}
              >
                <rect
                  width={W}
                  height={H}
                  fill={solid ? "var(--ink)" : "var(--milk)"}
                  stroke="var(--ink)"
                  strokeWidth={focus?.id === n.id ? 3 : 1.5}
                  strokeDasharray={n.executed ? undefined : "4 3"}
                />
                {n.role === "escalated" ? <rect x="0.75" y="0.75" width={BAND} height={H - 1.5} fill={`url(#hatch-${uid})`} /> : null}
                {n.error ? <rect x="0.75" y="0.75" width={BAND} height={H - 1.5} fill="var(--vermilion)" /> : null}
                <text x={textX} y="24" fill={textFill} fontFamily="var(--font-mono)" fontSize="14">
                  {n.id}
                </text>
                <text x={W - 8} y="24" textAnchor="end" fill={textFill} fontFamily="var(--font-display)" fontSize="11" fontWeight="700" letterSpacing="0.8">
                  {n.kind.toUpperCase()}
                </text>
                <text x={textX} y="47" fill={textFill} fontFamily="var(--font-mono)" fontSize="12.5">
                  {fit(n.model ? shortModel(n.model) : n.kind === "cache" ? "stored answer" : "local", Math.floor((W - textX - 8) / 7.6))}
                </text>
                <text x={textX} y="71" fill={textFill} fontFamily="var(--font-display)" fontSize="13" style={{ fontVariantNumeric: "tabular-nums" }}>
                  {n.error ? "error · " : ""}
                  {reading}
                </text>
              </g>
            );
          })}
        </svg>
        {focus ? (
          <div
            className="tip"
            style={{
              left: Math.min((pos.get(focus.id)?.x ?? 0) + 12, Math.max(0, width - 320)),
              top: (pos.get(focus.id)?.y ?? 0) + H + 8,
            }}
          >
            <strong>{focus.id}</strong>
            <div className="tip__row">
              <span>Kind</span>
              <span>{focus.kind}</span>
            </div>
            {focus.model ? (
              <div className="tip__row">
                <span>Model</span>
                <span>{shortModel(focus.model)}</span>
              </div>
            ) : null}
            <div className="tip__row">
              <span>Role</span>
              <span>{ROLE_NAMES[focus.role]}</span>
            </div>
            {focus.executed ? (
              <>
                <div className="tip__row">
                  <span>Cost</span>
                  <span>{fmt.cost(focus.costUsd)}</span>
                </div>
                <div className="tip__row">
                  <span>Latency</span>
                  <span>{fmt.seconds(focus.latencyMs)}</span>
                </div>
                {focus.confidence !== null ? (
                  <div className="tip__row">
                    <span>Confidence</span>
                    <span>{fmt.conf(focus.confidence)}</span>
                  </div>
                ) : null}
              </>
            ) : (
              <div>Not run: deadline reached or an earlier node failed.</div>
            )}
            {focus.error ? <div style={{ marginTop: 6 }}>Error: {focus.error.slice(0, 160)}</div> : null}
          </div>
        ) : null}
      </div>
    </div>
  );
}
