import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

import { SERIES_COLORS, seriesColor } from "../seriesColors";
import { STRATEGY_DEFS } from "../strategies";

const css = readFileSync("src/index.css", "utf-8");

/** The HSL triple a colour token resolves to in the light (first) or dark (second) theme. */
function resolve(colour: string, theme: 0 | 1): string {
  const token = colour.match(/--[\w-]+/)?.[0];
  return [...css.matchAll(new RegExp(`^\\s*${token}:\\s*([^;]+);`, "gm"))][theme][1];
}

describe("series colours", () => {
  it("gives the smart score its own yellow, never a hue another series uses", () => {
    expect(seriesColor("smart_score")).toBe("hsl(var(--chart-8))");
    const others = Object.entries(SERIES_COLORS)
      .filter(([id]) => id !== "smart_score")
      .map(([, colour]) => colour);
    expect(others).not.toContain(seriesColor("smart_score"));
  });

  it.each([
    ["light", 0],
    ["dark", 1],
  ] as const)("draws no two strategies in the same colour in the %s theme", (_name, theme) => {
    const drawn = STRATEGY_DEFS.map((s) => resolve(seriesColor(s.id), theme));
    expect(new Set(drawn).size).toBe(STRATEGY_DEFS.length);
  });
});
