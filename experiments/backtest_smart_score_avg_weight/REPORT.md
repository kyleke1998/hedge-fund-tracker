# Smart Score + Avg-Portfolio weighting: backtest since 2018

Run on 2026-10-23 against the 13F database as it stood that day (2018Q1 to 2026Q2, 49 to 159 tracked funds per quarter).

## Bottom line

| Question | Answer |
|---|---|
| Did it beat SPX and QQQ? | Yes, in raw terms: **+884% vs +187% (SPX) and +334% (QQQ)** over 8.25 years, i.e. 31.9% a year vs 13.6% and 19.5%. |
| Is the outperformance statistically significant? | **Vs SPX, yes, modestly** (mean +5.05% per window, one-sided p = 0.017; 0.034 after correcting for two benchmarks). **Vs QQQ, borderline** (p = 0.035 on the plain t-test, but 0.053 with Newey-West, 0.107 with Wilcoxon, the bootstrap interval touches zero, and it beat QQQ in only 17 of 33 windows, a coin flip). |
| Is it alpha? | **Not demonstrably.** The portfolio ran at **beta 1.81 to SPX** and 1.57 to QQQ. Once beta is taken out, annualised alpha is +9.3% vs SPX (t = 0.75) and +3.3% vs QQQ (t = 0.43). Neither is distinguishable from zero. |
| Was the ride worth it? | **No on a risk-adjusted basis.** Return per unit of volatility was 0.94, below SPX (1.03) and QQQ (1.11). Max drawdown was **-51%** vs -16% (SPX) and -27% (QQQ). In the 8 windows where SPX fell, it fell about twice as hard (-10.5% vs -5.7%) and won only 2 of 8. |

The honest reading is that this is a **high-beta growth and momentum tilt that paid off in a market that rewarded one**, with a small but real-looking excess return that the data cannot separate from leverage. The result is also upward-biased by the way the fund list was built (see *Limitations*, first item).

## What was run

Everything below uses the app's own code. Nothing about the score, the screen or the weights was re-implemented.

- **Score.** `app/analysis/smart_scores.py::score_core`. Three percentile ranks across the quarter's stock universe: Breadth (`Holder_Count`), Momentum (`Net_Buyers`) and Conviction (`Avg_Portfolio_Pct` plus 10 percentile points per high-conviction new entry, capped at 100). The composite is their mean rescaled to 1-10.
- **Screen.** The app's `smart_score` `StrategySpec`: the 30 stocks with the highest Smart Score, with no minimum-holder filter.
- **Weights.** Each name's `Avg_Portfolio_Pct`, normalised to sum to 100% (the app's "average portfolio weight").
- **Engine.** `app.backtest.engine.run_backtest`, unchanged.

### Timeline and point-in-time rules

- A window is one 13F cycle. Entry is 46 days after the quarter ends (the first session after the 45-day filing deadline), and exit is the next quarter's entry date. Windows do not overlap, so each window's return is one observation.
- The screen at entry sees only funds whose 13F was on EDGAR by that date, from `database/filing_dates.csv`. The 13D/G and Form 4 overlay is excluded, because it would leak information the quarterly view did not yet have.
- 33 windows: 2018-05-16 to 2026-08-15. The 2026Q3 file has 19 funds and its window has not closed, so it is excluded.
- Prices are the app's (High+Low)/2 on the entry or exit day, split-adjusted, **not dividend-adjusted**. A holding that stops trading is valued at its last bar. A name with no entry price enters at its filing-implied price, and one with no exit price is held flat.
- No trading costs, taxes or shorting. Turnover averaged 82% per window.

### Benchmarks

- **SPX** is `^GSPC`, the price index, on the same (High+Low)/2 convention. **QQQ** is the ETF price.
- Both are price-only, matching the strategy, which is also price-only. As cross-checks I used SPY and `^NDX` (the conclusions are identical), plus dividend-reinvested SPY and QQQ, which is the harshest case for the strategy.

### Statistics

Let `d` be the strategy's return minus the benchmark's, per window. With 33 windows:

