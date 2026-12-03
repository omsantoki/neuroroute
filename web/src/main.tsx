import { StrictMode, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { Shell } from "./components/Shell";
import { DataProvider } from "./data";
import { sectionById, sectionFromHash, type SectionId } from "./sections";
import { Appendix } from "./sections/Appendix";
import { Characteristics } from "./sections/Characteristics";
import { Log } from "./sections/Log";
import { Overview } from "./sections/Overview";
import { BenchProvider, TestBench } from "./sections/TestBench";
import "@fontsource-variable/archivo/wdth.css";
import "@fontsource-variable/eb-garamond/wght.css";
import "@fontsource-variable/eb-garamond/wght-italic.css";
import "@fontsource/fragment-mono/400.css";
import "./styles/manual.css";

const VIEWS: Record<SectionId, () => React.JSX.Element> = {
  overview: Overview,
  bench: TestBench,
  characteristics: Characteristics,
  log: Log,
  appendix: Appendix,
};

function App() {
  const [id, setId] = useState<SectionId>(() => sectionFromHash(window.location.hash));
  useEffect(() => {
    const onHash = () => setId(sectionFromHash(window.location.hash));
    window.addEventListener("hashchange", onHash);
    return () => window.removeEventListener("hashchange", onHash);
  }, []);
  const View = VIEWS[id];
  return (
    <Shell current={sectionById(id)}>
      <View />
    </Shell>
  );
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <DataProvider>
      <BenchProvider>
        <App />
      </BenchProvider>
    </DataProvider>
  </StrictMode>,
);
