"""
Statistics for the Smart Score backtest: outperformance vs SPX and QQQ and its significance.

Reads ./data written by run_backtest.py and writes ./data/stats.json and
./data/tables.md. Needs scipy and statsmodels, which the project venv does not
carry, so run it through uv rather than adding them to the Pipfile:

    uv run --no-project --with scipy --with statsmodels --with pandas --with numpy \
        python experiments/backtest_smart_score_avg_weight/analyze.py

Every window is one filing-date-to-filing-date hold (~a quarter, non-overlapping), so
window returns are treated as the independent observations.
"""

import json
from pathlib import Path

import numpy as np
import pandas as pd
import statsmodels.api as sm
from scipy import stats

DATA = Path(__file__).resolve().parent / "data"
REPO = Path(__file__).resolve().parents[2]
STRATEGY = "smart_score"
PRIMARY = {"SPX": "SPX", "QQQ": "QQQ"}
DRAWS = 20_000
BLOCK = 3
HAC_LAGS = 2
rng = np.random.default_rng(20260101)


def pct(x: float, digits: int = 1) -> str:
    """
    Format a fraction as a signed percentage string.
    """
    return f"{x * 100:+.{digits}f}%"


def pval(p: float) -> str:
    """
    Format a p-value, flooring tiny ones.
    """
    return "<0.001" if p < 0.001 else f"{p:.3f}"


def load() -> tuple[pd.DataFrame, pd.DataFrame]:
    """
    Window returns, one column per series, plus each window's dates and holdings count.
    """
    rows = pd.read_csv(DATA / "windows.csv")
    rows["key"] = np.where(rows.series_type == "strategy", rows.series_id, rows.label)
    wide = rows.pivot(index="quarter_in", columns="key", values="window_return")
    meta = (
        rows.drop_duplicates("quarter_in")
        .set_index("quarter_in")[["quarter_out", "entry_date", "exit_date"]]
        .join(
            rows[rows.series_id == STRATEGY]
            .set_index("quarter_in")[["n_stocks", "turnover"]]
            .rename_axis(None)
        )
    )
    tr = pd.read_csv(DATA / "benchmarks_total_return.csv").set_index("quarter_in")
    wide = wide.join(
        tr.rename(columns={"SPY_tr": "SPY (total return)", "QQQ_tr": "QQQ (total return)"})
    )
    return wide, meta


def years_spanned(meta: pd.DataFrame) -> float:
    """
    Calendar years from the first entry to the last exit.
    """
    return (pd.Timestamp(meta.exit_date.max()) - pd.Timestamp(meta.entry_date.min())).days / 365.25


def max_drawdown(returns: pd.Series) -> float:
    """
    Worst peak-to-trough fall of the compounded window series (window frequency).
    """
    wealth = (1 + returns).cumprod()
    return float((wealth / wealth.cummax() - 1).min())


