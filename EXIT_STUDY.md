# V3 · Early profit-taking study

V3 kept 90 of the upgraded model’s 110 entries. It closed 63 positions early. The average winner earned $30.93 while the average loser cost $61.14. The 2025 result turns negative when its largest winner is removed.

| Period | Wins / trades | Win rate | Net P&L | Max drawdown | Net excluding best trade |
|---|---:|---:|---:|---:|---:|
| 2023 | 16 / 20 | 80.00% | +$108.00 | $82.10 | +$56.30 |
| 2024 | 25 / 36 | 69.44% | +$166.20 | $349.40 | +$102.50 |
| 2025 through September | 24 / 34 | 70.59% | +$207.80 | $407.50 | −$19.90 |
| **Full period** | **65 / 90** | **72.22%** | **+$482.00** | **$407.50** | **+$254.30** |

## Execution sensitivity

| Replay assumption | Win rate | Net P&L | Max drawdown |
|---|---:|---:|---:|
| Same observed bid, standard costs | 72.22% | +$482.00 | $407.50 |
| Next usable bid, standard costs | 64.44% | +$722.00 | $413.50 |
| Extra $2 per round trip | 71.11% | +$315.00 | $417.50 |
| Extra $4 per round trip | 67.78% | +$78.00 | $501.80 |
| Extra $6 per round trip | 64.44% | −$93.00 | $651.20 |

The delay and cost tests are separate. The better net result at the next bid is sample-specific. Historical snapshots cannot establish achievable fills.

[Target and filter comparisons](studies/v3/targets.csv) · [Annual cost sensitivity](studies/v3/sensitivity.csv) · [Original replay](README.md)

## Reproduce locally

After the README's historical replay, run the following from the project root. These steps use local files only.

```sh
python -B expand_quotes.py
python -B exit_study.py local/decisions.csv dcsv local/exit_study
```

Keep dcsv/ and local/ private. Use an empty dcsv directory when changing datasets. The study preserves the historical selector's chosen strikes and original exit deadlines. It cannot measure new entries or reoptimize expected value under a shortened holding period.

## Selection and limitations

For each model, compare all entries, spreads of at most two cents, and expected net value of at least $5. Compare the original exit with profit targets of 5%, 10%, 15%, 20% and 30% of entry ask times 100. Choose the highest 2023–24 win rate among profitable same-snapshot variants with at least 50 entries, using net P&L to break ties. The current system had no qualifying variant. The upgraded system selected the $5 filter and 5% target. 2025 is a previously examined period, so its results are exploratory.

Exit at the first observed positive-size bid meeting the net target or at the original exit, whichever comes first. One of 90 selected paths had incomplete intermediate bid coverage. Skip unusable observations without interpolation. Target checks include the spread, $2 round-trip slippage and $1.30 fees. A snapshot may overshoot the threshold. An actual resting limit could capture less. The delay column in targets.csv shifts a triggered sale to the next usable observation, capped at the original exit. Zero means same observation. No-bid terminal exits assume zero recovery.

The selected variant in sensitivity.csv keeps entries fixed, adds the specified round-trip costs and retests the trigger. The excluding_best column removes the single largest winner within each period. selected.csv is a local ledger. See README.md for pricing and sampling limitations.

## Out-of-sample status

The 2023-24 model and exit variant were used to inspect the historical target
selection; 2025 was retained as a final held-out diagnostics period. Results
for 2025 are therefore more credible than the aggregate only if they are
reported separately and not followed by another rule change.

Use `uncertainty.py` with the local selected trade ledger to report date-clustered
bootstrap intervals:

```sh
python -B uncertainty.py local/exit_study/selected.csv \
  --out local/exit_study/uncertainty.csv
```
