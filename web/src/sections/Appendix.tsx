import { Caption, Division, Footnotes } from "../components/ui";
import { modelName, useData } from "../data";

const ENDPOINTS: [string, string, string][] = [
  ["GET", "/health", "Liveness, version, configured model per tier, enabled providers"],
  ["POST", "/route", "{query, use_cache, mode?} → answer, path, per-node cost, latency and confidence, escalations"],
  ["POST", "/route/upload", "Multipart: query, files (image, audio or PDF), mode?; never cached"],
  ["POST", "/v1/chat/completions", "OpenAI-compatible chat completions, plain and streaming"],
  ["GET", "/v1/models", "neuroroute, neuroroute-cheap, neuroroute-balanced, neuroroute-best"],
  ["POST", "/feedback", "{query_id, correct, comment?}; a wrong answer is evicted from the cache"],
  ["GET", "/feedback", "Latest label per query with its text, mode, path and answering tier"],
  ["GET", "/telemetry/recent", "Most recent routed queries with their node events"],
];

const PYTHON = `from openai import OpenAI

client = OpenAI(base_url="http://localhost:8000/v1", api_key="unused")
reply = client.chat.completions.create(
    model="neuroroute",
    messages=[{"role": "user", "content": "What is the capital of Australia?"}],
)
print(reply.choices[0].message.content)
print(reply.model_extra["neuroroute"]["cost_usd"])`;

const CURL = `curl -s http://localhost:8000/route \\
  -H 'Content-Type: application/json' \\
  -d '{"query": "What is 15% of 240?"}'`;

export function Appendix() {
  const { health } = useData();
  const models = health?.models ?? {};
  const roles: [string, string][] = [
    ["tier1", "Tier 1 · cheapest"],
    ["tier2", "Tier 2 · mid-size"],
    ["tier3", "Tier 3 · flagship"],
    ["verifier", "Verifier"],
    ["vision", "Vision"],
    ["embedding", "Embeddings"],
  ];
  return (
    <>
      <section className="hero hero--section" aria-labelledby="app-title" style={{ paddingBottom: 0 }}>
        <span className="numeral" aria-hidden="true">
          5
        </span>
        <h1 className="display display--section" id="app-title">
          Appendix
        </h1>
        <p className="lede hero__text">How to reach the gateway from code, what it is configured with, and the limits it enforces.</p>
      </section>

      <Division id="client" head="From an OpenAI client" note="Send the query; the router picks the path.">
        <div className="span-2">
          <Caption num="Listing 5-1">Python, any OpenAI SDK</Caption>
          <pre className="code-block">
            <code>{PYTHON}</code>
          </pre>
        </div>
        <div className="span-2">
          <Caption num="Listing 5-2">The native route endpoint</Caption>
          <pre className="code-block">
            <code>{CURL}</code>
          </pre>
          <p className="hint" style={{ marginTop: 14 }}>
            Use <code>neuroroute</code>: the gateway rates each query and picks the models, tools and checks itself. The optional{" "}
            <code>mode</code> field and the <code>neuroroute-cheap</code> / <code>-best</code> names remain for existing clients
            that want a different cost/quality bar. Sampling options are ignored because the router chooses the models; tool calling and <code>n &gt; 1</code> return 400. Each response carries a <code>neuroroute</code> field
            with the query id, cost, confidence, escalations and path.
          </p>
        </div>
      </Division>

      <Division id="models" head="Configured models" note={health ? "Read from /health." : "The gateway is not reachable."}>
        <div className="span-2">
          <Caption num="Table 5-1">Models by role</Caption>
          <table className="spec">
            <thead>
              <tr>
                <th scope="col">Role</th>
                <th scope="col">Model</th>
              </tr>
            </thead>
            <tbody>
              {roles.map(([key, label]) => (
                <tr key={key}>
                  <th scope="row">{label}</th>
                  <td>
                    <code>{modelName(models[key])}</code>
                  </td>
                </tr>
              ))}
              <tr>
                <th scope="row">Web lookup</th>
                <td>
                  <code>{health?.providers.tavily ? "tavily" : health?.providers.wikipedia ? "wikipedia" : "off"}</code>
                </td>
              </tr>
            </tbody>
          </table>
        </div>
        <div className="span-2">
          <Caption num="Table 5-2">Default limits</Caption>
          <table className="spec">
            <thead>
              <tr>
                <th scope="col">Setting</th>
                <th scope="col" className="num">Default</th>
              </tr>
            </thead>
            <tbody>
              <tr>
                <th scope="row">
                  <code>MAX_COST_PER_QUERY_USD</code>
                </th>
                <td className="num">$0.05</td>
              </tr>
              <tr>
                <th scope="row">
                  <code>MAX_LATENCY_MS</code>
                </th>
                <td className="num">30,000 ms</td>
              </tr>
              <tr>
                <th scope="row">
                  <code>MAX_UPLOAD_MB</code>
                </th>
                <td className="num">10 MB</td>
              </tr>
              <tr>
                <th scope="row">
                  <code>CACHE_SIMILARITY_THRESHOLD</code>
                </th>
                <td className="num">0.95</td>
              </tr>
              <tr>
                <th scope="row">
                  <code>CACHE_TTL_S</code>
                </th>
                <td className="num">7 days</td>
              </tr>
            </tbody>
          </table>
          <Footnotes notes={[<>These are the defaults; your <code>.env</code> may set others. Each query gets its own budget from its difficulty, mode and risk, never above these caps; at its budget the route returns the best answer it already has.</>]} />
        </div>
      </Division>

      <Division id="endpoints" head="Endpoints">
        <div>
          <Caption num="Table 5-3">Gateway API</Caption>
          <div className="table-wrap">
            <table className="spec">
              <thead>
                <tr>
                  <th scope="col">Method</th>
                  <th scope="col">Path</th>
                  <th scope="col">Description</th>
                </tr>
              </thead>
              <tbody>
                {ENDPOINTS.map(([method, path, desc]) => (
                  <tr key={`${method} ${path}`}>
                    <td>{method}</td>
                    <th scope="row">
                      <code>{path}</code>
                    </th>
                    <td style={{ fontFamily: "var(--font-body)" }}>{desc}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <Footnotes
            notes={[
              <>
                With <code>GATEWAY_API_KEY</code> set, every endpoint except <code>/health</code> needs{" "}
                <code>Authorization: Bearer &lt;key&gt;</code>. This frontend's proxy adds it, so the browser never holds the key.
              </>,
              <>
                MCP: <code>python -m neuroroute.mcp_server</code> (or the <code>mcp</code> compose profile) serves{" "}
                <code>route_query(query, mode)</code> at <code>/mcp</code>.
              </>,
            ]}
          />
        </div>
      </Division>
    </>
  );
}
