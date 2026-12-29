import type { NumericStockKey, StockQuarterAnalysis } from "./dataService";
import { sortAnalysisRows } from "./analysisSort";
import { withSmartScores } from "./smartScore";
import type { StrategyDef } from "./strategies";

export interface ScreenHolding {
  ticker: string;
  company: string;
  /** Share of the strategy's portfolio (sums to 1.0 across holdings). */
  weight: number;
  /** Quarter-over-quarter change in aggregate shares held (%); 0 for new positions. */
  deltaPct: number;
  /** True when every holder opened the position this quarter (delta was Infinity). */
  isNew: boolean;
}

/**
 * Reconstruct a strategy's screen for one quarter, client-side, mirroring the
 * Python `select_screen` (filter → rank → top-N) and weighting by the
 * strategy's weight field (average portfolio weight unless it says otherwise). Composition only — no prices/returns.
 *
 * The selection PARAMETERS come from the shared `StrategyDef` (pinned to the
 * Python specs by the strategies guard test); only the small filter/sort
 * algorithm is reimplemented here (no financial figures, so no drift risk).
 */
export function selectStrategyScreen(
  rows: StockQuarterAnalysis[],
  def: StrategyDef,
  minHolders: number,
): ScreenHolding[] {
  const key = def.sortKey;
  let arr = def.minHolders ? rows.filter((r) => r.holderCount >= minHolders) : rows;
  if (def.excludeInfiniteDelta) arr = arr.filter((r) => Number.isFinite(r.delta));
  // The sign constraint applies to the ranking metric (matches Python select_screen).
  if (def.deltaSign === "positive") arr = arr.filter((r) => (r[key] ?? NaN) > 0);
  else if (def.deltaSign === "negative") arr = arr.filter((r) => (r[key] ?? NaN) < 0);

  arr = sortAnalysisRows(arr, key, def.ascending ? "asc" : "desc");

  if (def.capped && def.topN != null) arr = arr.slice(0, def.topN);

  return toScreenHoldings(arr, def.weightKey);
}

/**
 * Reconstruct the backtest-only smart-score screen for one quarter: rank by
 * the institutional score core (mirror of the Python engine's derivation) and
 * take the top N, weighted like every other strategy.
 */
export function selectSmartScoreScreen(rows: StockQuarterAnalysis[], topN = 30): ScreenHolding[] {
  const ranked = sortAnalysisRows(withSmartScores(rows), "smartScore", "desc").slice(0, topN);
  return toScreenHoldings(ranked);
}

function toScreenHoldings(
  arr: StockQuarterAnalysis[],
  weightKey: NumericStockKey = "avgPortfolioPct",
): ScreenHolding[] {
  const weightOf = (r: StockQuarterAnalysis) => r[weightKey] || 0;
  const total = arr.reduce((sum, r) => sum + weightOf(r), 0);
  if (total <= 0) return [];
  return arr.map((r) => ({
    ticker: r.ticker,
    company: r.company,
    weight: weightOf(r) / total,
    deltaPct: Number.isFinite(r.delta) ? r.delta : 0,
    isNew: !Number.isFinite(r.delta),
  }));
}
