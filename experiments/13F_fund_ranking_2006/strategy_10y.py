"""
Rebuilds database/performance.csv (Strategy Performance) over the last 40 windows
(entries Nov 2016 to Aug 2026) using the backtest project's filing data.

The screens and returns are the app's own code; only the inputs differ:
- holdings: each quarter as filed before its trade date, against the previous one;
- entries: that trade date (the first session after the filing deadline);
- prices: the split-adjusted daily panel to 2026-03, then one batched Yahoo
  download for the names held after it (nothing local covers them).

    PYTHONPATH=. ../youtube_trading_strategies/backtest/.venv/bin/python experiments/13F_fund_ranking_2006/strategy_10y.py
"""

import math
import sys
from functools import cache
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))

import yfinance as yf  # noqa: E402
from build import (  # noqa: E402
    CLOSE,
    COMPANIES,
    DATA,
    DAYS,
    EXACT_COL,
    MAP,
    RAW,
    ROOT,
    STUDIES,
    TICKER,
    holder_ratio,
    holder_split,
    quarter_name,
    session,
    tracked_funds,
)

import app.analysis.stocks as stocks  # noqa: E402
from app.analysis.fund_performance import registry_split_factors  # noqa: E402
from app.backtest import engine  # noqa: E402
from app.backtest.report import write_rows  # noqa: E402
from app.backtest.strategies import STRATEGIES  # noqa: E402

WINDOWS = 40
LINKS = pd.read_parquet(DATA / "links.parquet")
NEWER = LINKS[LINKS.old != LINKS.new].drop_duplicates("old").set_index("old").new.to_dict()
PANEL_END = DAYS[-1]


def canonical(cusip):
    """The newest CUSIP of a security that changed it."""
    for _ in range(4):
        if cusip not in NEWER:
            break
        cusip = NEWER[cusip]
    return cusip


COLUMNS = {}
for old, col in zip(MAP.cusip, MAP.col, strict=True):
    COLUMNS.setdefault(canonical(old), set()).add(int(col))


def panel_series(cusip):
    """Price index of a security, joined across its panel columns (renames)."""
    returns, previous = {}, None
    for col in sorted(COLUMNS.get(cusip, ()), key=lambda k: COMPANIES.start.iloc[k]):
        close = pd.Series(np.asarray(CLOSE[:, col], float), index=DAYS).dropna()
        if close.empty:
            continue
        raw = pd.Series(np.asarray(RAW[:, col], float), index=DAYS)[close.index]
        step = np.log(close).diff()
        if previous is None:
            step.iloc[0] = 0.0
        else:
            joined = 0 < (close.index[0] - previous[0]).days <= 10
            step.iloc[0] = math.log(raw.iloc[0] / previous[1]) if joined else 0.0
            step = step[step.index > previous[0]]
        returns.update(step.to_dict())
        if previous is None or close.index[-1] > previous[0]:
            previous = (close.index[-1], raw.iloc[-1])
    if not returns:
        return pd.Series(dtype=float)
    return np.exp(pd.Series(returns).sort_index().cumsum())


@cache
def book_frame(path):
    return pd.read_parquet(path, columns=["cik", "cusip", "shares", "val", "px", "issuer"])


def quarter_file(period, kind):
    return DATA / "q" / f"{period.date()}_{kind}.parquet"


def clean(frame, funds):
    """Tracked funds' shares only, one row per fund and canonical CUSIP."""
    frame = frame[frame.cik.isin(funds) & ~frame.cusip.str[6:8].isin(["90", "95"])]
    frame = frame.assign(cusip=frame.cusip.map(canonical))
    return frame.groupby(["cik", "cusip"], as_index=False)[["shares", "val"]].sum()


