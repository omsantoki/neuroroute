import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react";
import { api, ApiError, listResults, loadDemoRun, loadPricesText, loadResults } from "./lib/api";
import { parsePrices, type PriceTable } from "./lib/metrics";
import type { BenchmarkReport, DemoRun, Health } from "./lib/types";

interface DataState {
  health: Health | null;
  healthError: string | null;
  resultFiles: string[] | null; // newest first; null while loading
  resultsError: string | null;
  reports: Record<string, BenchmarkReport>;
  report: (name: string) => Promise<BenchmarkReport>;
  latest: BenchmarkReport | null;
  demo: DemoRun | null;
  prices: PriceTable | null;
  refreshHealth: () => void;
}

const DataContext = createContext<DataState | null>(null);

const message = (e: unknown) => (e instanceof ApiError || e instanceof Error ? e.message : String(e));

export function DataProvider({ children }: { children: ReactNode }) {
  const [health, setHealth] = useState<Health | null>(null);
  const [healthError, setHealthError] = useState<string | null>(null);
  const [resultFiles, setResultFiles] = useState<string[] | null>(null);
  const [resultsError, setResultsError] = useState<string | null>(null);
  const [reports, setReports] = useState<Record<string, BenchmarkReport>>({});
  const [demo, setDemo] = useState<DemoRun | null>(null);
  const [prices, setPrices] = useState<PriceTable | null>(null);

  const refreshHealth = useCallback(() => {
    api
      .health()
      .then((h) => {
        setHealth(h);
        setHealthError(null);
      })
      .catch((e) => {
        setHealth(null);
        setHealthError(message(e));
      });
  }, []);

  const report = useCallback(
    async (name: string) => {
      if (reports[name]) return reports[name];
      const loaded = await loadResults(name);
      setReports((r) => ({ ...r, [name]: loaded }));
      return loaded;
    },
    [reports],
  );

  useEffect(() => {
    refreshHealth();
    const timer = window.setInterval(refreshHealth, 30_000);
    listResults()
      .then(async (files) => {
        setResultFiles(files);
        if (files[0]) {
          const latest = await loadResults(files[0]);
          setReports((r) => ({ ...r, [files[0]]: latest }));
        }
      })
      .catch((e) => {
        setResultFiles([]);
        setResultsError(message(e));
      });
    loadDemoRun()
      .then(setDemo)
      .catch(() => setDemo({ runs: [] }));
    loadPricesText()
      .then((text) => setPrices(parsePrices(text)))
      .catch(() => setPrices(new Map()));
    return () => window.clearInterval(timer);
  }, [refreshHealth]);

  const latest = resultFiles?.[0] ? (reports[resultFiles[0]] ?? null) : null;

  return (
    <DataContext.Provider
      value={{ health, healthError, resultFiles, resultsError, reports, report, latest, demo, prices, refreshHealth }}
    >
      {children}
    </DataContext.Provider>
  );
}

export function useData(): DataState {
  const ctx = useContext(DataContext);
  if (!ctx) throw new Error("useData outside DataProvider");
  return ctx;
}

export function modelName(model?: string | null): string {
  if (!model) return "unset";
  return model.includes(":") ? model.slice(model.indexOf(":") + 1) : model;
}