| Test | What it answers |
|---|---|
| One-sample t-test on `d` (one-sided, H1: mean > 0) | Is the average excess return above zero? |
| Newey-West t (2 lags) | Same, robust to autocorrelation. Lag-1 autocorrelation was small (0.04 vs SPX, 0.13 vs QQQ). |
| Wilcoxon signed-rank | Same, without assuming normal excess returns. Excess returns here are fat-tailed. |
| Bootstrap 95% CI of the mean (20,000 draws, plain and 3-window circular blocks) | Distribution-free interval. |
| Binomial test on windows won | Is the hit rate above 50%? |
| OLS of strategy on benchmark with HAC errors | Alpha after removing beta. This is the test that matters for "is it skill". |
| Two-factor OLS on SPX and the QQQ-SPX spread | Is the excess return just a growth tilt? |
| Leave-one-window-out t | Does the result hinge on a single window? |

The one-sided direction (outperform) was fixed in advance, and two-sided p-values are in `data/stats.json`. Two benchmarks were tested, so a Bonferroni correction doubles each p-value.

## Results

### Return and risk

| Series | Cumulative | CAGR | Ann. vol | CAGR / vol | Max drawdown | Worst window | Down windows |
|---|---|---|---|---|---|---|---|
| **Smart Score** | **+884%** | **+31.9%** | 33.9% | 0.94 | -51% | -34.0% | 9/33 |
| SPX | +187% | +13.6% | 13.2% | 1.03 | -16% | -15.8% | 8/33 |
| QQQ | +334% | +19.5% | 17.6% | 1.11 | -27% | -15.4% | 9/33 |

Wealth ratio: 3.44x SPX, 2.27x QQQ. Volatility is the standard deviation of window returns, annualised at 4 windows per year.

### Is the excess return significant?

| vs | Mean excess / window | t | p (1-sided) | p (Bonferroni) | Newey-West t / p | Wilcoxon p | Windows won (binomial p) | 95% CI (plain bootstrap) | 95% CI (block bootstrap) | Info ratio |
|---|---|---|---|---|---|---|---|---|---|---|
| SPX | +5.05% | 2.21 | **0.017** | 0.034 | 2.05 / 0.024 | 0.020 | 21/33 (0.081) | [+0.7%, +9.6%] | [+0.1%, +9.6%] | 0.77 |
| QQQ | +3.59% | 1.87 | **0.035** | 0.071 | 1.66 / 0.053 | 0.107 | 17/33 (0.500) | [-0.0%, +7.4%] | [-0.6%, +7.8%] | 0.65 |

Dividend-reinvested benchmarks give the same picture: +4.67% (p = 0.025) vs SPY and +3.42% (p = 0.042) vs QQQ. Dropping any single window never pushes the t-stat below 1.91 vs SPX or 1.53 vs QQQ. The biggest window, 2020Q3 (+42pp over SPX), is the one that matters most.

**Vs SPX the result clears the usual bar but not by much, and it is much weaker on the tests that make fewer assumptions.** Against QQQ it is not robust: one test passes, the others sit at or past the threshold.

### Is it alpha?

| vs | Beta | Alpha / window | Alpha annualised | Alpha t / p (1-sided) | R² |
|---|---|---|---|---|---|
| SPX | 1.81 | +2.25% | +9.3% | 0.75 / 0.230 | 0.50 |
| QQQ | 1.57 | +0.81% | +3.3% | 0.43 / 0.335 | 0.66 |

Two-factor (SPX and the QQQ-SPX spread): beta 1.54 to SPX (t = 6.7), 1.61 to the growth spread (t = 4.6), alpha +0.83% per window (t = 0.43), R² = 0.66.

Most of the raw excess return is explained by running 1.5-1.8x the market, with a further heavy tilt toward whatever QQQ is leading. The alpha estimate is positive, but its standard error is about 3 percentage points per window, so values from roughly -4% to +8% per window cannot be ruled out. **This sample cannot tell skill from zero skill.** With 33 windows and a 13% standard deviation of excess return, it can only reliably detect a mean excess of about 6.4% per window (SPX) or 5.4% (QQQ), and the observed mean was 5.05% and 3.59%.

### Up and down markets