def split_factors(previous, current, cusips, before, after):
    """CUSIP -> factor to restate the previous quarter's shares."""
    start, end = session(previous), session(current)
    registry = registry_split_factors()(quarter_name(previous), quarter_name(current))
    holders = None
    factors = {}
    for cusip in cusips:
        col = EXACT_COL.get((cusip, previous))
        # A delisted name has no close at one end: fall through to the holders.
        covered = col is not None and current <= PANEL_END + pd.Timedelta(days=3)
        if covered and np.isfinite([CLOSE[start, col], CLOSE[end, col]]).all():
            factor = (CLOSE[end, col] / RAW[end, col]) / (CLOSE[start, col] / RAW[start, col])
            if abs(factor - 1) > 0.15:
                factors[cusip] = float(factor)
            continue
        if cusip in registry:
            factors[cusip] = registry[cusip]
            continue
        if holders is None:
            holders = [
                {c: g.set_index("cik").shares for c, g in f.groupby("cusip")}
                for f in (before, after)
            ]
            prices = [
                f.drop_duplicates("cusip").set_index("cusip").px.to_dict() for f in (before, after)
            ]
        if prices[0].get(cusip) and prices[1].get(cusip):
            growth = prices[1][cusip] / prices[0][cusip]
            factor = holder_split(holder_ratio(holders[0], holders[1], cusip), growth)
            if factor != 1.0:
                factors[cusip] = factor
    return factors


def comparison(period, funds):
    """The quarter's fund-level comparison in the shape the app's aggregation reads."""
    now = book_frame(quarter_file(period, "now"))
    previous = period - pd.offsets.QuarterEnd(1)
    older = period - pd.offsets.QuarterEnd(2)
    before = book_frame(quarter_file(previous, "late"))
    current_book = clean(now, funds)
    previous_book = clean(before, funds)
    # A fund that skipped a quarter is compared with the one before it.
    skipped = set(current_book.cik) - set(previous_book.cik)
    if skipped:
        fallback = clean(book_frame(quarter_file(older, "late")), skipped)
        previous_book = pd.concat([previous_book, fallback], ignore_index=True)
    previous_book = previous_book[previous_book.cik.isin(current_book.cik)]
    merged = current_book.merge(
        previous_book, on=["cik", "cusip"], how="outer", suffixes=("", "_p")
    )
    merged = merged.fillna({"shares": 0, "val": 0, "shares_p": 0, "val_p": 0})
    factors = split_factors(previous, period, set(previous_book.cusip), before, now)
    adjusted = merged.shares_p * merged.cusip.map(factors).fillna(1.0)
    price = np.where(
        merged.shares > 0,
        merged.val / merged.shares.where(merged.shares > 0),
        merged.val_p / adjusted.where(adjusted > 0),
    )
    change = merged.shares - adjusted.round()
    total = merged.groupby("cik").val.transform("sum")
    return pd.DataFrame(
        {
            "Fund": merged.cik.map(funds),
            "CUSIP": merged.cusip,
            "Ticker": merged.cusip,
            "Company": merged.cusip,
            "Shares": merged.shares,
            "Delta_Shares": change,
            "Value_Num": merged.val,
            "Delta_Value_Num": change * price,
            "Portfolio_Pct": (merged.val / total.where(total > 0) * 100).fillna(0).round(2),
        }
    )


DEBUG = {}


