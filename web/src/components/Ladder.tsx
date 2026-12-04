import type { CSSProperties } from "react";
import { modelName } from "../data";
import * as fmt from "../lib/format";
import { bareModelId, type PriceTable } from "../lib/metrics";
import { answeringAttempt } from "../lib/routeDag";
import type { Health, RouteResult } from "../lib/types";

const PRE_NAMES: Record<string, string> = {
  cache: "semantic cache",
  router: "learned router",
  calculator: "calculator",
  rag: "retrieval",
  web_search: "web search",
  vision: "vision",
  audio: "audio",
};

/** Confidence against the mode's bar: an ink fill with the bar as a tick. */
function Gauge({ value, bar }: { value: number; bar: number | null }) {
  return (
    <span className="gauge" aria-hidden="true">
      <span className="gauge__fill" style={{ width: `${Math.max(0, Math.min(1, value)) * 100}%` }} />
      {bar !== null ? <span className="gauge__bar" style={{ left: `${bar * 100}%` }} /> : null}
    </span>
  );
}

/**
 * The escalation ladder (tier 3 at the top) with one route's climb drawn through it.
 * Keyed by the caller per route, so each selection replays the climb in steps.
 */
export function Ladder({ result, health, prices }: { result: RouteResult; health: Health | null; prices: PriceTable | null }) {
  const answer = answeringAttempt(result);
  const tiers = result.attempts.map((a) => a.tier);
  const entry = tiers.length ? Math.min(...tiers) : null;
  const top = tiers.length ? Math.max(...tiers) : null;
  // The plan's bar when recorded (high risk raises it), else the mode's current bar.
  const bar = result.plan?.threshold ?? health?.thresholds?.[result.mode] ?? null;
  const pre = result.path.filter((id) => !/^t\d+_/.test(id));
  const tierModel = (tier: number) =>
    health?.models[`tier${tier}`] ?? result.attempts.find((a) => a.tier === tier)?.model ?? null;

  return (
    <div>
      {bar !== null ? (
        <p className="meta-line" style={{ marginBottom: 8 }}>
          An attempt answers when its confidence clears the {result.mode} bar of <strong>{bar.toFixed(2)}</strong>; below it the
          route climbs one tier.
        </p>
      ) : null}
      <ol className="ladder" aria-label="Escalation ladder, tier 3 at the top">
        {[3, 2, 1].map((tier) => {
          const index = result.attempts.findIndex((a) => a.tier === tier);
          const attempt = index >= 0 ? result.attempts[index] : null;
          const model = tierModel(tier);
          const price = model && prices ? prices.get(bareModelId(model)) : undefined;
          const climbed = entry !== null && top !== null && tier >= entry && tier <= top && entry !== top;
          const state = attempt ? (index === answer ? "answer" : "escalated") : "idle";
          const confidence = attempt?.confidence ?? 0;
          const cleared = bar === null || confidence >= bar;
          const classes = [
            "rung",
            `is-${state}`,
            climbed ? "is-climbed" : "",
            climbed && tier === entry ? "is-entry" : "",
            climbed && tier === top ? "is-top" : "",
          ].join(" ");
          let verdict = "Answered here";
          if (state === "escalated") verdict = "Below the bar · escalated ↑";
          else if (state === "answer" && !cleared) verdict = `Answered: ${fmt.stopReason(result.stop_reason).toLowerCase()}`;
          return (
            <li className={classes} key={tier} style={{ "--step": index >= 0 ? index : 0 } as CSSProperties}>
              <span className="rung__rail" aria-hidden="true" />
              <div className="rung__tier">
                <span className="rung__name">Tier {tier}</span>
                <span className="rung__model">{modelName(model)}</span>
                {price ? (
                  <span className="rung__price">
                    ${price.input.toFixed(2)} in · ${price.output.toFixed(2)} out per 1M tokens
                  </span>
                ) : null}
              </div>
              <div className="rung__result">
                {attempt ? (
                  <>
                    <span className="rung__verdict">{verdict}</span>
                    <span className="rung__detail">
                      confidence <strong>{fmt.conf(attempt.confidence)}</strong>
                      {bar !== null ? ` ${cleared ? "≥" : "<"} ${bar.toFixed(2)}` : ""} · {fmt.cost(attempt.cost_usd)} ·{" "}
                      {fmt.seconds(attempt.latency_ms, 1)}
                    </span>
                    <Gauge value={confidence} bar={bar} />
                  </>
                ) : (
                  <span className="rung__detail">
                    {result.cache_hit ? "Not called: answered from the cache" : tiers.length ? "Not called" : "No model attempt"}
                  </span>
                )}
              </div>
            </li>
          );
        })}
      </ol>
      <p className="meta-line" style={{ marginTop: 10 }}>
        Before the ladder: {pre.length ? pre.map((id) => PRE_NAMES[id] ?? id).join(" → ") : "no tools needed"}
        {result.cache_hit ? " (hit)" : ""} · total {fmt.cost(result.total_cost_usd)} · {fmt.seconds(result.total_latency_ms)}
      </p>
    </div>
  );
}
