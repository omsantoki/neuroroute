export type SectionId = "overview" | "bench" | "characteristics" | "log" | "appendix";

export interface Section {
  id: SectionId;
  n: number;
  title: string;
  hue: string;
  /** Number of subsections: the tab's height on the rail is proportional to it. */
  extent: number;
}

// Hues in wheel order (DESIGN.md). Vermilion is held out for errata.
export const SECTIONS: Section[] = [
  { id: "overview", n: 1, title: "Overview", hue: "#f2c230", extent: 4 },
  { id: "bench", n: 2, title: "Test bench", hue: "#e8692a", extent: 5 },
  { id: "characteristics", n: 3, title: "Characteristics", hue: "#4f9a3f", extent: 5 },
  { id: "log", n: 4, title: "Log", hue: "#16979a", extent: 3 },
  { id: "appendix", n: 5, title: "Appendix", hue: "#2747b8", extent: 3 },
];

export const sectionById = (id: SectionId) => SECTIONS.find((s) => s.id === id)!;

export function sectionFromHash(hash: string): SectionId {
  const id = hash.replace(/^#\/?/, "").split("/")[0];
  return (SECTIONS.find((s) => s.id === id)?.id ?? "overview") as SectionId;
}

export const href = (id: SectionId) => `#/${id}`;
