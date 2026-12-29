"""
Rebuilds database/fund_performance.csv (the Fund Ranking tab) from 2006Q1 using
the 13F filings downloaded by the 13F backtest project.

Books: that project's cleaned per-filer quarters, from 2005Q4. Prices: the split-adjusted daily panel
(to 2026-03), else the median filed price across all filers.

Run with that project's environment (it has pyarrow and a matching pandas);
this repository's packages are appended for the app imports:
    PYTHONPATH=. ../youtube_trading_strategies/backtest/.venv/bin/python experiments/13F_fund_ranking_2006/build.py
"""

import csv
import math
import sys
from itertools import pairwise
from pathlib import Path

import numpy as np
import pandas as pd

from app.analysis.fund_performance import (
    EVAL_TOP_N_POSITIONS,
    registry_split_factors,
    write_fund_performance,
)

ROOT = Path(__file__).resolve().parents[2]
STUDIES = ROOT.parent / "youtube_trading_strategies"
BACKTEST = STUDIES / "stocks_13f-80qqq-20-non-nasdaq-monopoly-satellite" / "backtest"
DATA = BACKTEST / "data"
PANEL = STUDIES / "backtest" / "data" / "panel"
sys.path.extend(str(p) for p in (ROOT / ".venv" / "lib").glob("python*/site-packages"))


FIRST_BOOK = pd.Timestamp("2005-12-31")
# A price no panel confirms needs this many filers behind it.
MIN_FILERS = 3
SPLITS = [1.25, 4 / 3, 1.5, 2, 2.5, 3, 4, 5, 6, 7, 8, 10, 15, 20, 25, 50]
SPLITS += [1 / f for f in SPLITS]

DAYS = pd.to_datetime(np.load(PANEL / "days.npy"))
CLOSE = np.load(PANEL / "C.npy", mmap_mode="r")
RAW = np.load(PANEL / "RC.npy", mmap_mode="r")
COMPANIES = pd.read_parquet(PANEL / "companies.parquet")
MAP = pd.read_parquet(DATA / "map.parquet")
EXACT_COL = {(c, p): int(k) for c, p, k in zip(MAP.cusip, MAP.period, MAP.col, strict=True)}
ANY_COL = (
    MAP.groupby("cusip").col.apply(lambda s: [int(k) for k in s.value_counts().index]).to_dict()
)
TICKER = (
    MAP.sort_values("period")
    .drop_duplicates("cusip", keep="last")
    .set_index("cusip")
    .ticker.to_dict()
)


def quarter_name(day):
    return f"{day.year}Q{(day.month + 2) // 3}"


def session(day):
    """Index of the last panel session on or before a date."""
    return DAYS.searchsorted(day, side="right") - 1


def tracked_funds():
    with (ROOT / "database" / "hedge_funds.csv").open(newline="", encoding="utf-8") as handle:
        return {int(r["CIK"]): r["Fund"] for r in csv.DictReader(handle)}


def panel_column(cusip, period, price):
    """The panel column of a CUSIP at a quarter end, confirmed by the filed price."""
    i = session(period)
    col = EXACT_COL.get((cusip, period))
    if col is not None and np.isfinite(CLOSE[i, col]):
        return col
    for col in ANY_COL.get(cusip, []):
        raw = float(RAW[i, col])
        if raw > 0 and abs(raw / price - 1) < 0.02:
            return col
    return None


def holder_ratio(before, after, cusip):
    """Median change in share count among filers holding a CUSIP in both quarters; None under 3."""
    both = before.get(cusip), after.get(cusip)
    if both[0] is None or both[1] is None:
        return None
    ratio = (both[1] / both[0]).dropna()
    return float(ratio.median()) if len(ratio) >= 3 else None


def holder_split(median, growth):
    """A split factor the filers' share counts agree on, for names the panel lacks."""
    if median is None or 0.7 < growth < 1.4:
        return 1.0
    for factor in SPLITS:
        if abs(median / factor - 1) < 0.03 and abs(math.log(growth * factor)) < math.log(2):
            return factor
    return 1.0


def quarter_benchmarks(periods):
    """
    QQQ price return and T-bill return per quarter, close to close, from the
    backtest project's daily files.
    """
    bars = STUDIES / "backtest" / "data"
    qqq = pd.read_parquet(bars / "bars" / "QQQ_1d.parquet").close.dropna()
    bills = pd.read_parquet(bars / "r3" / "IRX.parquet").close.dropna()
    benchmark, riskfree = {}, {}
    for previous, current in pairwise(periods):
        name = quarter_name(current)
        benchmark[name] = float(qqq.asof(current) / qqq.asof(previous) - 1)
        riskfree[name] = float(bills.asof(previous)) / 400
        if not math.isfinite(benchmark[name]) or not math.isfinite(riskfree[name]):
            raise SystemExit(f"no benchmark or T-bill rate for {name}")
    return benchmark, riskfree


