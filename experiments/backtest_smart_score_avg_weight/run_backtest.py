"""
Smart Score backtest over every consolidated window since 2018.

Runs the app's own pipeline untouched: the `smart_score` StrategySpec (top 30 by
`app.analysis.smart_scores.score_core`, weighted by `Avg_Portfolio_Pct` normalized
to 100%) through `app.backtest.engine.run_backtest`, against SPX (^GSPC) and QQQ,
with SPY and ^NDX kept as cross-checks. Nothing here re-implements the score, the
screen or the weighting.

Writes to ./data next to this file:
    windows.csv           one row per (series, window), the engine's long format
    screens.csv           the 30 holdings per window with their score inputs
    holdings.csv          each holding's window return and where its prices came from
    price_gaps.csv        every price lookup that came back empty
    benchmarks_total_return.csv   dividend-reinvested SPY/QQQ windows (sensitivity)

Run from the repo root (the price cache lives in ./__pricecache__):
    pipenv run python experiments/backtest_smart_score_avg_weight/run_backtest.py
    pipenv run python experiments/backtest_smart_score_avg_weight/run_backtest.py --universe-control
"""

import argparse
import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

import pandas as pd  # noqa: E402
from dotenv import load_dotenv  # noqa: E402

load_dotenv(ROOT / ".env")

from app.analysis.smart_scores import score_core  # noqa: E402
from app.backtest.engine import (  # noqa: E402
    Benchmark,
    _prepare_quarter_pit,
    build_screen,
    quarter_entry_date,
    run_backtest,
)
from app.backtest.filing_prices import filing_implied_prices, latest_filing_price  # noqa: E402
from app.backtest.price_cache import PriceCache  # noqa: E402
from app.backtest.report import write_rows  # noqa: E402
from app.backtest.strategies import DEFAULT_TOP_N, select_screen, strategy_by_id  # noqa: E402
from app.database import get_all_quarters  # noqa: E402
from app.utils.logger import get_logger  # noqa: E402

logger = get_logger(__name__)

OUT_DIR = Path(__file__).resolve().parent / "data"

BENCHMARKS = [
    Benchmark("^GSPC", "SPX"),
    Benchmark("QQQ", "QQQ"),
    Benchmark("SPY", "SPY"),
    Benchmark("^NDX", "NDX"),
]


def consolidated_windows(as_of: date) -> list[tuple[str, str, date, date]]:
    """
    Every (quarter_in, quarter_out, entry, exit) the engine will trade by `as_of`.
    """
    quarters = sorted(get_all_quarters())
    windows = []
    for quarter_in, quarter_out in zip(quarters, quarters[1:], strict=False):
        entry, exit_date = quarter_entry_date(quarter_in), quarter_entry_date(quarter_out)
        if exit_date <= as_of:
            windows.append((quarter_in, quarter_out, entry, exit_date))
    return windows


def screen_diagnostics(spec_id: str, windows: list[tuple[str, str, date, date]]) -> pd.DataFrame:
    """
    One row per holding per window: weight plus the inputs the score was built from.

    The frame and ranking are rebuilt exactly as `build_screen` does, and the chosen
    tickers are asserted equal to `build_screen`'s own answer.
    """
    spec = strategy_by_id(spec_id)
    records = []
    for quarter_in, _quarter_out, entry, _exit in windows:
        frame = _prepare_quarter_pit(quarter_in, as_of=entry)
        frame = frame.assign(Smart_Score=score_core(frame))
        selected = select_screen(frame, spec, threshold=0, top_n=DEFAULT_TOP_N)
        expected = build_screen(quarter_in, spec, threshold=0, as_of=entry)
        if set(selected["Ticker"]) != set(expected):
            raise AssertionError(f"screen mismatch in {quarter_in}")
        total = selected["Avg_Portfolio_Pct"].sum()
        for row in selected.itertuples():
            records.append(
                {
                    "quarter_in": quarter_in,
                    "ticker": row.Ticker,
                    "weight": row.Avg_Portfolio_Pct / total,
                    "smart_score": row.Smart_Score,
                    "holder_count": row.Holder_Count,
                    "net_buyers": row.Net_Buyers,
                    "avg_portfolio_pct": row.Avg_Portfolio_Pct,
                    "high_conviction_count": row.High_Conviction_Count,
                    "universe_size": len(frame),
                }
            )
    return pd.DataFrame(records)


