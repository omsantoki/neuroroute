---
name: NeuroRoute Reference Manual
description: The gateway's frontend as a boxed-software reference manual open at a tabbed section.
colors:
  ink: "#171614"
  milk: "#fbfaf5"
  chrome-yellow: "#f2c230"
  oxide-orange: "#e8692a"
  grass: "#4f9a3f"
  teal: "#16979a"
  ultramarine: "#2747b8"
  violet: "#6a47c2"
  sienna: "#8a4527"
  vermilion: "#e0301e"
typography:
  display:
    fontFamily: "Archivo, 'Arial Narrow', sans-serif"
    fontSize: "clamp(2.75rem, 6.4vw, 5.75rem)"
    fontWeight: 800
    lineHeight: 0.92
    letterSpacing: "-0.01em"
    fontVariation: "'wdth' 72"
  headline:
    fontFamily: "Archivo, 'Arial Narrow', sans-serif"
    fontSize: "1.375rem"
    fontWeight: 700
    lineHeight: 1.1
    letterSpacing: "0.02em"
    fontVariation: "'wdth' 68"
  body:
    fontFamily: "'EB Garamond', Garamond, Georgia, serif"
    fontSize: "1.0625rem"
    fontWeight: 400
    lineHeight: 1.53
  label:
    fontFamily: "Archivo, sans-serif"
    fontSize: "0.75rem"
    fontWeight: 600
    letterSpacing: "0.08em"
  data:
    fontFamily: "Archivo, sans-serif"
    fontSize: "0.9375rem"
    fontWeight: 450
    fontFeature: "'tnum' 1"
  mono:
    fontFamily: "'Fragment Mono', ui-monospace, monospace"
    fontSize: "0.875rem"
rounded:
  none: "0px"
  tab: "0 10px 10px 0"
spacing:
  hairline: "1px"
  xs: "4px"
  sm: "8px"
  md: "16px"
  lg: "24px"
  xl: "40px"
  xxl: "72px"
components:
  button-primary:
    backgroundColor: "{colors.ink}"
    textColor: "{colors.milk}"
    rounded: "{rounded.none}"
    padding: "12px 18px"
  button-secondary:
    backgroundColor: "transparent"
    textColor: "{colors.ink}"
    rounded: "{rounded.none}"
    padding: "11px 17px"
  errata-slip:
    backgroundColor: "{colors.vermilion}"
    textColor: "{colors.milk}"
    rounded: "{rounded.none}"
    padding: "12px 16px"
---

# Design System: NeuroRoute Reference Manual

## Overview

**Creative North Star: "The manual lying open at a tabbed section"**

The frontend is a boxed-software reference manual. Each division (Overview, Test
bench, Characteristics, Log, Appendix) has a divider board in one full-strength hue
from the wheel. The board carries no marks. Every paragraph, figure and table sits on a
milk acetate leaf hinged a millimetre above it, punched twice at its bound edge. The
manual's extent runs down the fore edge as a stepped tab rail; the current tab extends
and becomes the board.

It is a demo surface for engineers and judges, so the manual voice is literal: figures
are numbered, tables have captions, caveats are footnotes, the part is specified
rather than sold.

**Key characteristics:**
- One hue per division, at full strength, owning the whole board.
- The leaf's alpha is solved at runtime so the reading field lands in the same
  luminance band on every board (`LEAF_TARGET_Y = 0.88` in `web/src/lib/leaf.ts`): it
  reads as milk, and the hue lives on the board, the tabs and the plates.
- Ply is the only rank: board, leaf, then pasted slips with one short hard shadow.
- Nothing eases or fades. Every change is a 90 ms two-frame step.

## Colors

Seven section hues at full strength, ink, milk, and vermilion held out for errata.

- **Chrome yellow** (`#f2c230`): Overview board.
- **Oxide orange** (`#e8692a`): Test bench board.
- **Grass** (`#4f9a3f`): Characteristics board.
- **Teal** (`#16979a`): Log board.
- **Ultramarine** (`#2747b8`): Appendix board.
- **Violet / sienna**: reserved for future divisions, in wheel order.
- **Vermilion** (`#e0301e`): errata slips (errors) only. Never a section hue, never a series.
- **Ink** (`#171614`) and **milk** (`#fbfaf5`): text and the acetate.

Secondary text is ink at reduced strength composited over the solved leaf, checked to
stay at or above 4.5:1. Text on a board uses ink or milk, whichever the solver picks.

Charts: NeuroRoute systems are ink-filled marks, fixed pipelines are hollow ink rings,
so identity never depends on hue; the board hue is never a data colour.

## Typography

**Display:** Archivo at `wdth` 72, weight 800, uppercase, for the one heading per leaf.
**Headline:** Archivo condensed (`wdth` 68), uppercase, hung in the margin column.
**Body:** EB Garamond 17/26 at a 62-character measure; the reading voice.
**Data and labels:** Archivo with tabular figures in tables and readings.
**Mono:** Fragment Mono for the machine voice only: node ids, model ids, code, keys.
**Section numeral:** Archivo `wdth` 62, weight 900, 7rem, reversed out of a board-hue
plate in the margin column of every section after the overview.

All three faces are self-hosted from `@fontsource` packages, so the demo works offline.

## Layout

A four-column grid with a fifth margin column on the left where section heads hang.
Width deals fewer columns: four, then two (below 1100 px), then one (below 680 px).
The leaf keeps 72 px between sections and 24 px inside them. The tab rail sits on the
fore (right) edge on wide screens and moves to the head edge below 900 px.

## Elevation & Depth

Flat plies. The leaf and pasted slips cast one short hard shadow along their cut side
(`3px 3px 0 rgb(23 22 20 / .2)`); nothing has a blurred ambient shadow. Punch holes
are circles of board colour with a 1 px inner shadow.

## Shapes

Square corners everywhere except the tabs, which are rounded on the fore edge only.
Rules are 1 px ink hairlines; table heads take a 2 px rule.

## Components

- **Tab rail:** one tab per division, height proportional to its extent (number of
  subsections), hue from the wheel. Tabs overlap 9 px down the fore edge, each casting a
  hard shadow on the next; the current tab is pulled out 14 px over the leaf's edge with a
  larger label. Below 900 px the rail runs along the head edge.
- **Running head:** the section name reversed out of a board-hue plate.
- **Ladder (Figure 1-1):** one rung per tier, tier 3 on top; each attempted rung shows
  confidence against the mode's bar (from `/health` thresholds) as an ink gauge with the
  bar as a tick. Selecting a query replays the climb, one rung per step.
- **Punched selector:** modes and pickers. Selected is a punched hole (board colour
  showing through), unselected a printed ring.
- **Buttons:** primary is ink with milk text; secondary is a 1 px ink outline; active
  inverts. Labels are uppercase Archivo with an arrow where the action moves on.
- **States:** disabled is face-down (hatched, no label contrast), pending is
  half-hinged (the slip rotated on its punched edge), error is a vermilion errata slip.
- **Figures and tables:** numbered per division (Figure 2-1, Table 3-2) with a caption
  line in Archivo; footnotes in the serif at 15 px.

## Do's and Don'ts

- Do keep every number traceable to the API or a results file.
- Do put caveats where the claim is, as footnotes.
- Don't use easing curves, fades or blur; the hinge is `steps(2)` at 90 ms.
- Don't put marks on the board; everything readable sits on the leaf.
- Don't use vermilion for anything but errata.
- Don't use mono as decoration; only for ids, code and keys.