def main():
    funds = tracked_funds()
    files = {pd.Timestamp(f.name[:10]): f for f in sorted((DATA / "q").glob("*_late.parquet"))}
    files = {period: path for period, path in files.items() if period >= FIRST_BOOK}
    periods = list(files)

    books, filers = {}, {}
    shares_by_holder, prices = {}, {}
    for period, path in files.items():
        frame = pd.read_parquet(path)
        for cik, book in frame[frame.cik.isin(funds)].groupby("cik"):
            books[(int(cik), period)] = book[["cusip", "shares", "val", "px"]]
        prices[period] = frame.drop_duplicates("cusip").set_index("cusip").px.to_dict()
        filers[period] = frame.cusip.value_counts().to_dict()
        shares_by_holder[period] = {c: g.set_index("cik").shares for c, g in frame.groupby("cusip")}
    registry = registry_split_factors()
    sources = {"panel": 0.0, "filed price": 0.0, "last trade": 0.0, "unpriced": 0.0}
    disagreements = []

    benchmark, riskfree = quarter_benchmarks(periods)

    rows = []
    for cik, fund in funds.items():
        fund_cum = bench_cum = 1.0
        for previous, current in pairwise(periods):
            before, after = books.get((cik, previous)), books.get((cik, current))
            if before is None or after is None or before.empty or after.empty:
                continue
            start, end = session(previous), session(current)
            panel_covers = current <= DAYS[-1] + pd.Timedelta(days=3)
            # CUSIP issue numbers 90 and 95 are options filed as if they were shares.
            book = before[(before.val > 0) & ~before.cusip.str[6:8].isin(["90", "95"])]
            verified = [
                filers[previous].get(cusip, 0) >= MIN_FILERS
                or (panel_covers and panel_column(cusip, previous, price) is not None)
                for cusip, price in zip(book.cusip, book.px, strict=True)
            ]
            held = book[verified].nlargest(EVAL_TOP_N_POSITIONS, "val")
            weights = held.val / held.val.sum()
            own_end = dict(zip(after.cusip, after.px, strict=True))
            total = unpriced = 0.0
            factors = registry(quarter_name(previous), quarter_name(current))
            for cusip, start_px, weight in zip(held.cusip, held.px, weights, strict=True):
                end_px = prices.get(current, {}).get(cusip) or own_end.get(cusip)
                filed = None
                confirmed = filers[current].get(cusip, 0) >= MIN_FILERS
                if confirmed and start_px > 0 and end_px and end_px > 0:
                    growth = end_px / start_px
                    ratio = None
                    if not 0.7 < growth < 1.4:
                        ratio = holder_ratio(
                            shares_by_holder.get(previous, {}),
                            shares_by_holder.get(current, {}),
                            cusip,
                        )
                    factor = factors.get(cusip) or holder_split(ratio, growth)
                    filed = (
                        min(
                            (growth, growth * factor, growth / factor),
                            key=lambda g: abs(math.log(g)),
                        )
                        - 1
                    )
                    if factor == 1.0 and growth > 3 and (ratio is None or ratio < 0.7):
                        filed = None
                col = panel_column(cusip, previous, start_px) if panel_covers else None
                if col is not None and np.isfinite(CLOSE[end, col]):
                    result, source = float(CLOSE[end, col] / CLOSE[start, col] - 1), "panel"
                    if filed is not None:
                        disagreements.append(abs(result - filed))
                        # Far apart means a missed split on one side: keep the smaller move.
                        if abs(math.log((1 + result) / (1 + filed))) > math.log(1.5):
                            result = min(result, filed, key=lambda r: abs(math.log(1 + r)))
                elif filed is not None:
                    result, source = filed, "filed price"
                else:
                    result, source = None, "unpriced"
                    if col is not None:
                        path = CLOSE[start : end + 1, col]
                        path = path[np.isfinite(path)]
                        if len(path) > 1:
                            result, source = float(path[-1] / path[0] - 1), "last trade"
                sources[source] += weight
                if result is None:
                    unpriced += weight
                else:
                    total += weight * result
            name = quarter_name(current)
            fund_cum *= 1 + total
            bench_cum *= 1 + benchmark[name]
            rows.append(
                {
                    "fund": fund,
                    "quarter": name,
                    "fund_return": float(total),
                    "benchmark_return": benchmark[name],
                    "fund_cum_return": float(fund_cum - 1),
                    "benchmark_cum_return": float(bench_cum - 1),
                    "unpriced_weight": float(unpriced),
                    "riskfree_return": riskfree[name],
                }
            )

    write_fund_performance(rows, ROOT / "database" / "fund_performance.csv")
    frame = pd.DataFrame(rows)
    print(
        "rows",
        len(frame),
        "funds",
        frame.fund.nunique(),
        "quarters",
        frame.quarter.min(),
        "->",
        frame.quarter.max(),
    )
    share = {k: round(v / sum(sources.values()), 4) for k, v in sources.items()}
    print("priced by (weight share)", share)
    gap = np.array(disagreements)
    print(
        f"panel vs filed price: median gap {np.median(gap):.4f}, share of positions over 5pp {np.mean(gap > 0.05):.3f}"
    )
    print("fund-quarters with >5% unpriced", int((frame.unpriced_weight > 0.05).sum()))


if __name__ == "__main__":
    main()
