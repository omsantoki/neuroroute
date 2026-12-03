import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import react from "@vitejs/plugin-react";
import { defineConfig, loadEnv, type Plugin } from "vite";

const REPO = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const RESULT_FILE = /^\d{8}T\d{6}Z\.json$/;

/** Serves the read-only files nginx serves under /data in docker compose. */
function repoData(): Plugin {
  const fixed: Record<string, string> = {
    "/data/demo_run.json": "scripts/demo_run.json",
    "/data/prices.yaml": "neuroroute/telemetry/prices.yaml",
  };
  const resultsDir = path.join(REPO, "benchmark", "results");
  return {
    name: "neuroroute-repo-data",
    configureServer(server) {
      server.middlewares.use((req, res, next) => {
        const url = (req.url ?? "").split("?")[0];
        const send = (status: number, type: string, body: string | Buffer) => {
          res.statusCode = status;
          res.setHeader("Content-Type", type);
          res.setHeader("Cache-Control", "no-store");
          res.end(body);
        };
        if (url in fixed) {
          const file = path.join(REPO, fixed[url]);
          if (!fs.existsSync(file)) return send(404, "text/plain", "not found");
          const type = url.endsWith(".json") ? "application/json" : "text/yaml";
          return send(200, type, fs.readFileSync(file));
        }
        if (url === "/data/results/") {
          // Same shape as nginx `autoindex_format json`.
          const names = fs.existsSync(resultsDir) ? fs.readdirSync(resultsDir) : [];
          const listing = names
            .filter((n) => RESULT_FILE.test(n))
            .map((name) => {
              const stat = fs.statSync(path.join(resultsDir, name));
              return { name, type: "file", mtime: stat.mtime.toUTCString(), size: stat.size };
            });
          return send(200, "application/json", JSON.stringify(listing));
        }
        if (url.startsWith("/data/results/")) {
          const name = url.slice("/data/results/".length);
          const file = path.join(resultsDir, name);
          if (!RESULT_FILE.test(name) || !fs.existsSync(file)) return send(404, "text/plain", "not found");
          return send(200, "application/json", fs.readFileSync(file));
        }
        next();
      });
    },
  };
}

export default defineConfig(({ mode }) => {
  // Only GATEWAY_API_KEY is taken from ../.env, and only into the proxy (never the bundle).
  const key = (process.env.GATEWAY_API_KEY ?? loadEnv(mode, REPO, "").GATEWAY_API_KEY ?? "").trim();
  const target = (process.env.NEUROROUTE_API_URL ?? "").trim() || "http://localhost:8000";
  return {
    plugins: [react(), repoData()],
    server: {
      port: 5173,
      proxy: {
        "/api": {
          target,
          changeOrigin: true,
          rewrite: (p) => p.replace(/^\/api/, ""),
          headers: key ? { Authorization: `Bearer ${key}` } : undefined,
          timeout: 180_000,
          proxyTimeout: 180_000,
        },
      },
    },
    test: { environment: "node", include: ["src/**/*.test.ts"] },
  };
});
