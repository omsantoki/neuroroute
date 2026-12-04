import DOMPurify from "dompurify";
import { marked } from "marked";
import { createContext, useContext, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { Pipeline } from "../components/Pipeline";
import { RouteDiagram } from "../components/RouteDiagram";
import { Arrow, Caption, Check, Division, Errata } from "../components/ui";
import { modelName, useData } from "../data";
import { api, ApiError } from "../lib/api";
import * as fmt from "../lib/format";
import { headline } from "../lib/metrics";
import { nodeTier } from "../lib/routeDag";
import { type Mode, type RouteResult } from "../lib/types";

const LATENCY_CAP_MS = 30_000; // MAX_LATENCY_MS default
const ACCEPT = "image/png,image/jpeg,image/gif,image/webp,audio/*,.mp3,.wav,.m4a,.ogg,.flac,application/pdf";
// The gateway decides each route; the bench always sends the default policy.
const ROUTE_MODE: Mode = "balanced";

interface BenchState {
  query: string;
  useCache: boolean;
  files: File[];
  result: RouteResult | null;
  error: string | null;
  pending: { startedAt: number; uploads: boolean } | null;
  feedback: Record<string, string>;
}

const initial: BenchState = {
  query: "",
  useCache: true,
  files: [],
  result: null,
  error: null,
  pending: null,
  feedback: {},
};

type Bench = [BenchState, (patch: Partial<BenchState>) => void, AbortController | null, (c: AbortController | null) => void];
const BenchContext = createContext<Bench | null>(null);

export function BenchProvider({ children }: { children: ReactNode }) {
  const [state, setState] = useState(initial);
  const [controller, setController] = useState<AbortController | null>(null);
  const update = (patch: Partial<BenchState>) => setState((s) => ({ ...s, ...patch }));
  return <BenchContext.Provider value={[state, update, controller, setController]}>{children}</BenchContext.Provider>;
}

const useBench = () => useContext(BenchContext)!;

function Markdown({ text }: { text: string }) {
  const html = useMemo(() => DOMPurify.sanitize(marked.parse(text, { async: false, gfm: true, breaks: false }) as string), [text]);
  return <div className="answer" dangerouslySetInnerHTML={{ __html: html }} />;
}

function Elapsed({ startedAt, uploads }: { startedAt: number; uploads: boolean }) {
  const [now, setNow] = useState(Date.now());
  useEffect(() => {
    const t = window.setInterval(() => setNow(Date.now()), 100);
    return () => window.clearInterval(t);
  }, []);
  const ms = now - startedAt;
  return (
    <div className="pending" aria-live="off">
      <span className="pending__clock">{(ms / 1000).toFixed(1)} s</span>
      <div className="meter" aria-hidden="true">
        <span style={{ width: `${Math.min(100, (100 * ms) / LATENCY_CAP_MS)}%` }} />
      </div>
      <span className="hint" style={{ margin: 0 }}>
        of the 30 s default latency cap{uploads ? ", plus attachment conversion" : ""}. Balanced and best sample twice and verify
        before answering.
      </span>
    </div>
  );
}

function Feedback({ queryId }: { queryId: string }) {
  const [state, update] = useBench();
  const [error, setError] = useState<string | null>(null);
  const [sending, setSending] = useState(false);
  const sent = state.feedback[queryId];
  const send = async (correct: boolean) => {
    setSending(true);
    setError(null);
    try {
      const reply = await api.feedback(queryId, correct);
      let message = `Recorded as ${correct ? "correct" : "wrong"}. Labels feed scripts/retrain_router.py.`;
      if (reply.cache_evicted) message += " The cached answer was removed, so the next request is routed again.";
      update({ feedback: { ...state.feedback, [queryId]: message } });
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setSending(false);
    }
  };
  return (
    <div className="feedback">
      {sent ? (
        <p role="status">{sent}</p>
      ) : (
        <>
          <p>Was this answer correct?</p>
          <div className="actions">
            <button className="btn btn--small" disabled={sending} onClick={() => send(true)}>
              <span>Correct</span>
            </button>
            <button className="btn btn--small" disabled={sending} onClick={() => send(false)}>
              <span>Wrong</span>
            </button>
          </div>
        </>
      )}
      {error ? <Errata title="Feedback not recorded">{error}</Errata> : null}
    </div>
  );
}

function Result({ result }: { result: RouteResult }) {
  const stopped = fmt.stopReason(result.stop_reason, result.cache_hit);
  const p = result.profile;
  return (
    <>
      <Division id="pipeline" head="Pipeline" note="This route, stage by stage, in the SNH-AI-02 architecture.">
        <Pipeline result={result} />
      </Division>

      <Division id="readings" head="Readings" note={`Automatic routing · query ${fmt.shortId(result.query_id)}`}>
        <dl className="readings">
          <div>
            <dt>Confidence</dt>
            <dd>{fmt.conf(result.confidence)}</dd>
          </div>
          <div>
            <dt>Cost</dt>
            <dd>{fmt.cost(result.total_cost_usd)}</dd>
          </div>
          <div>
            <dt>Latency</dt>
            <dd>{fmt.seconds(result.total_latency_ms)}</dd>
          </div>
          <div>
            <dt>Escalations</dt>
            <dd>{result.escalations}</dd>
          </div>
          <div>
            <dt>Stopped</dt>
            <dd>{stopped}</dd>
          </div>
        </dl>
        {result.cache_hit ? (
          <p className="notice">
            <strong>Cache hit</strong>
            This is the stored answer of query <code>{fmt.shortId(result.cached_from)}</code>. No model was called. Untick
            “Use the cache” to watch the real path.
          </p>
        ) : null}
        {result.notes?.length ? (
          <ul className="hint" style={{ margin: 0, paddingLeft: 18 }}>
            {result.notes.map((n, i) => (
              <li key={i}>{n}</li>
            ))}
          </ul>
        ) : null}
      </Division>

      <Division id="answer" head="Answer">
        <div className="slip">
          {result.answer.trim() ? <Markdown text={result.answer} /> : <p className="hint">The gateway returned no answer.</p>}
          <Feedback queryId={result.query_id} />
        </div>
      </Division>

      <Division id="execution" head="Execution" wide note="Left to right in execution order. Hover or focus a block for its readings; scroll sideways when the route is long.">
        <div>
          <Caption num="Figure 2-1">Execution diagram of this route</Caption>
          <div className="figure__body">
            <RouteDiagram result={result} />
          </div>
        </div>
        <div>
          <Caption num="Table 2-2">Nodes, in execution order</Caption>
          <div className="table-wrap">
            <table className="spec spec--compact">
              <thead>
                <tr>
                  <th scope="col">Node</th>
                  <th scope="col">Kind</th>
                  <th scope="col">Model</th>
                  <th scope="col" className="num">Tier</th>
                  <th scope="col" className="num">Tokens in</th>
                  <th scope="col" className="num">Tokens out</th>
                  <th scope="col" className="num">Cost</th>
                  <th scope="col" className="num">Latency</th>
                  <th scope="col" className="num">Confidence</th>
                </tr>
              </thead>
              <tbody>
                {result.nodes.map((n) => (
                  <tr key={n.node_id}>
                    <th scope="row">
                      <code>{n.node_id}</code>
                      {n.error ? <div className="hint">Error: {n.error.slice(0, 140)}</div> : null}
                    </th>
                    <td>{n.kind}</td>
                    <td>
                      <code>{n.model ? modelName(n.model) : "—"}</code>
                    </td>
                    <td className="num">{nodeTier(n.node_id) ?? "—"}</td>
                    <td className="num">{(n.tokens_in ?? 0).toLocaleString()}</td>
                    <td className="num">{(n.tokens_out ?? 0).toLocaleString()}</td>
                    <td className="num">{fmt.cost(n.cost_usd ?? 0)}</td>
                    <td className="num">{fmt.seconds(n.latency_ms ?? 0)}</td>
                    <td className="num">{fmt.conf(n.confidence)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
        {result.attempts.length ? (
          <div className="span-2">
            <Caption num="Table 2-3">Attempts</Caption>
            <table className="spec spec--compact">
              <thead>
                <tr>
                  <th scope="col">Tier</th>
                  <th scope="col">Model</th>
                  <th scope="col" className="num">Confidence</th>
                  <th scope="col" className="num">Cost</th>
                  <th scope="col" className="num">Latency</th>
                </tr>
              </thead>
              <tbody>
                {result.attempts.map((a, i) => (
                  <tr key={i}>
                    <th scope="row">{a.tier}</th>
                    <td>
                      <code>{modelName(a.model)}</code>
                      {a.error ? <div className="hint">Error: {a.error.slice(0, 120)}</div> : null}
                    </td>
                    <td className="num">{fmt.conf(a.confidence)}</td>
                    <td className="num">{fmt.cost(a.cost_usd)}</td>
                    <td className="num">{fmt.seconds(a.latency_ms)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : null}
        {p ? (
          <div className="span-2">
            <Caption num="Table 2-4">Query profile</Caption>
            <dl className="dl">
              <dt>Difficulty</dt>
              <dd>{p.difficulty} of 5</dd>
              <dt>Task type</dt>
              <dd>{p.task_type}</dd>
              <dt>Modality</dt>
              <dd>{p.modality.join(", ")}</dd>
              <dt>Retrieval</dt>
              <dd>{p.needs_retrieval ? "needed" : "not needed"}</dd>
              <dt>Tools</dt>
              <dd>{p.needs_tools.length ? p.needs_tools.join(", ") : "none"}</dd>
              <dt>Profiled by</dt>
              <dd>{p.source}</dd>
              <dt>Suggested tier</dt>
              <dd>{p.suggested_tier ?? "policy default"}</dd>
            </dl>
          </div>
        ) : null}
      </Division>
    </>
  );
}

export function TestBench() {
  const { demo, latest, healthError } = useData();
  const [state, update, controller, setController] = useBench();
  const fileInput = useRef<HTMLInputElement>(null);
  const textarea = useRef<HTMLTextAreaElement>(null);
  const [empty, setEmpty] = useState(false);
  const runs = demo?.runs ?? [];
  const recorded = runs.find((r) => r.query === state.query);

  const benchmark = latest ? headline(latest.metrics, "neuroroute") : null;

  const run = async () => {
    const query = state.query.trim();
    if (!query) {
      setEmpty(true);
      textarea.current?.focus();
      return;
    }
    setEmpty(false);
    const c = new AbortController();
    setController(c);
    update({ pending: { startedAt: Date.now(), uploads: state.files.length > 0 }, error: null, result: null });
    try {
      const result = await api.route(query, ROUTE_MODE, state.useCache, state.files, c.signal);
      update({ result, pending: null });
    } catch (e) {
      if (c.signal.aborted) update({ pending: null, error: null });
      else update({ pending: null, error: e instanceof ApiError || e instanceof Error ? e.message : String(e) });
    } finally {
      setController(null);
    }
  };

  return (
    <>
      <section className="hero hero--section" aria-labelledby="bench-title" style={{ paddingBottom: 0 }}>
        <span className="numeral" aria-hidden="true">
          2
        </span>
        <h1 className="display display--section" id="bench-title">
          Test bench
        </h1>
        <p className="lede hero__text">
          Feed the gateway a query and read what it did: where it started, whether it climbed, what every node cost.
        </p>
      </section>

      <Division id="input" head="Input" note="⌘/Ctrl + Enter routes the query.">
        <form
          className="bench-form"
          onSubmit={(e) => {
            e.preventDefault();
            void run();
          }}
        >
          {runs.length ? (
            <div className="span-2" style={{ gridColumn: "1 / span 2" }}>
              <label className="label" htmlFor="recorded">
                Recorded queries
              </label>
              <select
                id="recorded"
                className="select"
                value={recorded ? recorded.query : ""}
                onChange={(e) => update({ query: e.target.value, error: null })}
              >
                <option value="">Type your own below</option>
                {runs.map((r) => (
                  <option key={r.query} value={r.query}>
                    {r.query.length > 80 ? `${r.query.slice(0, 80)}…` : r.query}
                  </option>
                ))}
              </select>
              {recorded ? (
                <p className="hint">
                  Recorded answer: served from the cache at $0 once <code>scripts/demo_seed.py load</code> has run.
                </p>
              ) : null}
            </div>
          ) : null}
          <div>
            <label className="label" htmlFor="query">
              Query
            </label>
            <textarea
              id="query"
              ref={textarea}
              className="textarea"
              value={state.query}
              placeholder="Ask anything: a fact, a proof, a function to write, a question about an attached PDF…"
              aria-describedby={empty ? "query-empty" : undefined}
              onChange={(e) => {
                update({ query: e.target.value });
                if (e.target.value.trim()) setEmpty(false);
              }}
              onKeyDown={(e) => {
                if (e.key === "Escape" && state.pending) controller?.abort();
                if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) {
                  e.preventDefault();
                  void run();
                }
              }}
            />
            {empty ? (
              <p className="hint" id="query-empty" role="status">
                Type a query, or pick one of the recorded queries above.
              </p>
            ) : null}
          </div>
          <div style={{ gridColumn: "1 / span 3" }}>
            <span className="label">Routing</span>
            <p className="hint" style={{ marginTop: 0 }}>
              Automatic. The gateway rates the query's difficulty and risk, picks the model, tools and checks, and moves
              up a tier only when it is not confident.
              {benchmark ? (
                <>
                  {" "}
                  Benchmark: {fmt.pct(benchmark.accuracy)} accurate, {fmt.cost(benchmark.avg_cost_usd)} per query,{" "}
                  {fmt.pct(benchmark.escalated_pct, 0)} escalated.
                </>
              ) : null}
            </p>
          </div>
          <div style={{ gridColumn: "4 / -1", alignSelf: "end" }}>
            <Check
              checked={state.useCache && state.files.length === 0}
              onChange={(useCache) => update({ useCache })}
              note={state.files.length ? "Uploads are never cached." : "Exact repeats and paraphrases cost $0."}
            >
              Use the cache
            </Check>
          </div>
          <div>
            <span className="label" id="files-label">
              Attachments
            </span>
            <label className="file-pick">
              <input
                ref={fileInput}
                type="file"
                multiple
                accept={ACCEPT}
                aria-labelledby="files-label"
                onChange={(e) => {
                  update({ files: [...state.files, ...Array.from(e.target.files ?? [])] });
                  e.target.value = "";
                }}
              />
              <span className="btn btn--small" aria-hidden="true">
                Attach image, audio or PDF
              </span>
            </label>
            {state.files.length ? (
              <ul className="files">
                {state.files.map((f, i) => (
                  <li key={`${f.name}-${i}`}>
                    {f.name}
                    <button
                      type="button"
                      className="btn btn--small"
                      style={{ minHeight: 26, padding: "0 8px" }}
                      aria-label={`Remove ${f.name}`}
                      onClick={() => update({ files: state.files.filter((_, j) => j !== i) })}
                    >
                      <span>×</span>
                    </button>
                  </li>
                ))}
              </ul>
            ) : null}
          </div>
          <div className="actions">
            {state.pending ? (
              <button type="button" className="btn" onClick={() => controller?.abort()}>
                <span>Cancel</span>
              </button>
            ) : (
              <button type="submit" className="btn btn--primary">
                <span>Route query</span> <Arrow />
              </button>
            )}
            {healthError ? <span className="hint">The gateway looks offline: {healthError}</span> : null}
          </div>
          {state.error ? (
            <Errata title="Erratum: the route did not complete">{state.error}</Errata>
          ) : null}
        </form>
      </Division>

      {state.pending ? (
        <Division id="readings" head="Readings" note="Automatic routing">
          <div className="slip is-pending" role="status" aria-label="Routing in progress">
            <p className="label" style={{ margin: "0 0 6px" }}>
              Routing…
            </p>
            <Elapsed startedAt={state.pending.startedAt} uploads={state.pending.uploads} />
          </div>
        </Division>
      ) : state.result ? (
        <Result result={state.result} />
      ) : null}
    </>
  );
}