def block_bootstrap_ci(d: np.ndarray, block: int) -> tuple[float, float]:
    """
    95% circular-block bootstrap interval of the mean (block=1 is the plain bootstrap).
    """
    n = len(d)
    blocks = -(-n // block)
    starts = rng.integers(0, n, size=(DRAWS, blocks))
    idx = (starts[:, :, None] + np.arange(block)[None, None, :]) % n
    means = d[idx.reshape(DRAWS, -1)[:, :n]].mean(axis=1)
    low, high = np.percentile(means, [2.5, 97.5])
    return float(low), float(high)


def excess_tests(d: pd.Series, ppy: float) -> dict:
    """
    Battery of tests that the mean per-window excess return is above zero.
    """
    x = d.to_numpy()
    n = len(x)
    t_one = stats.ttest_1samp(x, 0.0, alternative="greater")
    t_two = stats.ttest_1samp(x, 0.0)
    hac = sm.OLS(x, np.ones(n)).fit(
        cov_type="HAC", cov_kwds={"maxlags": HAC_LAGS, "use_correction": True}, use_t=True
    )
    wins = int((x > 0).sum())
    low_iid, high_iid = block_bootstrap_ci(x, 1)
    low_blk, high_blk = block_bootstrap_ci(x, BLOCK)
    log_x = np.log1p(d.attrs["strategy"]) - np.log1p(d.attrs["bench"])
    return {
        "n": n,
        "mean": float(x.mean()),
        "median": float(np.median(x)),
        "sd": float(x.std(ddof=1)),
        "se": float(x.std(ddof=1) / np.sqrt(n)),
        "t": float(t_one.statistic),
        "p_one": float(t_one.pvalue),
        "p_two": float(t_two.pvalue),
        "nw_t": float(hac.tvalues[0]),
        "nw_p_one": float(hac.pvalues[0] / 2 if hac.tvalues[0] > 0 else 1 - hac.pvalues[0] / 2),
        "wilcoxon_p_one": float(stats.wilcoxon(x, alternative="greater").pvalue),
        "wins": wins,
        "hit_rate": wins / n,
        "binom_p_one": float(stats.binomtest(wins, n, 0.5, alternative="greater").pvalue),
        "ci_iid": [low_iid, high_iid],
        "ci_block": [low_blk, high_blk],
        "info_ratio": float(x.mean() / x.std(ddof=1) * np.sqrt(ppy)),
        "log_excess_t_p_one": float(stats.ttest_1samp(log_x, 0.0, alternative="greater").pvalue),
        "lag1_autocorr": float(pd.Series(x).autocorr(1)),
        "min_detectable_mean": float(2.8 * x.std(ddof=1) / np.sqrt(n)),
    }


def regression(strategy: pd.Series, factors: pd.DataFrame, ppy: float) -> dict:
    """
    OLS of strategy window returns on benchmark window returns, HAC standard errors.
    """
    fit = sm.OLS(strategy.to_numpy(), sm.add_constant(factors.to_numpy())).fit(
        cov_type="HAC", cov_kwds={"maxlags": HAC_LAGS, "use_correction": True}, use_t=True
    )
    alpha = float(fit.params[0])
    return {
        "alpha_window": alpha,
        "alpha_annual": float((1 + alpha) ** ppy - 1),
        "alpha_t": float(fit.tvalues[0]),
        "alpha_p_one": float(fit.pvalues[0] / 2 if fit.tvalues[0] > 0 else 1 - fit.pvalues[0] / 2),
        "betas": {c: float(b) for c, b in zip(factors.columns, fit.params[1:], strict=True)},
        "beta_t": {c: float(t) for c, t in zip(factors.columns, fit.tvalues[1:], strict=True)},
        "r2": float(fit.rsquared),
    }


def compare(wide: pd.DataFrame, strategy: str, bench: str, ppy: float, years: float) -> dict:
    """
    Full comparison of one strategy series against one benchmark series.
    """
    s, b = wide[strategy], wide[bench]
    d = (s - b).rename("excess")
    d.attrs.update(strategy=s.to_numpy(), bench=b.to_numpy())
    up, down = b > 0, b <= 0
    wealth_s, wealth_b = float((1 + s).prod()), float((1 + b).prod())
    return {
        "strategy_cum": wealth_s - 1,
        "bench_cum": wealth_b - 1,
        "strategy_cagr": wealth_s ** (1 / years) - 1,
        "bench_cagr": wealth_b ** (1 / years) - 1,
        "terminal_wealth_ratio": wealth_s / wealth_b,
        "strategy_maxdd": max_drawdown(s),
        "bench_maxdd": max_drawdown(b),
        "tests": excess_tests(d, ppy),
        "capm": regression(s, b.to_frame(bench), ppy),
        "up_windows": int(up.sum()),
        "down_windows": int(down.sum()),
        "up_capture": float(s[up].mean() / b[up].mean()) if up.any() else None,
        "down_capture": float(s[down].mean() / b[down].mean()) if down.any() else None,
        "mean_in_down": [float(s[down].mean()), float(b[down].mean())] if down.any() else None,
        "wins_in_down": int((d[down] > 0).sum()),
    }


def leave_one_out(d: pd.Series) -> dict:
    """
    How much the t-test leans on a single window: its worst and best case when one is dropped.
    """
    ts = {q: float(stats.ttest_1samp(d.drop(q), 0.0).statistic) for q in d.index}
    worst = min(ts, key=ts.__getitem__)
    return {"min_t": ts[worst], "dropped": worst, "all_positive": all(t > 0 for t in ts.values())}


def sub_periods(wide: pd.DataFrame, meta: pd.DataFrame, bench: str) -> list[dict]:
    """
    Strategy vs benchmark inside each calendar year of the entry date, and two eras.
    """
    entry_year = pd.to_datetime(meta.entry_date).dt.year
    groups = {str(y): entry_year == y for y in sorted(entry_year.unique())}
    groups["2018-2021"] = entry_year <= 2021
    groups["2022-2026"] = entry_year >= 2022
    out = []
    for name, mask in groups.items():
        s, b = wide.loc[mask, STRATEGY], wide.loc[mask, bench]
        d = s - b
        row = {
            "period": name,
            "windows": int(mask.sum()),
            "strategy": float((1 + s).prod() - 1),
            "bench": float((1 + b).prod() - 1),
            "mean_excess": float(d.mean()),
            "wins": int((d > 0).sum()),
        }
        if mask.sum() >= 8:
            test = stats.ttest_1samp(d, 0.0, alternative="greater")
            row.update(t=float(test.statistic), p_one=float(test.pvalue))
        out.append(row)
    return out


def table(headers: list[str], rows: list[list[str]]) -> str:
    """
    Render a GitHub-flavoured markdown table.
    """
    lines = ["| " + " | ".join(headers) + " |", "|" + "|".join("---" for _ in headers) + "|"]
    lines += ["| " + " | ".join(r) + " |" for r in rows]
    return "\n".join(lines)


def holdings_profile(meta: pd.DataFrame) -> dict:
    """
    What the screen actually held: breadth, concentration and turnover.
    """
    screens = pd.read_csv(DATA / "screens.csv")
    per_window = screens.groupby("quarter_in")
    eff_n = per_window["weight"].apply(lambda w: 1 / float((w**2).sum()))
    return {
        "mean_holdings": float(meta.n_stocks.mean()),
        "mean_effective_n": float(eff_n.mean()),
        "mean_top_weight": float(per_window["weight"].max().mean()),
        "mean_top5_weight": float(per_window["weight"].apply(lambda w: w.nlargest(5).sum()).mean()),
        "mean_holder_count": float(screens.holder_count.mean()),
        "median_universe": float(per_window["universe_size"].first().median()),
        "mean_turnover_ex_first": float(meta.turnover.iloc[1:].mean()),
        "mean_smart_score": float(screens.smart_score.mean()),
    }


def app_consistency(wide: pd.DataFrame) -> dict | None:
    """
    Compare this run with the windows already published in database/performance.csv.
    """
    path = REPO / "database" / "performance.csv"
    if not path.exists():
        return None
    app = pd.read_csv(path)
    app = app[app.series_id == STRATEGY].set_index("quarter_in").window_return
    common = app.index.intersection(wide.index)
    if common.empty:
        return None
    diff = (wide.loc[common, STRATEGY] - app.loc[common]).abs()
    return {
        "windows": len(common),
        "max_abs_diff": float(diff.max()),
        "mean_abs_diff": float(diff.mean()),
        "identical_to_1e-4": int((diff < 1e-4).sum()),
        "published_cum": float((1 + app.loc[common]).prod() - 1),
        "this_run_cum_same_windows": float((1 + wide.loc[common, STRATEGY]).prod() - 1),
        "corr": float(wide.loc[common, STRATEGY].corr(app.loc[common])),
    }


def variant_returns() -> dict[str, pd.Series]:
    """
    Window returns of the same screens re-cut from holdings.csv under alternative treatments.
    """
    h = pd.read_csv(DATA / "holdings.csv").dropna(subset=["ret"])
    h["contrib"] = h.weight / h.groupby("quarter_in").weight.transform("sum") * h.ret

    def aggregate(frame: pd.DataFrame, weights: pd.Series) -> pd.Series:
        """
        Weight-normalised return per window.
        """
        by = frame["quarter_in"]
        return (weights * frame.ret).groupby(by).sum() / weights.groupby(by).sum()

    clean = h[(h.entry_source == "market") & (h.exit_source == "market")]
    best = h.loc[h.groupby("quarter_in").contrib.idxmax()].index
    without_best = h.drop(best)
    return {
        "As run (headline)": aggregate(h, h.weight),
        "Market-priced holdings only": aggregate(clean, clean.weight),
        "Drop each window's best holding": aggregate(without_best, without_best.weight),
        "Equal-weight the same names": aggregate(h, pd.Series(1.0, index=h.index)),
    }


def variant_table(wide: pd.DataFrame, years: float) -> tuple[str, dict]:
    """
    Sensitivity table: each re-cut against SPX and QQQ, with the beta-adjusted alpha t-stat.
    """
    rows, raw = [], {}
    for name, series in variant_returns().items():
        s = series.reindex(wide.index)
        wealth = float((1 + s).prod())
        cells = [name, pct(wealth - 1, 0), pct(wealth ** (1 / years) - 1)]
        raw[name] = {"cum": wealth - 1}
        for bench in PRIMARY:
            d = s - wide[bench]
            t = stats.ttest_1samp(d, 0.0, alternative="greater")
            reg = regression(s, wide[bench].to_frame(bench), len(s) / years)
            cells += [
                pct(d.mean(), 2),
                f"{t.statistic:.2f} / {pval(t.pvalue)}",
                f"{reg['alpha_t']:.2f}",
            ]
            raw[name][bench] = {
                "mean_excess": float(d.mean()),
                "t": float(t.statistic),
                "p": float(t.pvalue),
                "alpha_t": reg["alpha_t"],
            }
        rows.append(cells)
    headers = ["Variant", "Cum.", "CAGR"]
    for bench in PRIMARY:
        headers += [f"Mean excess vs {bench}", "t / p (1-sided)", f"Alpha t vs {bench}"]
    return table(headers, rows), raw


def risk_table(wide: pd.DataFrame, ppy: float, years: float) -> str:
    """
    Volatility, return-per-risk and beta for the strategy and each benchmark.
    """
    rows = []
    for name in ["smart_score", "SPX", "QQQ"]:
        r = wide[name]
        vol = float(r.std(ddof=1) * np.sqrt(ppy))
        cagr = float((1 + r).prod() ** (1 / years) - 1)
        rows.append(
            [
                "Smart Score" if name == "smart_score" else name,
                pct(cagr),
                f"{vol * 100:.1f}%",
                f"{cagr / vol:.2f}",
                f"{(r < 0).sum()}/{len(r)}",
                pct(float(r.min()), 1),
                pct(max_drawdown(r), 0),
            ]
        )
    return table(
        [
            "Series",
            "CAGR",
            "Ann. vol (window returns)",
            "CAGR / vol",
            "Down windows",
            "Worst window",
            "Max DD",
        ],
        rows,
    )


def window_appendix(wide: pd.DataFrame, meta: pd.DataFrame) -> str:
    """
    Every window: dates, Smart Score, SPX, QQQ and the excess over each.
    """
    rows = [
        [
            q,
            meta.loc[q, "entry_date"],
            meta.loc[q, "exit_date"],
            pct(wide.loc[q, "smart_score"]),
            pct(wide.loc[q, "SPX"]),
            pct(wide.loc[q, "QQQ"]),
            pct(wide.loc[q, "smart_score"] - wide.loc[q, "SPX"]),
            pct(wide.loc[q, "smart_score"] - wide.loc[q, "QQQ"]),
        ]
        for q in wide.index
    ]
    return table(
        [
            "Screen quarter",
            "Entry",
            "Exit",
            "Smart Score",
            "SPX",
            "QQQ",
            "Excess vs SPX",
            "Excess vs QQQ",
        ],
        rows,
    )


def main() -> None:
    """
    Compute every statistic and write stats.json and tables.md.
    """
    wide, meta = load()
    years = years_spanned(meta)
    n = len(wide)
    ppy = n / years
    results: dict = {
        "windows": n,
        "first_entry": meta.entry_date.min(),
        "last_exit": meta.exit_date.max(),
        "years": years,
        "periods_per_year": ppy,
        "holdings": holdings_profile(meta),
        "app_consistency": app_consistency(wide),
        "primary": {},
        "robustness": {},
        "subperiods": {},
        "leave_one_out": {},
    }
    for label in PRIMARY:
        results["primary"][label] = compare(wide, "smart_score", label, ppy, years)
        results["leave_one_out"][label] = leave_one_out(wide["smart_score"] - wide[label])
        results["subperiods"][label] = sub_periods(wide, meta, label)
    for label in ("SPY", "NDX", "SPY (total return)", "QQQ (total return)"):
        if label in wide:
            results["robustness"][label] = compare(wide, "smart_score", label, ppy, years)
    results["two_factor"] = regression(
        wide["smart_score"],
        pd.DataFrame({"SPX": wide["SPX"], "QQQ-SPX": wide["QQQ"] - wide["SPX"]}),
        ppy,
    )
    results["bonferroni_note"] = "two primary benchmarks: multiply a one-sided p by 2"
    if "avg_portfolio" in wide:
        results["universe_control"] = {
            "vs_avg_portfolio": compare(wide, "smart_score", "avg_portfolio", ppy, years),
            "avg_portfolio_vs_SPX": compare(wide, "avg_portfolio", "SPX", ppy, years),
            "avg_portfolio_vs_QQQ": compare(wide, "avg_portfolio", "QQQ", ppy, years),
        }

    variants_md, results["variants"] = variant_table(wide, years)
    (DATA / "stats.json").write_text(json.dumps(results, indent=2), encoding="utf-8")

    summary_rows, test_rows, reg_rows = [], [], []
    for label, res in {**results["primary"], **results["robustness"]}.items():
        t = res["tests"]
        summary_rows.append(
            [
                label,
                pct(res["strategy_cum"], 0),
                pct(res["bench_cum"], 0),
                pct(res["strategy_cagr"]),
                pct(res["bench_cagr"]),
                f"{res['terminal_wealth_ratio']:.2f}x",
                pct(res["strategy_maxdd"], 0),
                pct(res["bench_maxdd"], 0),
            ]
        )
        test_rows.append(
            [
                label,
                pct(t["mean"], 2),
                f"{t['t']:.2f}",
                pval(t["p_one"]),
                f"{t['nw_t']:.2f} / {pval(t['nw_p_one'])}",
                pval(t["wilcoxon_p_one"]),
                f"{t['wins']}/{t['n']} ({pval(t['binom_p_one'])})",
                f"[{pct(t['ci_iid'][0], 1)}, {pct(t['ci_iid'][1], 1)}]",
                f"[{pct(t['ci_block'][0], 1)}, {pct(t['ci_block'][1], 1)}]",
                f"{t['info_ratio']:.2f}",
            ]
        )
        c = res["capm"]
        key = next(iter(c["betas"]))
        reg_rows.append(
            [
                label,
                f"{c['betas'][key]:.2f}",
                pct(c["alpha_window"], 2),
                pct(c["alpha_annual"]),
                f"{c['alpha_t']:.2f} / {pval(c['alpha_p_one'])}",
                f"{c['r2']:.2f}",
            ]
        )
    tf = results["two_factor"]
    sections = [
        "### Cumulative performance\n\n"
        + table(
            [
                "vs",
                "Smart Score cum.",
                "Bench cum.",
                "Smart Score CAGR",
                "Bench CAGR",
                "Wealth ratio",
                "Smart Score max DD",
                "Bench max DD",
            ],
            summary_rows,
        ),
        "### Excess return per window (Smart Score minus benchmark)\n\n"
        + table(
            [
                "vs",
                "Mean excess",
                "t",
                "p (1-sided)",
                "Newey-West t / p",
                "Wilcoxon p",
                "Windows won (binom p)",
                "95% CI iid bootstrap",
                f"95% CI block-{BLOCK} bootstrap",
                "Info ratio (ann.)",
            ],
            test_rows,
        ),
        "### Single-factor regression (Smart Score on benchmark)\n\n"
        + table(
            ["vs", "Beta", "Alpha / window", "Alpha annualised", "Alpha t / p (1-sided)", "R²"],
            reg_rows,
        ),
        "### Two-factor regression (SPX and the QQQ-SPX spread)\n\n"
        + table(
            ["Term", "Coefficient", "t"],
            [
                ["alpha / window", pct(tf["alpha_window"], 2), f"{tf['alpha_t']:.2f}"],
                *[[k, f"{v:.2f}", f"{tf['beta_t'][k]:.2f}"] for k, v in tf["betas"].items()],
                ["R²", f"{tf['r2']:.2f}", ""],
            ],
        ),
    ]
    for label in PRIMARY:
        rows = [
            [
                s["period"],
                str(s["windows"]),
                pct(s["strategy"], 0),
                pct(s["bench"], 0),
                pct(s["mean_excess"], 2),
                f"{s['wins']}/{s['windows']}",
                f"{s['t']:.2f} / {pval(s['p_one'])}" if "t" in s else "n/a (n<8)",
            ]
            for s in results["subperiods"][label]
        ]
        sections.append(
            f"### Sub-periods vs {label}\n\n"
            + table(
                [
                    "Period",
                    "Windows",
                    "Smart Score",
                    label,
                    "Mean excess",
                    "Won",
                    "t / p (1-sided)",
                ],
                rows,
            )
        )
    sections.append("### Risk\n\n" + risk_table(wide, ppy, years))
    sections.append(
        "### Sensitivity of the headline to how the screens are priced and weighted\n\n"
        + variants_md
    )
    sections.append("### Every window\n\n" + window_appendix(wide, meta))
    (DATA / "tables.md").write_text("\n\n".join(sections) + "\n", encoding="utf-8")
    print("\n\n".join(sections))
    print("\nholdings:", json.dumps(results["holdings"], indent=2))
    print("app consistency:", results["app_consistency"])
    print("leave-one-out:", json.dumps(results["leave_one_out"], indent=2))
    if "universe_control" in results:
        print(
            "universe control:",
            json.dumps(results["universe_control"]["vs_avg_portfolio"]["tests"], indent=2),
        )


if __name__ == "__main__":
    main()
