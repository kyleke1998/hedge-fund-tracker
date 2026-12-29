"""
Concentration sensitivity: the same Smart Score screen held at 5, 10, 20 and 30 names.

Takes the top-N of the ranked 30 holdings already priced in data/holdings.csv, so it
needs no new price lookups. Weights stay Avg_Portfolio_Pct renormalised over the
subset, exactly as `build_screen` does for any `top_n`. Also reports rank buckets,
the within-window rank/return correlation, and how much the answer moves when tied
scores at the cut-off are broken randomly instead of by the app's stable sort.

    uv run --no-project --with scipy --with statsmodels --with pandas --with numpy \
        python experiments/backtest_smart_score_avg_weight/concentration.py
"""

import json

import numpy as np
import pandas as pd
from analyze import (
    DATA,
    compare,
    load,
    max_drawdown,
    pct,
    pval,
    table,
    years_spanned,
)
from scipy import stats

SIZES = (5, 10, 20, 30)
BUCKETS = ((1, 5), (6, 10), (11, 20), (21, 30))
RESHUFFLES = 1_000
rng = np.random.default_rng(20261023)


def ranked_holdings() -> pd.DataFrame:
    """
    Holdings with their Smart Score and rank (1 = best), verified to line up row for row.
    """
    holdings = pd.read_csv(DATA / "holdings.csv")
    screens = pd.read_csv(DATA / "screens.csv")
    if not (
        (holdings.ticker.values == screens.ticker.values).all()
        and (holdings.quarter_in.values == screens.quarter_in.values).all()
    ):
        raise AssertionError("holdings.csv and screens.csv are not in the same order")
    holdings["smart_score"] = screens.smart_score.values
    holdings["rank"] = holdings.groupby("quarter_in").cumcount() + 1
    return holdings.dropna(subset=["ret"])


def subset_returns(h: pd.DataFrame, mask: pd.Series) -> pd.Series:
    """
    Weight-normalised window return of the rows selected by `mask`.
    """
    sub = h[mask]
    by = sub["quarter_in"]
    return (sub.weight * sub.ret).groupby(by).sum() / sub.weight.groupby(by).sum()


def shape(h: pd.DataFrame, n: int) -> tuple[float, float]:
    """
    Mean effective number of positions and mean largest weight for the top-n book.
    """
    sub = h[h["rank"] <= n]
    w = sub.weight / sub.groupby("quarter_in").weight.transform("sum")
    eff = 1 / (w**2).groupby(sub["quarter_in"]).sum()
    return float(eff.mean()), float(w.groupby(sub["quarter_in"]).max().mean())


def tie_shuffle(h: pd.DataFrame, wide: pd.DataFrame, n: int) -> dict:
    """
    Re-draw the top-n many times, breaking exact score ties at random.
    """
    quarters = dict(iter(h.groupby("quarter_in")))
    spx = wide["SPX"].to_numpy()
    results = []
    for _ in range(RESHUFFLES):
        returns = []
        for q in wide.index:
            g = quarters[q]
            order = np.lexsort((rng.random(len(g)), -g.smart_score.round(9).to_numpy()))[:n]
            w, r = g.weight.to_numpy()[order], g.ret.to_numpy()[order]
            returns.append(float((w * r).sum() / w.sum()))
        d = np.array(returns) - spx
        t = d.mean() / (d.std(ddof=1) / np.sqrt(len(d)))
        results.append((d.mean(), t))
    means, ts = np.array(results).T
    ps = stats.t.sf(ts, len(wide) - 1)
    return {
        "mean_excess_p5_p50_p95": [float(x) for x in np.percentile(means, [5, 50, 95])],
        "t_p5_p50_p95": [float(x) for x in np.percentile(ts, [5, 50, 95])],
        "share_p_below_0.05": float((ps < 0.05).mean()),
    }


