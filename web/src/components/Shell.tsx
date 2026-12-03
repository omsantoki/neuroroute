import { useEffect, useLayoutEffect, useRef, useState, type ReactNode } from "react";
import { modelName, useData } from "../data";
import { applyLeaf, leafTokens } from "../lib/leaf";
import { href, SECTIONS, type Section } from "../sections";

function Rail({ current }: { current: Section }) {
  return (
    <nav className="rail" aria-label="Manual sections">
      {SECTIONS.map((s) => (
        <a
          key={s.id}
          className="tab"
          href={href(s.id)}
          aria-current={s.id === current.id ? "page" : undefined}
          style={
            {
              "--hue": s.hue,
              "--on-hue": leafTokens(s.hue).onBoard,
              "--extent": s.extent,
            } as React.CSSProperties
          }
        >
          <span className="tab__label">
            <span className="tab__num">{s.n}</span>
            <span className="tab__name">{s.title}</span>
          </span>
        </a>
      ))}
    </nav>
  );
}

function Status() {
  const { health, healthError } = useData();
  const online = health !== null;
  const tiers = health ? ["tier1", "tier2", "tier3"].map((t) => modelName(health.models[t])).join(" · ") : "";
  return (
    <ul className="status" aria-label="Gateway status">
      <li>
        <span className="status__label">Gateway</span>
        <span className="status__value">
          <span className={`lamp${online ? "" : " lamp--off"}`} aria-hidden="true" />
          {online ? `online · v${health.version}` : healthError ? "offline" : "checking"}
        </span>
      </li>
      {health ? (
        <>
          <li>
            <span className="status__label">Telemetry</span>
            <span className="status__value">
              {health.telemetry}
            </span>
          </li>
          <li>
            <span className="status__label">Tiers 1 · 2 · 3</span>
            <span className="status__value">
              {tiers}
            </span>
          </li>
        </>
      ) : null}
    </ul>
  );
}

export function Shell({ current, children }: { current: Section; children: ReactNode }) {
  const { health } = useData();
  const [turning, setTurning] = useState(false);
  const first = useRef(true);

  useLayoutEffect(() => {
    applyLeaf(document.documentElement, current.hue);
    document.title = `${current.title} · NeuroRoute Reference`;
  }, [current]);

  useEffect(() => {
    if (first.current) {
      first.current = false;
      return;
    }
    window.scrollTo(0, 0);
    setTurning(true);
    const t = window.setTimeout(() => setTurning(false), 120);
    return () => window.clearTimeout(t);
  }, [current.id]);

  return (
    <div className="manual">
      <a className="skip-link" href="#content">
        Skip to content
      </a>
      <Rail current={current} />
      <div className={`leaf${turning ? " is-turning" : ""}`}>
        <span className="punch punch--1" aria-hidden="true" />
        <span className="punch punch--2" aria-hidden="true" />
        <span className="spine" aria-hidden="true">
          NeuroRoute reference manual · version {health?.version ?? "0.1.0"}
        </span>
        <div className="running-head">
          <span className="running-head__plate">
            {current.n} · {current.title}
          </span>
          <span>NeuroRoute reference</span>
        </div>
        <header className="masthead">
          <a className="wordmark" href={href("overview")} aria-label="NeuroRoute overview">
            <span className="wordmark__name">NEUROROUTE</span>
            <span className="wordmark__sub">
              Inference
              <br />
              gateway
            </span>
          </a>
          <Status />
        </header>
        <main id="content" tabIndex={-1}>
          {children}
        </main>
        <footer className="folio">
          <span>NeuroRoute reference manual</span>
          <span>
            Section {current.n} · {current.title}
          </span>
        </footer>
      </div>
    </div>
  );
}
