### Hold the top N by Smart Score

| Top N | Eff. N | Cum. | CAGR | Vol | Max DD | Excess vs SPX | t / p | Won | Beta | Alpha t | Excess vs QQQ | t / p | Won | Alpha t |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 5 | 4.0 | +468% | +23.4% | 42% | -64% | +4.11% | 1.32 / 0.098 | 21/33 | 1.77 | 0.33 | +2.65% | 0.88 / 0.192 | 19/33 | 0.20 |
| 10 | 7.4 | +376% | +20.8% | 38% | -66% | +3.26% | 1.19 / 0.121 | 19/33 | 1.79 | 0.13 | +1.80% | 0.77 / 0.223 | 17/33 | -0.54 |
| 20 | 14.1 | +770% | +30.0% | 38% | -59% | +5.01% | 1.93 / 0.031 | 20/33 | 2.03 | 0.43 | +3.55% | 1.57 / 0.063 | 19/33 | 0.02 |
| 30 | 19.7 | +884% | +31.9% | 34% | -51% | +5.05% | 2.21 / 0.017 | 21/33 | 1.81 | 0.75 | +3.59% | 1.87 / 0.035 | 17/33 | 0.43 |

### Rank buckets (disjoint books within the 30)

| Rank bucket | Cum. | Mean window return | Mean excess vs SPX | t / p (1-sided) |
|---|---|---|---|---|
| 1-5 | +468% | +7.57% | +4.11% | 1.32 / 0.098 |
| 6-10 | +265% | +6.37% | +2.92% | 0.79 / 0.216 |
| 11-20 | +1334% | +10.26% | +6.81% | 2.33 / 0.013 |
| 21-30 | +1233% | +9.16% | +5.71% | 2.50 / 0.009 |

Mean within-window rank correlation with return (higher rank = better): +0.008, t = 0.26, p = 0.796 (two-sided), positive in 20/33 windows.

Windows where the score at the cut-off ties with the next name: {5: 3, 10: 3, 20: 6}.

### Random tie-breaking at the cut-off (1,000 draws)

| Top N | Mean excess vs SPX (5th / median / 95th pct) | t (5th / median / 95th pct) | Share of draws with p < 0.05 |
|---|---|---|---|
| 5 | +3.82% / +4.06% / +4.11% | 1.21 / 1.30 / 1.32 | 0% |
| 10 | +3.16% / +3.26% / +3.35% | 1.16 / 1.19 / 1.22 | 0% |
