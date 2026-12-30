# QQQ 0DTE research

Can a shorter holding period and a directional forecast improve same-day QQQ option trades after costs? This Python project compares two strategies on the same rolling calendar. It uses Black–Scholes and Monte Carlo to choose a strike and planned exit, then measures the outcome with either QuantLib synthetic prices or historical OPRA quotes. It never places orders.

**[V3 early exit study](EXIT_STUDY.md)** · Filtering the upgraded strategy for at least $5 of modeled net profit and taking profits at 5% of the entry premium produced **65 wins in 90 trades (72.22%), +$482.00 net and $407.50 maximum drawdown**. This exploratory replay reused the same historical period. An extra $6 of round-trip costs per trade reduced net P&L to −$93.00.

Both original strategies lost money when historical quotes replaced synthetic prices. V3 uses the upgraded strategy’s existing strikes and exit deadlines.

## Historical results

January 6, 2023 through September 30, 2025 · 675 eligible sessions after warm-up · one long contract at most per model per day · USD

| Price source and exit treatment | Strategy | Wins / trades | Win rate | Net P&L | Max drawdown |
|---|---|---:|---:|---:|---:|
| OPRA, filtered entries and early exits | [V3](EXIT_STUDY.md) | 65 / 90 | 72.22% | +$482.00 | $407.50 |
| OPRA, positive exit bid | Current | 23 / 86 | 26.74% | −$677.80 | $1,103.30 |
| OPRA, positive exit bid | Upgraded | 40 / 110 | 36.36% | −$57.00 | $608.70 |
| OPRA, zero recovery on no bid | Current | 23 / 88 | 26.14% | −$796.40 | $1,135.90 |
| OPRA, zero recovery on no bid | Upgraded | 40 / 110 | 36.36% | −$57.00 | $608.70 |
| QuantLib synthetic | Current | 20 / 68 | 29.41% | +$1,111.60 | $860.70 |
| QuantLib synthetic | Upgraded | 43 / 119 | 36.13% | +$169.30 | $648.30 |

Two current positions had no exit bid. Omitting them favors the current system. The zero-recovery scenario charges the full debit and round-trip fees for each and assumes no sale proceeds. It is a stress assumption, not an observed fill. No selected exit record was missing.

The quote replay reevaluates all 411 model signals across 269 distinct dates, including signals previously rejected on synthetic expected value. It requests five strikes per date on the indicated side, or 1,345 contracts. Two dates had incomplete entry chains for both systems (2024-02-16 and 2024-09-30). One further current signal had no valid two-sided market (2023-12-27). These decisions are excluded from both OPRA scenarios. This targeted sample does not cover the entire QQQ chain.

[Annual OPRA breakdown](summary.csv) · [Zero-recovery scenario](zero_recovery.csv) · [Annual synthetic breakdown](comparison.csv)

## Architecture

```mermaid
flowchart TD
  subgraph A["1 · Rolling research window"]
    B["QQQ, NQ and ES minute bars"] --> C["Align New York sessions and check coverage"]
    C --> D["Prior sessions only · GARCH, HMM and ridge fits"]
    C --> E["Opening returns through 09:59 ET"]
    D --> F{"Direction and regime agree?"}
    E --> F
    F -->|No| X["Skip session"]
  end
  subgraph P["2 · Choose one pricing source per run"]
    G["Historical option prints and spread sample"] --> H["QuantLib · intraday IV surface and modeled spread"]
    I["Local OPRA.PILLAR CBBO-1m"] --> J["Exact minute, contract, price and size checks"]
  end
  subgraph S["3 · Select at 10:00 ET"]
    F -->|Yes| K["Five strikes on the confirmed side"]
    H -->|Synthetic entry| K
    J -->|Historical entry| K
    K --> L["Infer IV from midpoint and simulate 2,000 paths"]
    L --> M["Black–Scholes repricing across five horizons"]
    M --> N{"Highest net expected value positive?"}
    N -->|No| X
  end
  subgraph R["4 · Replay after selection"]
    N -->|Yes| O["Lock contract and planned exit"]
    O --> Q["Current · fixed exit"]
    O --> T["Upgraded · first stop, reversal or time limit"]
    U["Post-entry underlying and futures bars"] --> T
    Q --> V["Read exit bid from the same pricing source"]
    T --> V
    V --> W["Ledger, coverage, no-bid scenario and drawdown"]
  end
  subgraph V3["5 · Optional historical exit study"]
    W -->|Upgraded OPRA entries| Y["Require at least $5 modeled net profit"]
    Y --> Z["First bid reaching 5% net or original exit"]
    Z --> A1["Cost and timing sensitivity"]
  end
  classDef source fill:#def2ff,stroke:#256088,color:#102c40
  classDef result fill:#d9f5e8,stroke:#20795b,color:#123a30
  class B,G,I,U source
  class W result
```

The two pricing branches run separately. The historical branch reuses the direction, volatility and forecast from the walk-forward run. It discards synthetic trade choices. For efficient quote requests, `prepare_nbbo.py` precomputes the possible stopping times. The selector sees entry quotes and planned horizons only. After selection, `nbbo_replay.py` looks up the stopping time corresponding to the chosen horizon.

## Reproducible uncertainty and held-out reporting