SPX fell in 8 of the 33 windows and QQQ in 9, including the 2018 selloff, the 2020 crash and the 2022 bear market:

| | Windows | Smart Score (mean) | Benchmark (mean) | Smart Score beat it |
|---|---|---|---|---|
| SPX down | 8 | -10.5% | -5.7% | 2 of 8 |
| QQQ down | 9 | -8.1% | -6.6% | 3 of 9 |

Up-capture vs SPX was 2.29 and down-capture 1.85, the pattern of a levered long-only book. The worst stretch was the two windows entered 2021-11 and 2022-02: -18.5% and -34.0%, against -5.0% and -9.8% for SPX.

### Sub-periods (grouped by entry year)

| Entered | Windows | Smart Score | SPX | Mean excess vs SPX | t / p (1-sided) |
|---|---|---|---|---|---|
| 2018-2021 | 15 | +140% | +64% | +3.59% | 0.99 / 0.169 |
| 2022-2026 | 18 | +311% | +75% | +6.27% | 2.11 / 0.025 |

Against QQQ: +1.75% (t = 0.61, p = 0.28) in 2018-2021 and +5.13% (t = 1.97, p = 0.032) in 2022-2026. **The 2018-2021 half is not significant on its own.** The significance comes from the later period. By calendar year of entry (3-4 windows each, descriptive only), the strategy lost to SPX in 2018, 2021 and 2022 and won in the other six years.

### How much depends on how it is priced and weighted

| Variant | Cum. | Mean excess vs SPX | t / p | Alpha t | Mean excess vs QQQ | t / p | Alpha t |
|---|---|---|---|---|---|---|---|
| As run | +884% | +5.05% | 2.21 / 0.017 | 0.75 | +3.59% | 1.87 / 0.035 | 0.43 |
| Market-priced holdings only | +904% | +5.17% | 2.21 / 0.017 | 0.72 | +3.71% | 1.89 / 0.034 | 0.38 |
| Equal-weight the same 30 names | +631% | +3.58% | 2.17 / 0.019 | 0.87 | +2.12% | 1.55 / 0.066 | 0.59 |
| Drop each window's best holding | +236% | +1.43% | 0.74 / 0.232 | -0.39 | -0.03% | -0.02 / 0.508 | -1.27 |

- **Pricing gaps do not matter.** 4% of holdings (40 of 990) had no market price and were valued by the engine's fallbacks. Removing them changes nothing.
- **Selection drives the result more than weighting.** Equal-weighting the same 30 names keeps most of the effect (t = 2.17 vs SPX), so the Avg-Portfolio weights add roughly 1.5 points of excess per window on top of the selection.
- **The result needs the right-hand tail.** Removing the single best holding from each of the 33 windows cuts cumulative return from +884% to +236% and kills significance. This is a deliberately harsh, ex-post test that would shrink any 30-stock book, so it measures skew, not error. But it does say the edge comes from a few large winners (HOOD, NVDA, LMND, SNDK, PLTR contributed the most), not from steady outperformance. The best holding in a typical window added about 4.2 points to that window's return.

### Portfolio profile

30 names per window, effective number of positions about 19.7, largest position 11.6% on average, top five 38%. The average pick was held by 12 funds (median universe of about 3,500 registry names per quarter) and scored 9.8 out of 10. 349 distinct tickers across the 33 screens.

## Holding fewer names: top 5, 10 and 20

Added after the main run. The top 5, 10 and 20 are subsets of the 30 names already priced, so no new prices were needed. Weights are `Avg_Portfolio_Pct` renormalised over the subset, as the app does for any `top_n`. The top-30 row reproduces the headline series to the 6-decimal rounding in `windows.csv`.

