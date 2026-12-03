// The acetate leaf over a section board. Its alpha is solved per board so the
// composited reading field always lands in the same luminance band, then derived
// inks are checked against that field for contrast.

export type RGB = [number, number, number];

export const INK = "#171614";
export const MILK = "#fbfaf5";
/** Relative luminance the reading field is solved to. */
export const LEAF_TARGET_Y = 0.88;

export function hexToRgb(hex: string): RGB {
  const h = hex.replace("#", "");
  const full = h.length === 3 ? h.split("").map((c) => c + c).join("") : h;
  return [0, 2, 4].map((i) => parseInt(full.slice(i, i + 2), 16)) as RGB;
}

export function rgbToHex([r, g, b]: RGB): string {
  return "#" + [r, g, b].map((v) => Math.round(Math.min(255, Math.max(0, v))).toString(16).padStart(2, "0")).join("");
}

const linear = (c: number) => {
  const s = c / 255;
  return s <= 0.04045 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
};

export function luminance([r, g, b]: RGB): number {
  return 0.2126 * linear(r) + 0.7152 * linear(g) + 0.0722 * linear(b);
}

export function contrast(a: RGB, b: RGB): number {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
}

/** Source-over in sRGB space, as browsers composite. */
export function over(top: RGB, alpha: number, bottom: RGB): RGB {
  return top.map((t, i) => alpha * t + (1 - alpha) * bottom[i]) as RGB;
}

export const mix = (a: RGB, b: RGB, t: number): RGB => over(b, t, a);

/** Smallest leaf alpha whose composite over `board` reaches `targetY` (binary search). */
export function solveLeafAlpha(board: string, leaf = MILK, targetY = LEAF_TARGET_Y): number {
  const B = hexToRgb(board);
  const L = hexToRgb(leaf);
  if (luminance(B) >= targetY) return 0;
  if (luminance(L) <= targetY) return 1;
  let lo = 0;
  let hi = 1;
  for (let i = 0; i < 24; i++) {
    const mid = (lo + hi) / 2;
    if (luminance(over(L, mid, B)) < targetY) lo = mid;
    else hi = mid;
  }
  return hi;
}

/** Largest t in [0, max] such that mix(ink, toward, t) keeps `min` contrast on `field`. */
function strongestMix(ink: RGB, toward: RGB, field: RGB, min: number, max = 1): RGB {
  let lo = 0;
  let hi = max;
  for (let i = 0; i < 20; i++) {
    const mid = (lo + hi) / 2;
    if (contrast(mix(ink, toward, mid), field) >= min) lo = mid;
    else hi = mid;
  }
  return mix(ink, toward, lo);
}

export interface LeafTokens {
  alpha: number;
  field: string; // the composited reading surface
  onBoard: string; // ink or milk, whichever reads on the bare board
  ink2: string; // secondary text, tinted from the board hue, >= 5:1 on the field
  rule: string; // hairlines and UI borders, >= 3:1 on the field
  wash: string; // the faintest tint of the board on the field (row hover, table stripes)
}

export function leafTokens(board: string): LeafTokens {
  const B = hexToRgb(board);
  const ink = hexToRgb(INK);
  const milk = hexToRgb(MILK);
  const alpha = solveLeafAlpha(board);
  const field = over(milk, alpha, B);
  const onBoard = contrast(ink, B) >= contrast(milk, B) ? INK : MILK;
  // Tint secondary inks from the board hue pulled toward ink, never a neutral gray.
  const toward = mix(B, ink, 0.25);
  return {
    alpha,
    field: rgbToHex(field),
    onBoard,
    ink2: rgbToHex(strongestMix(ink, toward, field, 5.2, 0.85)),
    rule: rgbToHex(strongestMix(ink, toward, field, 3.2, 0.9)),
    wash: rgbToHex(mix(field, B, 0.16)),
  };
}

export function applyLeaf(root: HTMLElement, board: string): void {
  const t = leafTokens(board);
  root.style.setProperty("--board", board);
  root.style.setProperty("--leaf-alpha", t.alpha.toFixed(4));
  root.style.setProperty("--field", t.field);
  root.style.setProperty("--on-board", t.onBoard);
  root.style.setProperty("--ink-2", t.ink2);
  root.style.setProperty("--rule", t.rule);
  root.style.setProperty("--wash", t.wash);
}