def main():
    funds = tracked_funds()
    last = max(pd.Timestamp(f.name[:10]) for f in (DATA / "q").glob("*_now.parquet"))
    periods = list(pd.date_range(end=last, periods=WINDOWS + 1, freq="QE"))
    quarters = [quarter_name(p) for p in periods]
    by_name = dict(zip(quarters, periods, strict=True))

    # Trade on the first session after the deadline, so every filing used was public: the
    # app's fixed 46-day lag falls before the deadline when that slides past a weekend.
    trade = pd.read_csv(DATA / "coverage.csv", parse_dates=["period", "trade"])
    trade = {quarter_name(p): t.date() for p, t in zip(trade.period, trade.trade, strict=True)}
    engine.quarter_entry_date = trade.__getitem__

    @cache
    def analysis(quarter):
        frame = comparison(by_name[quarter], funds)
        master = pd.DataFrame({"Ticker": frame.CUSIP, "Company": frame.CUSIP}).set_index(
            frame.CUSIP
        )
        stocks.load_stocks = lambda: master[~master.index.duplicated()]
        by_fund = stocks._calculate_fund_level_flags(stocks.aggregate_quarter_by_fund(frame))
        return stocks._calculate_derived_metrics(stocks._aggregate_stock_data(by_fund))

    @cache
    def fund_count(quarter):
        ciks = book_frame(quarter_file(by_name[quarter], "now")).cik
        return int(ciks[ciks.isin(funds)].nunique())

    held = {}
    for quarter in quarters[:-1]:
        for spec in STRATEGIES:
            threshold = engine.min_holders_for_quarter(
                quarter, divisor=spec.min_holders_divisor, fund_count_fn=fund_count
            )
            held[quarter, spec.strategy_id] = engine.build_screen(
                quarter, spec, threshold=threshold, analysis_fn=analysis
            )
        print(quarter, "funds", fund_count(quarter), flush=True)

    series = {c: panel_series(c) for c in {c for screen in held.values() for c in screen}}

    # Names held in windows that run past the panel.
    late = {
        c
        for (quarter, _), screen in held.items()
        if engine.quarter_entry_date(quarter_name(by_name[quarter] + pd.offsets.QuarterEnd(1)))
        > PANEL_END.date()
        for c in screen
    }
    names = pd.read_csv(ROOT / "database" / "stocks.csv").set_index("CUSIP").Ticker.to_dict()
    symbols = {
        c: str(names.get(c) or TICKER.get(c)).replace(".", "-")
        for c in late
        if names.get(c) or TICKER.get(c)
    }
    print(
        f"downloading {len(set(symbols.values()))} tickers held after {PANEL_END.date()}",
        flush=True,
    )
    closes = yf.download(
        sorted(set(symbols.values())),
        start="2026-01-02",
        auto_adjust=False,
        progress=False,
        threads=2,
    )["Close"]
    closes.index = pd.to_datetime(closes.index).tz_localize(None)
    for cusip, symbol in symbols.items():
        later = closes[symbol].dropna() if symbol in closes else pd.Series(dtype=float)
        if later.empty:
            continue
        base = series.get(cusip, pd.Series(dtype=float))
        if base.empty:
            series[cusip] = later
        elif base.index[-1] >= PANEL_END - pd.Timedelta(days=7):
            anchor = later.asof(base.index[-1])
            if anchor > 0:
                tail = later[later.index > base.index[-1]] * base.iloc[-1] / anchor
                series[cusip] = pd.concat([base, tail])

    bars = STUDIES / "backtest" / "data"
    series["QQQ"] = pd.read_parquet(bars / "bars" / "QQQ_1d.parquet").close.dropna()
    bills = pd.read_parquet(bars / "r3" / "IRX.parquet").close.dropna()

    def price(key, day):
        """Last close on or before a day, within a week."""
        prices = series.get(key)
        if prices is None:
            return None
        upto = prices.loc[: pd.Timestamp(day)]
        if upto.empty or (pd.Timestamp(day) - upto.index[-1]).days > 7:
            return None
        return float(upto.iloc[-1])

    def last_price(key, start, end):
        prices = series.get(key)
        if prices is None:
            return None
        window = prices[(prices.index > pd.Timestamp(start)) & (prices.index <= pd.Timestamp(end))]
        return None if window.empty else float(window.iloc[-1])

    DEBUG.update(price=price, last_price=last_price, held=held, names=names)
    rows = engine.run_backtest(
        price_fn=price,
        last_price_fn=last_price,
        # The price series are index levels for some names, so a filed price must not stand in.
        filing_price_fn=lambda _quarter: {},
        analysis_fn=analysis,
        quarters=quarters,
        fund_count_fn=fund_count,
        riskfree_fn=lambda start, _end: float(bills.asof(pd.Timestamp(start))) / 400,
    )
    write_rows(rows, ROOT / "database" / "performance.csv")

    # Screen weight that had no entry price and was dropped.
    missing = {}
    for (quarter, strategy), screen in held.items():
        entry = engine.quarter_entry_date(quarter)
        missing.setdefault(strategy, []).append(
            sum(w for c, w in screen.items() if not price(c, entry))
        )
    print("unpriced screen weight, mean / worst window")
    for strategy, values in missing.items():
        print(f"  {strategy}: {np.mean(values):.3f} / {max(values):.3f}")
    frame = pd.DataFrame(rows)
    for name, g in frame.groupby("series_id"):
        r, x = g.window_return, g.window_return - g.riskfree_return
        cagr = (1 + r).prod() ** (4 / len(r)) - 1
        print(
            f"{name:14s} windows {len(g)} cum {(1 + r).prod() - 1:8.2f} cagr {cagr:.3f} sharpe {x.mean() / x.std() * 2:.2f} stocks {pd.to_numeric(g.n_stocks).mean():.0f}"
        )


if __name__ == "__main__":
    main()