| Top N | Effective names | Cumulative | CAGR | Ann. vol | Max DD | Excess vs SPX | t / p (1-sided) | Won | Beta | Alpha t | Excess vs QQQ | t / p (1-sided) | Won |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 5 | 4.0 | +468% | +23.4% | 42% | -64% | +4.11% | 1.32 / 0.098 | 21/33 | 1.77 | 0.33 | +2.65% | 0.88 / 0.192 | 19/33 |
| 10 | 7.4 | +376% | +20.8% | 38% | -66% | +3.26% | 1.19 / 0.121 | 19/33 | 1.79 | 0.13 | +1.80% | 0.77 / 0.223 | 17/33 |
| 20 | 14.1 | +770% | +30.0% | 38% | -59% | +5.01% | 1.93 / 0.031 | 20/33 | 2.03 | 0.43 | +3.55% | 1.57 / 0.063 | 19/33 |
| 30 | 19.7 | +884% | +31.9% | 34% | -51% | +5.05% | 2.21 / 0.017 | 21/33 | 1.81 | 0.75 | +3.59% | 1.87 / 0.035 | 17/33 |

**Concentrating did not improve the result.** The top 5 and top 10 had lower excess returns than the top 30, were not statistically significant against either benchmark (SPX p = 0.098 and 0.121), and carried more risk: volatility of 42% and 38% against 34%, and maximum drawdowns of -64% and -66% against -51%. The top 20 was close to the top 30. Beta stayed at 1.8-2.0 in every row, and alpha was nowhere distinguishable from zero (t between -0.5 and 0.75). The top-5 book had about 4 effective positions and a 37% average top weight, so one stock moves it.

**The order within the 30 carries no detectable information.** The same 30 names, split into disjoint rank buckets:

| Rank bucket | Cumulative | Mean window return | Mean excess vs SPX | t / p (1-sided) |
|---|---|---|---|---|
| 1-5 | +468% | +7.57% | +4.11% | 1.32 / 0.098 |
| 6-10 | +265% | +6.37% | +2.92% | 0.79 / 0.216 |
| 11-20 | +1334% | +10.26% | +6.81% | 2.33 / 0.013 |
| 21-30 | +1233% | +9.16% | +5.71% | 2.50 / 0.009 |

If a higher score meant a better stock, the top buckets would win. They did the opposite: ranks 11-30 beat ranks 1-10. Across the 33 windows, the rank correlation with return averaged +0.008 (t = 0.26, p = 0.80), positive in 20 of 33 windows, which is no better than chance. I did not test the differences between buckets, which are small relative to the noise. Two limits on what this shows. The score is saturated at the top (the mean score is 9.94 at rank 5 and 9.65 at rank 30), so these names are already the top ~1% of about 3,500, and a flat result inside that group does not say the score fails to separate that group from the rest. It does say the finer ranking within it adds nothing, so whatever edge exists comes from being in the top set (and the weights), not from the order.

**Ties are not driving it.** At the 5, 10 and 20 cut-offs, the score of the last name in equals the next one's in 3, 3 and 6 windows. The app breaks such ties by stable sort order, which is arbitrary. Re-drawing the top 5 and top 10 with ties broken at random 1,000 times gave mean excess returns of +3.8% to +4.1% (top 5) and +3.2% to +3.4% (top 10, 5th to 95th percentile), and none of the draws reached p < 0.05.

These cuts are exploratory, and none beat the pre-chosen top 30, so there is no selection of a best N to correct for. Larger books (50, 100) would need new price lookups and are not tested.

## Limitations

