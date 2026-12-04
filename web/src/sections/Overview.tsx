import { useState } from "react";
import { Ladder } from "../components/Ladder";
import { Arrow, Caption, Division, Footnotes, Punched } from "../components/ui";
import { modelName, useData } from "../data";
import * as fmt from "../lib/format";
import { headline, systemLabel, type Headline } from "../lib/metrics";
import { href, SECTIONS } from "../sections";

const ORDER = ["neuroroute_cheap", "neuroroute", "neuroroute_best", "fixed_small", "fixed_mid", "fixed_large", "fixed_large_full"];

function claim(h: Headline, mode: string, against: string): string {
  const acc = h.accuracy_delta_pts;
  const accText =
    Math.abs(acc) < 0.05
      ? "matched the accuracy of"
      : `was ${Math.abs(acc).toFixed(1)} points ${acc > 0 ? "more" : "less"} accurate than`;
  const costText =
    h.cost_saving_pct >= 0 ? `${h.cost_saving_pct.toFixed(1)}% lower cost` : `${(-h.cost_saving_pct).toFixed(1)}% higher cost`;
  return `${mode} ${accText} ${against} at ${costText}`;
}

export function Overview() {
  const { latest, resultFiles, resultsError, demo, health, prices } = useData();
  const runs = demo?.runs ?? [];
  const firstEscalated = runs.findIndex((r) => r.result.escalations > 0);
  const [pick, setPick] = useState<string | null>(null);
  const index = pick !== null ? Number(pick) : Math.max(0, firstEscalated);
  const run = runs[index];

  const metrics = latest?.metrics;
  // The lede quotes the default mode; every mode is in Table 1-1.
  const lead = metrics ? headline(metrics, "neuroroute") : null;
  const bestFull = metrics ? headline(metrics, "neuroroute_best", "fixed_large_full") : null;
  const cheap = metrics ? headline(metrics, "neuroroute_cheap") : null;
  const items = metrics ? Object.values(metrics)[0]?.overall.n : null;
  const tier3 = modelName(health?.models.tier3 ?? latest?.meta.systems?.fixed_large?.config?.tiers?.["3"]);
  const replayed = (latest?.meta.replayed_answers ?? {}) as Record<string, number>;
  const fixedLarge =
    metrics?.neuroroute && metrics?.fixed_large
      ? { lead_p50: metrics.neuroroute.overall.p50_latency_ms, large_p50: metrics.fixed_large.overall.p50_latency_ms }
      : null;
  // Fixed pipelines that beat a NeuroRoute mode on both cost and accuracy, stated plainly.
  const dominated = metrics
    ? Object.keys(metrics)
        .filter((s) => s.startsWith("neuroroute"))
        .flatMap((s) =>
          Object.keys(metrics)
            .filter((f) => !f.startsWith("neuroroute"))
            .filter(
              (f) =>
                metrics[f].overall.avg_cost_usd <= metrics[s].overall.avg_cost_usd &&
                metrics[f].overall.accuracy >= metrics[s].overall.accuracy,
            )
            .map((f) => ({ s, f })),
        )
    : [];
  const replayedSystems = Object.entries(replayed).filter(([, n]) => n > 0).map(([s]) => s);

  return (
    <>
      <section className="hero" aria-labelledby="thesis">
        <h1 className="display" id="thesis">
          Route cheap.
          <br />
          Escalate when unsure.
        </h1>
        <div className="hero__text">
          <p className="lede">
            NeuroRoute is an inference gateway. It profiles each query, answers it on the cheapest path that is
            confident enough, and climbs to a bigger model only when the answer does not hold up.
            {lead && items ? (
              <>
                {" "}
                On {items} held-out items, {claim(lead, "the default balanced mode", `always calling ${tier3}`)}.
              </>
            ) : null}
          </p>
          {lead && fixedLarge ? (
            <p className="hint" style={{ maxWidth: "62ch" }}>
              The price of checking is latency: balanced mode's median is {fmt.seconds(fixedLarge.lead_p50)} against{" "}
              {fmt.seconds(fixedLarge.large_p50)} for a single large call. Run-to-run noise is a few points;{" "}
              <a className="xref" href="#glance">
                every caveat is under Table 1-1
              </a>
              .
            </p>
          ) : null}
          <div className="actions" style={{ margin: "26px 0 34px" }}>
            <a className="btn btn--primary" href={href("bench")}>
              Route a query <Arrow />
            </a>
            <a className="btn" href={href("characteristics")}>
              Read the benchmark
            </a>
          </div>
          {runs.length ? (
            <Punched
              legend="Recorded queries: pick one and watch where it stopped"
              stack
              value={String(index)}
              onChange={setPick}
              options={runs.map((r, i) => ({
                value: String(i),
                name: <span className="punched__query">{r.query.length > 96 ? `${r.query.slice(0, 96)}…` : r.query}</span>,
                note: `${r.mode} · ${r.result.escalations ? `escalated ${r.result.escalations}×` : `answered at tier ${r.result.attempts.at(-1)?.tier ?? "–"}`} · ${fmt.cost(r.result.total_cost_usd)}`,
              }))}
            />
          ) : null}
        </div>
        <figure className="hero__figure figure">
          <Caption num="Figure 1-1">The escalation ladder, as one recorded query climbed it</Caption>
          {run ? (
            <>
              <p className="hero__query">“{run.query}”</p>
              <Ladder key={index} result={run.result} health={health} prices={prices} />
              <p className="hint">
                Recorded{demo?.recorded_at ? ` ${fmt.clock(demo.recorded_at)}` : ""} with <code>scripts/demo_seed.py record</code>{" "}
                and replayed here; no model is called. Confidence is scored from sample agreement, the verifier and hard
                checks; below the mode's bar the ladder climbs one tier.
              </p>
            </>
          ) : (
            <p className="hint">
              No recorded demo run. Record one with <code>uv run python scripts/demo_seed.py record</code>.
            </p>
          )}
        </figure>
      </section>

      <Division id="glance" head="At a glance" note={latest?.meta.timestamp ? `Run ${fmt.timestamp(latest.meta.timestamp)}` : undefined}>
        {metrics ? (
          <div>
            <Caption num="Table 1-1">Every system on the same {items} held-out items</Caption>
            <div className="table-wrap">
              <table className="spec">
                <thead>
                  <tr>
                    <th scope="col">System</th>
                    <th scope="col" className="num">Accuracy</th>
                    <th scope="col" className="num">Avg cost / query</th>
                    <th scope="col" className="num">Cost vs fixed large</th>
                    <th scope="col" className="num">p50 latency</th>
                    <th scope="col" className="num">Escalated</th>
                  </tr>
                </thead>
                <tbody>
                  {ORDER.filter((s) => s in metrics).map((s) => {
                    const o = metrics[s].overall;
                    const h = headline(metrics, s);
                    return (
                      <tr key={s} className={s.startsWith("neuroroute") ? "is-ours" : undefined}>
                        <th scope="row">
                          {systemLabel(s)}
                          {replayedSystems.includes(s) ? <sup className="ref">1</sup> : null}
                        </th>
                        <td className="num">{fmt.pct(100 * o.accuracy)}</td>
                        <td className="num">{fmt.cost(o.avg_cost_usd)}</td>
                        <td className="num">{h && s !== "fixed_large" ? `${fmt.signed(-h.cost_saving_pct)}%` : "—"}</td>
                        <td className="num">{fmt.seconds(o.p50_latency_ms)}</td>
                        <td className="num">{fmt.pct(o.escalated_pct, 0)}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
            <Footnotes
              notes={[
                replayedSystems.length ? (
                  <>Fixed pipelines are unchanged, so their answers replay from an earlier run; NeuroRoute answered every item fresh.</>
                ) : (
                  <>Every system answered every item in this run.</>
                ),
                bestFull ? (
                  <>Against the full large pipeline (RAG + verifier), {claim(bestFull, "best", "it")}.</>
                ) : null,
                cheap ? <>{claim(cheap, "Cheap mode", "fixed large")}.</> : null,
                ...dominated.map(({ s, f }) => (
                  <>
                    {systemLabel(f)} is both cheaper ({fmt.cost(metrics[f].overall.avg_cost_usd)}) and at least as accurate (
                    {fmt.pct(100 * metrics[f].overall.accuracy)}) as {systemLabel(s)} ({fmt.cost(metrics[s].overall.avg_cost_usd)},{" "}
                    {fmt.pct(100 * metrics[s].overall.accuracy)}) on this mix.
                  </>
                )),
                <>The learned router was trained on few items, most labelled “tier 1 is enough”, so it adds little so far.</>,
                <>
                  With {items} items one answer moves accuracy by {(100 / (items || 1)).toFixed(1)} points, and run-to-run noise is a
                  few points. Latency is the cost of checking: balanced and best sample twice and verify before answering.
                </>,
              ].filter(Boolean)}
            />
          </div>
        ) : resultFiles === null ? (
          <p className="hint">Loading the benchmark results…</p>
        ) : (
          <div className="empty">
            <p>{resultsError ? `The results could not be read: ${resultsError}` : "No benchmark results yet."}</p>
            <p className="hint">
              Run <code>uv run python -m benchmark.run_eval --split test --modes cheap,balanced,best</code> to write{" "}
              <code>benchmark/results/&lt;timestamp&gt;.json</code>.
            </p>
          </div>
        )}
      </Division>

      <Division id="procedure" head="How a query is routed" note="The SNH-AI-02 pipeline, stage by stage.">
        <div>
          <Caption num="Procedure 1-2">Input → Complexity Estimator → Graph Generation → Execution → Confidence Check → Escalation/Termination</Caption>
          <ol className="procedure">
            <li>
              <strong>Complexity Estimator.</strong> Local heuristics score difficulty 1 to 5, task type, modality,
              retrieval and tool needs, and risk: medical, legal, financial and security advice is high risk.
              Attachments become text first; the semantic cache answers repeats at $0; the learned router suggests a
              start tier.
            </li>
            <li>
              <strong>Model/Tool Graph Generation.</strong> The plan sets the start tier, the confidence bar and this
              query's compute budget (cost and latency, from difficulty, mode and risk), then builds the graph:
              retrieval, calculator or web lookup when needed, two samples and a verifier. High-risk queries start at
              tier 2 and verify every attempt; easy chat and facts take the fast lane.
            </li>
            <li>
              <strong>Execution.</strong> The graph runs concurrently under the remaining latency budget; every node's
              model, tokens, cost and latency is recorded.
            </li>
            <li>
              <strong>Confidence Check.</strong> Sample agreement, answer format, the verifier's grade and hard checks
              (code run against the query's asserts, arithmetic re-evaluated) give a calibrated score.
            </li>
            <li>
              <strong>Escalation/Termination.</strong> At or above the bar the route terminates. Below it the ladder
              climbs one tier with the previous answer attached, until it is confident, reaches tier 3 or would exceed
              the query's budget.
            </li>
          </ol>
        </div>
      </Division>

      <Division id="contents" head="In this manual">
        <ul className="contents">
          {SECTIONS.slice(1).map((s) => (
            <li key={s.id}>
              <span className="contents__tab" style={{ background: s.hue }} aria-hidden="true" />
              <a className="xref" href={href(s.id)}>
                {s.n} · {s.title}
              </a>
              <span className="contents__note">
                {
                  {
                    bench: "Route your own query and read its execution diagram, node by node.",
                    characteristics: "The benchmark against fixed pipelines: cost, accuracy, latency, escalation.",
                    log: "Recent routed queries from telemetry, the always-large estimate and feedback labels.",
                    appendix: "Endpoints, modes and how to call the gateway from an OpenAI client or MCP.",
                    overview: "",
                  }[s.id]
                }
              </span>
            </li>
          ))}
        </ul>
      </Division>
    </>
  );
}
