import { useEffect, useState } from "react";
import { CategoryTable, CostAccuracy, EscalationBars, LatencyRange } from "../components/charts";
import { Caption, Division, Errata, Footnotes, Punched } from "../components/ui";
import { useData } from "../data";
import * as fmt from "../lib/format";
import { headline, isNeuroRoute, metricsFor, splits, systemLabel } from "../lib/metrics";
import type { Analysis, BenchmarkReport } from "../lib/types";

export function Characteristics() {
  const { resultFiles, resultsError, report } = useData();
  const [file, setFile] = useState<string | null>(null);
  const [loaded, setLoaded] = useState<BenchmarkReport | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [split, setSplit] = useState("all");
  const [system, setSystem] = useState("neuroroute");
  const name = file ?? resultFiles?.[0] ?? null;

  useEffect(() => {
    if (!name) return;
    let live = true;
    report(name)
      .then((r) => live && (setLoaded(r), setError(null)))
      .catch((e) => live && setError(e instanceof Error ? e.message : String(e)));
    return () => {
      live = false;
    };
  }, [name, report]);

  const header = (
    <section className="hero hero--section" aria-labelledby="char-title" style={{ paddingBottom: 0 }}>
        <span className="numeral" aria-hidden="true">
          3
        </span>
      <h1 className="display display--section" id="char-title">
        Characteristics
      </h1>
      <p className="lede hero__text">
        Measured against fixed pipelines on held-out items. Every figure on this leaf is read from a results file in{" "}
        <code>benchmark/results/</code>.
      </p>
    </section>
  );

  if (resultFiles === null) return <>{header}<p className="hint">Loading the results list…</p></>;
  if (!resultFiles.length) {
    return (
      <>
        {header}
        <Division head="No results">
          <div className="empty">
            <p>{resultsError ? `The results list could not be read: ${resultsError}` : "No benchmark results yet."}</p>
            <p className="hint">
              Run <code>uv run python -m benchmark.datasets.build</code>, then{" "}
              <code>uv run python -m benchmark.run_eval --split test</code>.
            </p>
          </div>
        </Division>
      </>
    );
  }

  const splitNames = loaded ? splits(loaded) : ["all"];
  const metrics = loaded ? metricsFor(loaded, splitNames.includes(split) ? split : "all") : null;
  const ours = metrics ? Object.keys(metrics).filter(isNeuroRoute) : [];
  const selected = metrics && system in metrics ? system : (ours[0] ?? "neuroroute");
  const head = metrics ? headline(metrics, selected) : null;
  const meta = loaded?.meta;
  const n = metrics ? Object.values(metrics)[0]?.overall.n : 0;

  return (
    <>
      {header}
      <Division id="conditions" head="Test conditions">
        <div className="controls">
          <div style={{ minWidth: 240 }}>
            <label className="label" htmlFor="results-file">
              Results file
            </label>
            <select id="results-file" className="select" value={name ?? ""} onChange={(e) => setFile(e.target.value)}>
              {resultFiles.map((f, i) => (
                <option key={f} value={f}>
                  {f}
                  {i === 0 ? " (newest)" : ""}
                </option>
              ))}
            </select>
          </div>
          {splitNames.length > 1 ? (
            <Punched
              legend="Items"
              value={split}
              onChange={setSplit}
              options={splitNames.map((s) => ({ value: s, name: s === "all" ? "all" : `${s} split` }))}
            />
          ) : null}
          {ours.length > 1 ? (
            <Punched
              legend="NeuroRoute run"
              value={selected}
              onChange={setSystem}
              options={ours.map((s) => ({ value: s, name: systemLabel(s) }))}
            />
          ) : null}
        </div>
        {meta ? (
          <p className="meta-line">
            {n} items · run {fmt.timestamp(meta.timestamp)} · commit <code>{meta.commit ?? "n/a"}</code>
            {meta.judge_model ? (
              <>
                {" "}
                · open answers graded by <code>{String(meta.judge_model).replace(/^\w+:/, "")}</code>
              </>
            ) : null}
          </p>
        ) : null}
        {error ? <Errata title="Erratum: results file unreadable">{error}</Errata> : null}
      </Division>

      {metrics ? (
        <>
          <Division id="against" head="Against fixed large" note={`${systemLabel(selected)} vs always calling the tier 3 model`}>
            {head ? (
              <>
                <div className="col-2-3">
                  <p className="hero-figure" style={{ margin: 0 }}>
                    {head.cost_saving_pct >= 0 ? "−" : "+"}
                    {Math.abs(head.cost_saving_pct).toFixed(1)}%
                  </p>
                  <p className="lede" style={{ marginTop: 8 }}>
                    cost per query, for {Math.abs(head.accuracy_delta_pts).toFixed(1)} accuracy points{" "}
                    {head.accuracy_delta_pts >= 0 ? "more" : "fewer"}.
                  </p>
                </div>
                <div className="col-4-5">
                  <Caption num="Table 3-1">Characteristics, {n} items</Caption>
                  <div className="table-wrap"><table className="spec">
                    <thead>
                      <tr>
                        <th scope="col">Parameter</th>
                        <th scope="col" className="num">
                          {systemLabel(selected)}
                        </th>
                        <th scope="col" className="num">
                          Fixed large
                        </th>
                        <th scope="col" className="num">
                          Change
                        </th>
                      </tr>
                    </thead>
                    <tbody>
                      <tr>
                        <th scope="row">Cost per query</th>
                        <td className="num">{fmt.cost(head.avg_cost_usd)}</td>
                        <td className="num">{fmt.cost(head.baseline_avg_cost_usd)}</td>
                        <td className="num">{fmt.signed(-head.cost_saving_pct)}%</td>
                      </tr>
                      <tr>
                        <th scope="row">Accuracy</th>
                        <td className="num">{fmt.pct(head.accuracy)}</td>
                        <td className="num">{fmt.pct(head.baseline_accuracy)}</td>
                        <td className="num">{fmt.signed(head.accuracy_delta_pts)} pts</td>
                      </tr>
                      <tr>
                        <th scope="row">p50 latency</th>
                        <td className="num">{head.p50_latency_s.toFixed(2)} s</td>
                        <td className="num">{head.baseline_p50_latency_s.toFixed(2)} s</td>
                        <td className="num">{fmt.signed(head.p50_latency_change_pct, 0)}%</td>
                      </tr>
                      <tr>
                        <th scope="row">Escalated</th>
                        <td className="num">{fmt.pct(head.escalated_pct, 0)}</td>
                        <td className="num">0%</td>
                        <td className="num">—</td>
                      </tr>
                    </tbody>
                  </table></div>
                </div>
              </>
            ) : (
              <p className="hint">fixed_large is not in this results file, so there is nothing to compare against.</p>
            )}
          </Division>

          <Division id="curves" head="Typical performance">
            <div>
              <Caption num="Figure 3-1">Cost against accuracy; the line joins systems no cheaper system beats</Caption>
              <div className="figure__body">
                <CostAccuracy metrics={metrics} selected={selected} />
              </div>
            </div>
            <div className="span-2">
              <Caption num="Figure 3-2">Latency, median to 95th percentile</Caption>
              <div className="figure__body">
                <LatencyRange metrics={metrics} selected={selected} />
              </div>
            </div>
            <div className="span-2">
              <Caption num="Figure 3-3">Share of queries escalated past their start tier</Caption>
              <div className="figure__body">
                <EscalationBars metrics={metrics} selected={selected} />
              </div>
            </div>
          </Division>

          <Division id="categories" head="By category" note="Shading marks accuracy below 100%; darker is lower.">
            <div>
              <Caption num="Table 3-2">Accuracy per category</Caption>
              <CategoryTable metrics={metrics} selected={selected} />
            </div>
          </Division>

          {loaded?.analysis ? <AnalysisDivision analysis={loaded.analysis} selected={selected} /> : null}

          <Division id="systems" head="All systems">
            <div>
              <Caption num="Table 3-3">Overall results</Caption>
              <div className="table-wrap">
                <table className="spec">
                  <thead>
                    <tr>
                      <th scope="col">System</th>
                      <th scope="col" className="num">Accuracy</th>
                      <th scope="col" className="num">Avg cost</th>
                      <th scope="col" className="num">Total cost</th>
                      <th scope="col" className="num">p50</th>
                      <th scope="col" className="num">p95</th>
                      <th scope="col" className="num">Calls / item</th>
                      <th scope="col" className="num">Escalated</th>
                      <th scope="col" className="num">Errors</th>
                    </tr>
                  </thead>
                  <tbody>
                    {Object.entries(metrics).map(([s, m]) => {
                      const o = m.overall;
                      return (
                        <tr key={s} className={[isNeuroRoute(s) ? "is-ours" : "", s === selected ? "is-selected" : ""].join(" ")}>
                          <th scope="row">{systemLabel(s)}</th>
                          <td className="num">{fmt.pct(100 * o.accuracy)}</td>
                          <td className="num">{fmt.cost(o.avg_cost_usd)}</td>
                          <td className="num">{fmt.cost(o.total_cost_usd)}</td>
                          <td className="num">{fmt.seconds(o.p50_latency_ms)}</td>
                          <td className="num">{fmt.seconds(o.p95_latency_ms)}</td>
                          <td className="num">{o.avg_calls?.toFixed(2) ?? "—"}</td>
                          <td className="num">{fmt.pct(o.escalated_pct, 0)}</td>
                          <td className="num">{o.errors}</td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
              <Footnotes
                notes={[
                  <>The benchmark never uses the response cache, so these numbers measure routing alone.</>,
                  <>With {n} items one answer is {(100 / (n || 1)).toFixed(1)} points; treat differences of 2 to 3 points between modes with care.</>,
                  <>The learned router was trained on few items, most labelled “tier 1 is enough”; feedback labels are how it gets better data.</>,
                ]}
              />
            </div>
          </Division>
        </>
      ) : !error ? (
        <p className="hint">Loading {name}…</p>
      ) : null}
    </>
  );
}

/** Perfect router, confidence vs correctness and difficulty breakdown for one system. */
function AnalysisDivision({ analysis, selected }: { analysis: Analysis; selected: string }) {
  const perfect = analysis.oracle;
  const captured = analysis.saving_captured_pct?.[selected];
  const buckets = analysis.calibration?.[selected] ?? [];
  const byDifficulty = analysis.by_difficulty?.[selected] ?? {};
  const levels = Object.keys(byDifficulty).sort((a, b) => Number(a) - Number(b));
  if (!perfect && !buckets.length && !levels.length) return null;
  return (
    <Division id="checks" head="How good is the routing" note={`${systemLabel(selected)}, from this results file`}>
      {perfect ? (
        <div>
          <Caption num="Table 3-4">Against a perfect router</Caption>
          <p className="hint" style={{ marginTop: 0 }}>
            A perfect router sends each item to the cheapest fixed tier that answered it correctly:{" "}
            <strong>{fmt.pct(100 * perfect.accuracy)}</strong> at <strong>{fmt.cost(perfect.avg_cost_usd)}</strong> per query.
            {captured != null ? (
              <>
                {" "}
                {systemLabel(selected)} captures <strong>{fmt.pct(captured, 0)}</strong> of the saving it would make against
                always calling the tier 3 model.
              </>
            ) : null}
          </p>
        </div>
      ) : null}
      {buckets.length ? (
        <div>
          <Caption num="Table 3-5">Reported confidence against correctness</Caption>
          <div className="table-wrap">
            <table className="spec">
              <thead>
                <tr>
                  <th scope="col">Confidence</th>
                  <th scope="col" className="num">Answers</th>
                  <th scope="col" className="num">Correct</th>
                </tr>
              </thead>
              <tbody>
                {buckets.map((b) => (
                  <tr key={b.low}>
                    <th scope="row">
                      {b.low.toFixed(1)} to {b.high.toFixed(1)}
                    </th>
                    <td className="num">{b.n}</td>
                    <td className="num">{fmt.pct(100 * b.accuracy, 0)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      ) : null}
      {levels.length ? (
        <div>
          <Caption num="Table 3-6">By the analyzer's difficulty rating</Caption>
          <div className="table-wrap">
            <table className="spec">
              <thead>
                <tr>
                  <th scope="col">Difficulty</th>
                  <th scope="col" className="num">Items</th>
                  <th scope="col" className="num">Accuracy</th>
                  <th scope="col" className="num">Avg cost</th>
                  <th scope="col" className="num">p50</th>
                </tr>
              </thead>
              <tbody>
                {levels.map((level) => {
                  const o = byDifficulty[level];
                  return (
                    <tr key={level}>
                      <th scope="row">{level}</th>
                      <td className="num">{o.n}</td>
                      <td className="num">{fmt.pct(100 * o.accuracy)}</td>
                      <td className="num">{fmt.cost(o.avg_cost_usd)}</td>
                      <td className="num">{fmt.seconds(o.p50_latency_ms)}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </div>
      ) : null}
    </Division>
  );
}