1. **The fund list is selected on performance.** `hedge_funds.csv` is curated by cumulative return, so funds that did well were added and underperformers removed. The 2018 data is only what today's survivors held (49 funds then, 159 now). Their historical holdings were not chosen without knowledge of how they turned out, which biases every number above upward. This cannot be measured from this data, and it is probably the largest caveat. It is also why the alpha result above should be treated as an upper bound.
2. **One path, one regime.** 33 windows, one bull market with a 2020 crash and a 2022 bear. The significance claim rests on roughly 8 years of data.
3. **Price-only, no costs.** Turnover of 82% per window is high for a screen of 30 names. A cost of 20 bps each way would take off about 0.3% per window, small next to the 5% edge, but slippage in the less liquid names could be larger. Dividends are excluded on both sides, which favours the benchmarks slightly (see the total-return rows).
4. **Delisted and acquired names.** 24 tickers had missing prices (e.g. TWTR, ATVI, CTXS, EA, HES, WBD, QRVO). They are held flat when delisted mid-window, which can be conservative for a cash acquisition at a premium and generous for a bankruptcy. The impact on the headline was negligible (above).
5. **Odd tickers in `stocks.csv`.** The pre-split Lam Research CUSIP maps to `LRCX.MX`, and Atlassian to `TEAM.MX`, plus a few exchange-suffix tickers (`2VN.F`, `12D.F`, `CTW.SG`). Yahoo cannot serve these, so they fall to the engine's fallbacks. They are 17 of 990 holdings and at most 7% of weight in any window. This is a data issue in the app that is worth fixing separately.
6. **Thin early universe.** 2018 screens drew on 49-56 funds, so the breadth and momentum percentiles are coarse. The 2025Q4 window saw only 91 of about 158 funds at entry, because the filing deadline fell on a holiday weekend. This is the correct point-in-time behaviour, but the screen was built from fewer funds than normal.
7. **Not an apples-to-apples replication of `database/performance.csv`.** On the 17 windows both cover (2022Q1 onward), the published file's cumulative return is +520.6% and this run's is +522.9% (correlation of window returns 0.93). The benchmark windows are identical, but individual strategy windows differ by 2.8 points on average and by up to 16.6 points (2025Q4). Removing the filing-date gate does not explain it, and I did not find the cause. The published file is older than the last data refresh, so `pipenv run gen-strategy` would probably bring it into line. I did not overwrite it.

## What this does not test

- **Whether the Smart Score adds anything over its simplest ingredient.** On the four windows the app had published before the 2018 backfill, Consensus Buys (rank by `Net_Buyers` alone) earned the same cumulative return as Smart Score (+156.5% vs +156.4%). This run has no such control. `run_backtest.py --universe-control` adds the app's Avg Portfolio screen (every name above the holder floor), and `analyze.py` has a branch for it, but neither has been run or tested. It needs roughly 100 more price lookups per window, so probably an hour or more.
- Anything out of sample. The score formula was fixed before this backtest and not tuned on returns, but the window is the same data used to build the fund list.

## Reproducing

From the repo root. The first run is slow because the price cache is cold (this one took a couple of hours; a rerun on the warm cache takes about 3 minutes).

```bash
pipenv run python experiments/backtest_smart_score_avg_weight/run_backtest.py
uv run --no-project --with scipy --with statsmodels --with pandas --with numpy \
    python experiments/backtest_smart_score_avg_weight/analyze.py
```

`run_backtest.py` asserts that its per-holding returns re-aggregate exactly to the engine's own window returns. scipy and statsmodels are not in the Pipfile, which is why the analysis runs through `uv`.

| File | Contents |
|---|---|
| `data/windows.csv` | Engine output: one row per series and window |
| `data/holdings.csv` | Each holding's weight, prices, price source and return |
| `data/screens.csv` | Each holding's score inputs (holder count, net buyers, avg weight) |
| `data/benchmarks_total_return.csv` | Dividend-reinvested SPY and QQQ windows |
| `data/price_gaps.csv` | Every price lookup that came back empty |
| `data/stats.json`, `data/tables.md` | All statistics, and the tables used here |
| `data/concentration.json`, `data/concentration.md` | Top 5/10/20/30, rank buckets and the tie-break check (from `concentration.py`, same `uv run` command as `analyze.py`) |

## Appendix: every window

