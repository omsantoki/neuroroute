import { describe, expect, it } from "vitest";
import { contrast, hexToRgb, INK, LEAF_TARGET_Y, leafTokens, luminance, MILK, over, solveLeafAlpha } from "./leaf";

const BOARDS = ["#f2c230", "#e8692a", "#4f9a3f", "#16979a", "#2747b8", "#6a47c2", "#8a4527"];

describe("leaf solver", () => {
  it.each(BOARDS)("lands the reading field in the luminance band on %s", (board) => {
    const alpha = solveLeafAlpha(board);
    const field = over(hexToRgb(MILK), alpha, hexToRgb(board));
    expect(luminance(field)).toBeGreaterThanOrEqual(LEAF_TARGET_Y - 0.002);
    expect(luminance(field)).toBeLessThan(LEAF_TARGET_Y + 0.01);
  });

  it("needs a denser leaf on a darker board", () => {
    expect(solveLeafAlpha("#2747b8")).toBeGreaterThan(solveLeafAlpha("#f2c230"));
  });

  it.each(BOARDS)("keeps body, secondary and rule contrast on %s", (board) => {
    const t = leafTokens(board);
    const field = hexToRgb(t.field);
    expect(contrast(hexToRgb(INK), field)).toBeGreaterThanOrEqual(12);
    expect(contrast(hexToRgb(t.ink2), field)).toBeGreaterThanOrEqual(5);
    expect(contrast(hexToRgb(t.rule), field)).toBeGreaterThanOrEqual(3);
    expect(contrast(hexToRgb(t.onBoard), hexToRgb(board))).toBeGreaterThanOrEqual(4.5);
  });
});
