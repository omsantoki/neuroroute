import * as fmt from "../lib/format";
import { answeringAttempt, nodeTier } from "../lib/routeDag";
import type { RouteResult } from "../lib/types";

const TOOL_NAMES: Record<string, string> = {
  rag: "retrieval",
  calculator: "calculator",
  web_search: "web lookup",
  vision: "vision",
  audio: "audio transcript",
};

/** The route read stage by stage, in the SNH-AI-02 pipeline's own terms. */
export function Pipeline({ result }: { result: RouteResult }) {
  const p = result.profile;
  const plan = result.plan;
  const attempts = result.attempts;
  const answer = answeringAttempt(result);
  const final = answer !== null ? attempts[answer] : attempts.at(-1);
  const router = result.nodes.find((n) => n.node_id === "router");
  const tiebreak = result.nodes.find((n) => n.node_id === "router_tiebreak");
  const tools = result.path.filter((id) => id in TOOL_NAMES || id.startsWith("pdf_"));
  // Model calls: samples, LLM verifiers that ran, and the router's tie-break.
  const modelCalls = result.nodes.filter(
    (n) =>
      n.kind === "llm" ||
      n.node_id === "router_tiebreak" ||
      (n.node_id.endsWith("_verify") && (n.tokens_in ?? 0) > 0),
  ).length;
  const climb = attempts.map((a) => `t${a.tier}`).join(" → ");
  const ranTiers = [...new Set(result.path.map(nodeTier).filter((t): t is number => t !== null))];

  if (result.cache_hit) {
    return (
      <ol className="pipeline" aria-label="Pipeline stages">
        <li>
          <span className="pipeline__stage">Complexity Estimator</span>
          <span className="pipeline__reading">
            Semantic cache hit (query {fmt.shortId(result.cached_from)}): answered at $0 before any model ran.
          </span>
        </li>
        <li className="is-skipped">
          <span className="pipeline__stage">Graph Generation · Execution · Confidence Check</span>
          <span className="pipeline__reading">Skipped: the stored answer was confident when it was first routed.</span>
        </li>
        <li>
          <span className="pipeline__stage">Termination</span>
          <span className="pipeline__reading">Cached answer returned in {fmt.seconds(result.total_latency_ms)}.</span>
        </li>
      </ol>
    );
  }

  const terminate = () => {
    const spent = `${fmt.cost(result.total_cost_usd)}${plan ? ` of ${fmt.cost(plan.budget_usd)}` : ""}, ${fmt.seconds(result.total_latency_ms)}${plan ? ` of ${fmt.seconds(plan.budget_ms, 0)}` : ""}`;
    switch (result.stop_reason) {
      case "confident":
        return `Terminated: confident${result.escalations ? ` after ${result.escalations} escalation${result.escalations > 1 ? "s" : ""} (${climb})` : " at the first attempt"}. Spent ${spent}.`;
      case "max_tier":
        return `Escalated to the top tier (${climb}) without clearing the bar; its answer is returned. Spent ${spent}.`;
      case "budget_cost":
        return `Stopped: the next tier would exceed this query's cost budget (${climb}). Spent ${spent}.`;
      case "budget_latency":
        return `Stopped: this query's latency budget ran out (${climb}). Spent ${spent}.`;
      default:
        return `No attempt produced an answer. Spent ${spent}.`;
    }
  };

  return (
    <ol className="pipeline" aria-label="Pipeline stages">
      <li>
        <span className="pipeline__stage">Complexity Estimator</span>
        <span className="pipeline__reading">
          {p ? (
            <>
              Difficulty {p.difficulty} of 5 · {p.task_type} ·{" "}
              {p.risk === "high" ? <strong>high risk ({(p.risk_domains ?? []).join(", ")})</strong> : "low risk"}
              {p.needs_retrieval || p.needs_tools.length ? ` · needs ${[p.needs_retrieval ? "retrieval" : null, ...p.needs_tools].filter(Boolean).join(", ")}` : ""}
              {plan?.fast_lane
                ? " · fast lane: learned router skipped"
                : router
                  ? ` · learned router suggested tier ${router.output}${tiebreak ? `, tie-break chose tier ${tiebreak.output}` : ""}`
                  : ""}
            </>
          ) : (
            "No profile recorded."
          )}
        </span>
      </li>
      <li>
        <span className="pipeline__stage">Model/Tool Graph Generation</span>
        <span className="pipeline__reading">
          {plan ? (
            <>
              Start at tier {plan.start_tier} (up to {plan.max_tier}) · bar {plan.threshold.toFixed(2)} · budget{" "}
              <strong>
                {fmt.cost(plan.budget_usd)} / {fmt.seconds(plan.budget_ms, 0)}
              </strong>
              {plan.verify_all ? " · verifier on every attempt" : ""}
              {plan.fast_lane ? " · minimal reasoning on tier 1" : ""}
            </>
          ) : (
            "Plan not recorded (route made before plans were reported)."
          )}
        </span>
      </li>
      <li>
        <span className="pipeline__stage">Execution</span>
        <span className="pipeline__reading">
          {result.nodes.length} nodes, {modelCalls} model call{modelCalls === 1 ? "" : "s"}
          {tools.length ? ` · tools: ${tools.map((t) => TOOL_NAMES[t] ?? t.replace(/_\d+$/, "")).join(", ")}` : " · no tools"}
          {ranTiers.length ? ` · ${ranTiers.length === 1 ? "tier" : "tiers"} ${ranTiers.join(", ")}` : ""}
        </span>
      </li>
      <li>
        <span className="pipeline__stage">Confidence Check</span>
        <span className="pipeline__reading">
          {final ? (
            <>
              {attempts.map((a, i) => (
                <span key={i}>
                  {i > 0 ? " → " : ""}t{a.tier} {fmt.conf(a.confidence)}
                </span>
              ))}{" "}
              against the bar {(plan?.threshold ?? 0).toFixed(2)}
            </>
          ) : (
            "No scored attempt."
          )}
        </span>
      </li>
      <li>
        <span className="pipeline__stage">Escalation/Termination</span>
        <span className="pipeline__reading">{terminate()}</span>
      </li>
    </ol>
  );
}