| Screen quarter | Entry | Exit | Smart Score | SPX | QQQ | Excess vs SPX | Excess vs QQQ |
|---|---|---|---|---|---|---|---|
| 2018Q1 | 2018-05-16 | 2018-08-15 | -4.0% | +3.5% | +6.3% | -7.5% | -10.3% |
| 2018Q2 | 2018-08-15 | 2018-11-15 | -5.9% | -4.0% | -7.4% | -1.9% | +1.5% |
| 2018Q3 | 2018-11-15 | 2019-02-15 | +3.0% | +2.4% | +3.5% | +0.6% | -0.5% |
| 2018Q4 | 2019-02-15 | 2019-05-16 | +13.7% | +3.8% | +7.4% | +9.9% | +6.4% |
| 2019Q1 | 2019-05-16 | 2019-08-15 | +0.7% | -1.1% | -1.2% | +1.9% | +1.9% |
| 2019Q2 | 2019-08-15 | 2019-11-15 | +7.2% | +9.6% | +11.0% | -2.3% | -3.8% |
| 2019Q3 | 2019-11-15 | 2020-02-15 | +26.7% | +8.4% | +15.7% | +18.4% | +11.1% |
| 2019Q4 | 2020-02-15 | 2020-05-16 | -6.0% | -15.8% | -5.7% | +9.8% | -0.3% |
| 2020Q1 | 2020-05-16 | 2020-08-15 | +20.9% | +18.6% | +23.2% | +2.2% | -2.3% |
| 2020Q2 | 2020-08-15 | 2020-11-15 | +12.2% | +6.0% | +6.5% | +6.2% | +5.7% |
| 2020Q3 | 2020-11-15 | 2021-02-15 | +51.7% | +9.8% | +15.5% | +42.0% | +36.2% |
| 2020Q4 | 2021-02-15 | 2021-05-16 | -11.9% | +6.0% | -3.0% | -17.9% | -8.9% |
| 2021Q1 | 2021-05-16 | 2021-08-15 | +13.9% | +7.4% | +13.4% | +6.5% | +0.5% |
| 2021Q2 | 2021-08-15 | 2021-11-15 | +4.5% | +4.9% | +7.0% | -0.4% | -2.5% |
| 2021Q3 | 2021-11-15 | 2022-02-15 | -18.5% | -5.0% | -10.2% | -13.6% | -8.4% |
| 2021Q4 | 2022-02-15 | 2022-05-16 | -34.0% | -9.8% | -15.4% | -24.3% | -18.7% |
| 2022Q1 | 2022-05-16 | 2022-08-15 | +6.7% | +6.6% | +10.6% | +0.2% | -3.9% |
| 2022Q2 | 2022-08-15 | 2022-11-15 | -14.8% | -6.7% | -12.6% | -8.1% | -2.2% |
| 2022Q3 | 2022-11-15 | 2023-02-15 | +7.2% | +3.4% | +5.9% | +3.8% | +1.3% |
| 2022Q4 | 2023-02-15 | 2023-05-16 | -1.9% | -0.1% | +6.8% | -1.8% | -8.6% |
| 2023Q1 | 2023-05-16 | 2023-08-15 | +26.4% | +8.1% | +12.4% | +18.3% | +14.1% |
| 2023Q2 | 2023-08-15 | 2023-11-15 | +2.9% | +1.2% | +4.9% | +1.8% | -2.0% |
| 2023Q3 | 2023-11-15 | 2024-02-15 | +19.8% | +11.3% | +12.2% | +8.5% | +7.6% |
| 2023Q4 | 2024-02-15 | 2024-05-16 | +12.3% | +5.9% | +4.6% | +6.4% | +7.6% |
| 2024Q1 | 2024-05-16 | 2024-08-15 | +0.7% | +4.0% | +4.0% | -3.3% | -3.3% |
| 2024Q2 | 2024-08-15 | 2024-11-15 | +21.2% | +6.5% | +5.8% | +14.6% | +15.4% |
| 2024Q3 | 2024-11-15 | 2025-02-15 | +28.7% | +4.0% | +7.7% | +24.7% | +21.0% |
| 2024Q4 | 2025-02-15 | 2025-05-16 | -3.7% | -3.0% | -3.3% | -0.7% | -0.4% |
| 2025Q1 | 2025-05-16 | 2025-08-15 | +26.5% | +8.9% | +11.2% | +17.6% | +15.2% |
| 2025Q2 | 2025-08-15 | 2025-11-15 | +17.7% | +3.9% | +4.8% | +13.9% | +13.0% |
| 2025Q3 | 2025-11-15 | 2026-02-15 | +21.1% | +1.9% | -0.6% | +19.2% | +21.8% |
| 2025Q4 | 2026-02-15 | 2026-05-16 | +32.7% | +8.6% | +18.1% | +24.1% | +14.6% |
| 2026Q1 | 2026-05-16 | 2026-08-15 | +2.9% | +4.9% | +3.0% | -2.1% | -0.1% |