The local historical ledgers can be resampled by trading date rather than by
individual contract. This preserves same-day correlation and produces P&L and
win-rate confidence intervals without assuming trade independence:

```sh
python -B uncertainty.py local/trades.csv --out local/uncertainty.csv
python -B uncertainty.py local/exit_study/selected.csv \
  --out local/exit_study/uncertainty.csv
```

The bootstrap is a robustness diagnostic, not a guarantee of live fills. Results
must be reported separately for 2023-24 and 2025. The first period is model
development; 2025 is the exploratory held-out period.

## Quick start

Use Python with New York timezone data. The reference run used Python 3.9.6. From the repository root on macOS or Linux, run the offline example before obtaining any market data.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -B -m unittest
python -B replay_0dte.py sample.csv --out results.csv --audit ranking.csv
```

The 33 tests and the illustrative CSV require no account. The example selects the 619 call at 15:25 ET for a planned 15:55 exit. The midpoint implies 23.93% volatility. Estimated net value is $28.69. The example buys at a $1.16 ask and exits at a $1.50 bid. After $2 slippage and $1.30 fees, the result is **+$30.70**. This fixture is separate from the historical study.

## Reproduce the study

### 1. Build the synthetic benchmark and signal list

```sh
python -B multiyear.py
python -B prepare_nbbo.py
```

The first command downloads roughly 865 MB into `data/` on first use. [The source manifest](sources.csv) pins URLs and SHA-256 checksums for [Syncster minute bars](https://huggingface.co/datasets/syncster-data/historical-market-data) and [October 2022 option calibration data](https://github.com/Darthh/Nasdaq-QQQ-Options-Data). Keep the default directory for the second command. Inspect `multiyear_results/coverage.csv` and `multiyear_results/comparison.csv`. The second command creates `signals.csv` and `requests.csv` locally.

### 2. Supply licensed quotes

Use existing local files when available. The repository contains no historical OPRA downloads or keys. With a Databento key already supplied through the environment, optional `python estimate.py` calls pricing metadata only. A price estimate does not verify credit eligibility. Obtaining new data may incur charges.

To match the reference files, group `requests.csv` by date. Preserve spaces in the raw OCC symbols. Use [Databento](https://databento.com/docs/schemas/bbo) dataset `OPRA.PILLAR`, schema `cbbo-1m`, and input type `raw_symbol`. Request 09:59 New York time through one minute past the latest listed time, exclusive. Save each compressed DBN file as `cbbo/YYYY-MM-DD.dbn.zst`. The replay expects all 269 dates and exact interval-end timestamps. It does not interpolate quotes.

### 3. Replay and audit

```sh
python -B nbbo_replay.py cbbo local
python -B sensitivity.py local
```

Compare `local/summary.csv` and `local/zero_recovery.csv` with the checked-in aggregates. Inspect `local/decisions.csv` for passes and missing markets, `local/trades.csv` for selected strikes, planned and actual exits, and `local/coverage.csv` for daily record counts. Keep detailed ledgers and raw data local.

## Model specification

| Component | Current | Upgraded |
|---|---|---|
| Entry | NQ and ES agree, trend probability above 0.5 | Same, plus forecast sign agreement |
| Hidden Markov model | 20 sessions of NQ five-minute sign persistence | 40 sessions split by NQ opening direction |
| Log drift | Zero | 40-session ridge forecast capped at one 30-minute standard deviation, applied over the first 30 minutes |
| Planned holding periods | 60, 120, 180, 240, 285 minutes | 5, 15, 30, 60, 90 minutes |
| Early exits | None | One 30-minute standard deviation trailing stop checked each minute, or both futures reversing over ten minutes checked every five minutes from 10:10 |

Both use a rolling 20-session GARCH(1,1) volatility estimate. Ridge inputs include the three opening returns, QQQ five-minute momentum and opening realized movement. The model standardizes within the training window and uses a penalty of 20 with an unpenalized intercept.

`monte_carlo.py` generates seeded antithetic paths. `qqq_0dte.py` and `replay_0dte.py` infer implied volatility and reprice each option with remaining calendar time, a 4% rate and zero dividends. Ranking holds each strike’s IV flat and deducts half the entry spread from modeled exit value along with trading costs. It optimizes fixed horizons before applying early exits. In the synthetic benchmark, `synthetic.py` builds time-varying prices from prior call prints at six checkpoints and five strike offsets, with spreads calibrated by option side and strike distance.

## Accounting and limitations

- A quoted round trip earns `100 × (exit bid − entry ask − 0.02) − 1.30` dollars. The bid/ask spread is already included. Fees exclude data access, taxes and any additional broker charges.
- A win has positive net P&L. Maximum drawdown is the largest decline from the running peak of cumulative closed P&L, starting at zero. Yearly rows reset the peak. Intratrade risk can be larger.
- Of 715 eligible sessions starting November 2022, 40 seeded training. Each subsequent fit uses earlier sessions. Full-session bar availability is a retrospective filter. Reusing this calendar for the quote comparison does not create a new untouched holdout.
- Minute snapshots cannot establish execution, queue priority, latency or market impact. The European approximation omits early exercise and dividends. The synthetic spread proxy comes from closing markets. Neither replay establishes live profitability.