def holding_returns(
    windows: list[tuple[str, str, date, date]],
    price_fn,
    last_price_fn,
) -> pd.DataFrame:
    """
    Per-holding window returns, priced exactly as the engine's `_window_return` does.

    Records where each price came from so the headline can be re-cut without names the
    price providers could not serve. The caller checks that these reproduce the engine's
    own window returns.
    """
    quarters = sorted(get_all_quarters())
    spec = strategy_by_id("smart_score")
    records = []
    for quarter_in, _quarter_out, entry, exit_date in windows:
        screen = build_screen(quarter_in, spec, threshold=0, as_of=entry)
        for ticker, weight in screen.items():
            p_entry = price_fn(ticker, entry)
            entry_source = "market"
            if p_entry is None or p_entry <= 0:
                p_entry = latest_filing_price(ticker, quarter_in, quarters, filing_implied_prices)
                entry_source = "filing-implied"
                if p_entry is None or p_entry <= 0:
                    records.append(
                        {"quarter_in": quarter_in, "ticker": ticker, "weight": weight}
                        | {"entry_source": "excluded", "exit_source": "", "ret": None}
                    )
                    continue
            p_exit = price_fn(ticker, exit_date)
            exit_source = "market"
            if p_exit is None or p_exit <= 0:
                p_exit = last_price_fn(ticker, entry, exit_date)
                exit_source = "last-bar"
                if p_exit is None or p_exit <= 0:
                    p_exit, exit_source = p_entry, "entry-price"
            records.append(
                {
                    "quarter_in": quarter_in,
                    "ticker": ticker,
                    "weight": weight,
                    "entry_price": p_entry,
                    "exit_price": p_exit,
                    "entry_source": entry_source,
                    "exit_source": exit_source,
                    "ret": p_exit / p_entry - 1,
                }
            )
    return pd.DataFrame(records)


def assert_reproduces_engine(holdings: pd.DataFrame, rows: list[dict]) -> None:
    """
    Fail loudly unless the per-holding returns re-aggregate to the engine's window returns.
    """
    engine = {r["quarter_in"]: r["window_return"] for r in rows if r["series_id"] == "smart_score"}
    priced = holdings.dropna(subset=["ret"])
    for quarter_in, group in priced.groupby("quarter_in"):
        mine = float((group.weight / group.weight.sum() * group.ret).sum())
        if abs(mine - engine[quarter_in]) > 1e-9:
            raise AssertionError(f"{quarter_in}: {mine} != engine {engine[quarter_in]}")


def total_return_benchmarks(windows: list[tuple[str, str, date, date]]) -> pd.DataFrame:
    """
    Dividend-reinvested SPY and QQQ window returns, on the engine's (High+Low)/2 convention.

    The engine's prices are unadjusted, so every series in the headline numbers omits
    dividends. This is the sensitivity that credits the benchmarks with theirs.
    """
    import yfinance as yf

    first, last = windows[0][2], windows[-1][3]
    start, end = first - timedelta(days=10), last + timedelta(days=2)
    out = pd.DataFrame({"quarter_in": [w[0] for w in windows]})
    for ticker in ("SPY", "QQQ"):
        bars = yf.download(ticker, start=start, end=end, auto_adjust=False, progress=False)
        bars.columns = bars.columns.get_level_values(0)
        mid = (bars["High"] + bars["Low"]) / 2 * (bars["Adj Close"] / bars["Close"])

        def at(day: date, series: pd.Series = mid) -> float:
            """
            Dividend-adjusted mid price of the last bar at or before `day`.
            """
            return float(series[series.index <= pd.Timestamp(day)].iloc[-1])

        out[f"{ticker}_tr"] = [at(w[3]) / at(w[2]) - 1 for w in windows]
    return out


def main() -> None:
    """
    Run the backtest and write the window, screen, gap and sensitivity files.
    """
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--universe-control",
        action="store_true",
        help="also run the app's avg_portfolio strategy (every name above the holder floor)",
    )
    args = parser.parse_args()

    OUT_DIR.mkdir(exist_ok=True)
    strategy_ids = ["smart_score"] + (["avg_portfolio"] if args.universe_control else [])
    strategies = [strategy_by_id(s) for s in strategy_ids]
    windows = consolidated_windows(date.today())
    logger.info("%d windows, %s to %s", len(windows), windows[0][2], windows[-1][3])

    cache = PriceCache()
    gaps: list[dict] = []

    def price_fn(ticker: str, day: date) -> float | None:
        """
        Cached single-day price that records every miss.
        """
        value = cache.get(ticker, day)
        if value is None:
            gaps.append({"ticker": ticker, "date": day.isoformat(), "lookup": "day"})
        return value

    def last_price_fn(ticker: str, start: date, end: date) -> float | None:
        """
        Cached last-bar-in-range price that records every miss.
        """
        value = cache.last_in_range(ticker, start, end)
        if value is None:
            gaps.append({"ticker": ticker, "date": f"{start}..{end}", "lookup": "range"})
        return value

    rows = run_backtest(
        price_fn=price_fn,
        last_price_fn=last_price_fn,
        strategies=strategies,
        benchmarks=BENCHMARKS,
    )
    write_rows(rows, OUT_DIR / "windows.csv")
    pd.DataFrame(gaps, columns=["ticker", "date", "lookup"]).drop_duplicates().to_csv(
        OUT_DIR / "price_gaps.csv", index=False, encoding="utf-8"
    )
    screen_diagnostics("smart_score", windows).to_csv(
        OUT_DIR / "screens.csv", index=False, encoding="utf-8"
    )
    holdings = holding_returns(windows, price_fn, last_price_fn)
    assert_reproduces_engine(holdings, rows)
    holdings.to_csv(OUT_DIR / "holdings.csv", index=False, encoding="utf-8")
    total_return_benchmarks(windows).to_csv(
        OUT_DIR / "benchmarks_total_return.csv", index=False, encoding="utf-8"
    )
    logger.success("Wrote %d window rows to %s", len(rows), OUT_DIR)


if __name__ == "__main__":
    main()
