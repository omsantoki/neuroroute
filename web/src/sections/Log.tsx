import { Fragment, useCallback, useEffect, useState } from "react";
import { Caption, Division, Errata, Footnotes, Punched } from "../components/ui";
import { modelName, useData } from "../data";
import { api } from "../lib/api";
import * as fmt from "../lib/format";
import { savings } from "../lib/metrics";
import { tiersUsed } from "../lib/routeDag";
import type { FeedbackLabel, TelemetryQuery } from "../lib/types";

const LIMITS = ["25", "50", "100", "250"] as const;

export function Log() {
  const { health, prices } = useData();
  const [limit, setLimit] = useState<(typeof LIMITS)[number]>("50");
  const [queries, setQueries] = useState<TelemetryQuery[] | null>(null);
  const [backend, setBackend] = useState("");
  const [labels, setLabels] = useState<FeedbackLabel[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const [recent, fb] = await Promise.all([api.recent(Number(limit)), api.labels(100)]);
      setQueries(recent.queries);
      setBackend(recent.backend);
      setLabels(fb.labels);
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setLoading(false);
    }
  }, [limit]);

  useEffect(() => {
    void load();
  }, [load]);

  const tier3 = health?.models.tier3 ?? "";
  const saved = queries && prices ? savings(queries, tier3, prices) : null;

  return (
    <>
      <section className="hero hero--section" aria-labelledby="log-title" style={{ paddingBottom: 0 }}>
        <span className="numeral" aria-hidden="true">
          4
        </span>
        <h1 className="display display--section" id="log-title">
          Log
        </h1>
        <p className="lede hero__text">What the gateway actually served: every routed query, its node events, and the labels people gave its answers.</p>
      </section>

      <Division id="source" head="Source">
        <div className="controls">
          <Punched legend="Recent queries" value={limit} onChange={setLimit} options={LIMITS.map((l) => ({ value: l, name: l }))} />
          <button className="btn" onClick={() => void load()} disabled={loading}>
            <span>{loading ? "Reading…" : "Refresh"}</span>
          </button>
          {backend ? (
            <p className="meta-line">
              Telemetry backend: <code>{backend}</code>
            </p>
          ) : null}
        </div>
        {error ? <Errata title="Erratum: telemetry unavailable">{error}</Errata> : null}
      </Division>

      {queries ? (
        <>
          <Division id="savings" head="Savings estimate" note="Against answering every query with the tier 3 model.">
            {saved ? (
              <div>
                <Caption num="Table 4-1">Actual cost and the always-large estimate</Caption>
                <div className="table-wrap"><table className="spec">
                  <thead>
                    <tr>
                      <th scope="col" className="num">Queries</th>
                      <th scope="col" className="num">With a model call</th>
                      <th scope="col" className="num">Actual cost</th>
                      <th scope="col" className="num">Always-large estimate</th>
                      <th scope="col" className="num">Saved (estimate)</th>
                    </tr>
                  </thead>
                  <tbody>
                    <tr>
                      <td className="num">{saved.queries}</td>
                      <td className="num">{saved.pricedQueries}</td>
                      <td className="num">{fmt.cost(saved.actualUsd)}</td>
                      <td className="num">{saved.alwaysLargeUsd === null ? "unavailable" : fmt.cost(saved.alwaysLargeUsd)}</td>
                      <td className="num">
                        {saved.savedUsd === null
                          ? "unavailable"
                          : `${fmt.cost(saved.savedUsd)}${saved.savedPct !== null ? ` (${saved.savedPct.toFixed(0)}%)` : ""}`}
                      </td>
                    </tr>
                  </tbody>
                </table></div>
                <Footnotes
                  notes={[
                    saved.alwaysLargeUsd === null ? (
                      <>No price for the tier 3 model <code>{modelName(tier3)}</code> in <code>telemetry/prices.yaml</code>.</>
                    ) : (
                      <>
                        Each query's first answer sample is re-priced at <code>{modelName(tier3)}</code> rates. Attachment conversion
                        is left out of both sides and cache hits (no model call) are not counted, so the real saving is higher.
                      </>
                    ),
                    <>Measured comparisons are in Section 3, Characteristics.</>,
                  ]}
                />
              </div>
            ) : (
              <p className="hint">Reading the price table…</p>
            )}
          </Division>

          <Division id="recent" head="Recent queries" note="Newest first. Open a row for its node events.">
            {queries.length ? (
              <div>
                <Caption num="Table 4-2">Routed queries</Caption>
                <div className="table-wrap">
                  <table className="spec spec--compact">
                    <thead>
                      <tr>
                        <th scope="col">Time</th>
                        <th scope="col">Query</th>
                        <th scope="col">Mode</th>
                        <th scope="col">Tiers</th>
                        <th scope="col" className="num">Confidence</th>
                        <th scope="col" className="num">Cost</th>
                        <th scope="col" className="num">Latency</th>
                        <th scope="col">Stopped</th>
                      </tr>
                    </thead>
                    <tbody>
                      {queries.map((q) => {
                        const isOpen = open === q.query_id;
                        const tiers = tiersUsed(q.path ?? []);
                        return (
                          <Fragment key={q.query_id}>
                            <tr className={isOpen ? "is-selected" : undefined}>
                              <td style={{ whiteSpace: "nowrap" }}>{fmt.clock(q.created_at)}</td>
                              <th scope="row" style={{ fontWeight: 400 }}>
                                <button
                                  className="row-button"
                                  aria-expanded={isOpen}
                                  title={q.query}
                                  onClick={() => setOpen(isOpen ? null : q.query_id)}
                                >
                                  <span className="row-button__marker" aria-hidden="true">
                                    {isOpen ? "−" : "+"}
                                  </span>
                                  {q.query.replace(/\s+/g, " ")}
                                </button>
                              </th>
                              <td>{q.mode}</td>
                              <td style={{ whiteSpace: "nowrap" }}>{q.cache_hit ? "cache" : tiers.length ? tiers.map((t) => `t${t}`).join(" → ") : "—"}</td>
                              <td className="num">{fmt.conf(q.confidence)}</td>
                              <td className="num">{fmt.cost(q.total_cost_usd)}</td>
                              <td className="num">{fmt.seconds(q.total_latency_ms)}</td>
                              <td>{fmt.stopReason(q.stop_reason, q.cache_hit)}</td>
                            </tr>
                            {isOpen ? (
                              <tr className="events-row">
                                <td colSpan={8}>
                                  <table className="spec spec--compact">
                                    <thead>
                                      <tr>
                                        <th scope="col">Node</th>
                                        <th scope="col">Kind</th>
                                        <th scope="col">Model</th>
                                        <th scope="col" className="num">Tokens in</th>
                                        <th scope="col" className="num">Tokens out</th>
                                        <th scope="col" className="num">Cost</th>
                                        <th scope="col" className="num">Latency</th>
                                        <th scope="col" className="num">Confidence</th>
                                      </tr>
                                    </thead>
                                    <tbody>
                                      {(q.events ?? []).map((e) => (
                                        <tr key={e.event_id ?? e.node_id}>
                                          <th scope="row">
                                            <code>{e.node_id}</code>
                                            {e.error ? <div className="hint">Error: {e.error.slice(0, 120)}</div> : null}
                                          </th>
                                          <td>{e.kind}</td>
                                          <td>
                                            <code>{e.model ? modelName(e.model) : "—"}</code>
                                          </td>
                                          <td className="num">{e.tokens_in ?? 0}</td>
                                          <td className="num">{e.tokens_out ?? 0}</td>
                                          <td className="num">{fmt.cost(e.cost_usd ?? 0)}</td>
                                          <td className="num">{fmt.seconds(e.latency_ms ?? 0)}</td>
                                          <td className="num">{fmt.conf(e.confidence)}</td>
                                        </tr>
                                      ))}
                                    </tbody>
                                  </table>
                                </td>
                              </tr>
                            ) : null}
                          </Fragment>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              </div>
            ) : (
              <div className="empty">
                <p>No routed queries yet.</p>
                <p className="hint">
                  Send one from <a className="xref" href="#/bench">Section 2, Test bench</a>.
                </p>
              </div>
            )}
          </Division>

          <Division id="labels" head="Feedback labels" note="Latest label per query. They become training labels for the router.">
            {labels?.length ? (
              <div>
                <Caption num="Table 4-3">Labelled answers</Caption>
                <div className="table-wrap">
                  <table className="spec spec--compact">
                    <thead>
                      <tr>
                        <th scope="col">Time</th>
                        <th scope="col">Label</th>
                        <th scope="col">Query</th>
                        <th scope="col">Mode</th>
                        <th scope="col" className="num">Answering tier</th>
                      </tr>
                    </thead>
                    <tbody>
                      {labels.map((l) => (
                        <tr key={l.query_id}>
                          <td style={{ whiteSpace: "nowrap" }}>{fmt.clock(l.created_at)}</td>
                          <td>
                            <strong>{l.correct ? "✓ Correct" : "✗ Wrong"}</strong>
                          </td>
                          <td className="clip" title={l.query}>
                            {l.query}
                          </td>
                          <td>{l.mode}</td>
                          <td className="num">{l.cache_hit ? "cache" : (l.tier ?? "—")}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
            ) : (
              <div className="empty">
                <p>No labels yet.</p>
                <p className="hint">Mark an answer Correct or Wrong on the test bench; a wrong answer is also removed from the cache.</p>
              </div>
            )}
          </Division>
        </>
      ) : !error ? (
        <p className="hint">Reading telemetry…</p>
      ) : null}
    </>
  );
}