def main() -> None:
    """
    Build the top-N series, test each against SPX and QQQ, and write the tables.
    """
    wide, meta = load()
    years = years_spanned(meta)
    ppy = len(wide) / years
    h = ranked_holdings()

    wide = wide.copy()
    for n in SIZES:
        wide[f"top{n}"] = subset_returns(h, h["rank"] <= n).reindex(wide.index)
    if not np.allclose(wide["top30"], wide["smart_score"], atol=1e-6):
        raise AssertionError("top-30 does not reproduce the headline series")

    results: dict = {"sizes": {}, "buckets": {}}
    rows = []
    for n in SIZES:
        key = f"top{n}"
        eff_n, top_w = shape(h, n)
        spx = compare(wide, key, "SPX", ppy, years)
        qqq = compare(wide, key, "QQQ", ppy, years)
        results["sizes"][n] = {"SPX": spx, "QQQ": qqq, "effective_n": eff_n, "top_weight": top_w}
        r = wide[key]
        vol = float(r.std(ddof=1) * np.sqrt(ppy))
        rows.append(
            [
                str(n),
                f"{eff_n:.1f}",
                pct(spx["strategy_cum"], 0),
                pct(spx["strategy_cagr"]),
                f"{vol * 100:.0f}%",
                pct(max_drawdown(r), 0),
                pct(spx["tests"]["mean"], 2),
                f"{spx['tests']['t']:.2f} / {pval(spx['tests']['p_one'])}",
                f"{spx['tests']['wins']}/33",
                f"{spx['capm']['betas']['SPX']:.2f}",
                f"{spx['capm']['alpha_t']:.2f}",
                pct(qqq["tests"]["mean"], 2),
                f"{qqq['tests']['t']:.2f} / {pval(qqq['tests']['p_one'])}",
                f"{qqq['tests']['wins']}/33",
                f"{qqq['capm']['alpha_t']:.2f}",
            ]
        )
    sizes_md = table(
        [
            "Top N",
            "Eff. N",
            "Cum.",
            "CAGR",
            "Vol",
            "Max DD",
            "Excess vs SPX",
            "t / p",
            "Won",
            "Beta",
            "Alpha t",
            "Excess vs QQQ",
            "t / p",
            "Won",
            "Alpha t",
        ],
        rows,
    )

    bucket_rows = []
    for low, high in BUCKETS:
        s = subset_returns(h, h["rank"].between(low, high)).reindex(wide.index)
        d = s - wide["SPX"]
        t = stats.ttest_1samp(d, 0.0, alternative="greater")
        results["buckets"][f"{low}-{high}"] = {
            "mean_window": float(s.mean()),
            "cum": float((1 + s).prod() - 1),
            "mean_excess_spx": float(d.mean()),
            "t": float(t.statistic),
        }
        bucket_rows.append(
            [
                f"{low}-{high}",
                pct(float((1 + s).prod() - 1), 0),
                pct(float(s.mean()), 2),
                pct(float(d.mean()), 2),
                f"{t.statistic:.2f} / {pval(t.pvalue)}",
            ]
        )
    buckets_md = table(
        ["Rank bucket", "Cum.", "Mean window return", "Mean excess vs SPX", "t / p (1-sided)"],
        bucket_rows,
    )

    ic = h.groupby("quarter_in").apply(
        lambda g: g["rank"].corr(g.ret, method="spearman"), include_groups=False
    )
    ic_test = stats.ttest_1samp(-ic, 0.0)
    results["rank_ic"] = {
        "mean": float(-ic.mean()),
        "t": float(ic_test.statistic),
        "p_two": float(ic_test.pvalue),
        "windows_positive": int((-ic > 0).sum()),
    }

    shuffles = {n: tie_shuffle(h, wide, n) for n in (5, 10)}
    results["tie_shuffle"] = shuffles
    shuffle_md = table(
        [
            "Top N",
            "Mean excess vs SPX (5th / median / 95th pct)",
            "t (5th / median / 95th pct)",
            "Share of draws with p < 0.05",
        ],
        [
            [
                str(n),
                " / ".join(pct(x, 2) for x in s["mean_excess_p5_p50_p95"]),
                " / ".join(f"{x:.2f}" for x in s["t_p5_p50_p95"]),
                f"{s['share_p_below_0.05'] * 100:.0f}%",
            ]
            for n, s in shuffles.items()
        ],
    )

    ties = h.pivot(index="quarter_in", columns="rank", values="smart_score").pipe(
        lambda p: {n: int(((p[n] - p[n + 1]).abs() < 1e-9).sum()) for n in (5, 10, 20)}
    )
    results["boundary_ties"] = ties

    sections = [
        "### Hold the top N by Smart Score\n\n" + sizes_md,
        "### Rank buckets (disjoint books within the 30)\n\n" + buckets_md,
        (
            "Mean within-window rank correlation with return (higher rank = better): "
            f"{-ic.mean():+.3f}, t = {ic_test.statistic:.2f}, p = {pval(ic_test.pvalue)} "
            f"(two-sided), positive in {int((-ic > 0).sum())}/33 windows."
        ),
        f"Windows where the score at the cut-off ties with the next name: {ties}.",
        "### Random tie-breaking at the cut-off (1,000 draws)\n\n" + shuffle_md,
    ]
    (DATA / "concentration.json").write_text(
        json.dumps(results, indent=2, default=float), encoding="utf-8"
    )
    (DATA / "concentration.md").write_text("\n\n".join(sections) + "\n", encoding="utf-8")
    print("\n\n".join(sections))


if __name__ == "__main__":
    main()
