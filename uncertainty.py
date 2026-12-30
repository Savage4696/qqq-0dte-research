"""Date-clustered uncertainty for fixed-historical option trade ledgers."""
import argparse
import csv
import random
from collections import defaultdict
from pathlib import Path
from statistics import median


def percentile(values, fraction):
    values = sorted(values)
    if not values:
        raise ValueError("Need at least one value")
    position = (len(values) - 1) * fraction
    lower = int(position)
    upper = min(lower + 1, len(values) - 1)
    weight = position - lower
    return values[lower] * (1 - weight) + values[upper] * weight


def grouped(trades):
    by_date = defaultdict(list)
    for trade in trades:
        by_date[trade["date"]].append(float(trade["net"]))
    return list(by_date.items())


def bootstrap(trades, replications=10000, seed=2025):
    if replications < 100:
        raise ValueError("Use at least 100 replications")
    dates = grouped(trades)
    if not dates:
        raise ValueError("Need at least one trade")

    rng = random.Random(seed)
    pnls = []
    win_rates = []
    trade_counts = []
    for _ in range(replications):
        resample = [rng.choice(dates)[1] for _ in range(len(dates))]
        values = [value for day in resample for value in day]
        pnls.append(sum(values))
        win_rates.append(sum(value > 0 for value in values) / len(values))
        trade_counts.append(len(values))

    point = sum(float(trade["net"]) for trade in trades)
    return {
        "trades": len(trades),
        "dates": len(dates),
        "net_usd": round(point, 2),
        "net_ci95_low": round(percentile(pnls, .025), 2),
        "net_ci95_high": round(percentile(pnls, .975), 2),
        "win_pct": round(100 * sum(float(trade["net"]) > 0 for trade in trades) / len(trades), 2),
        "win_pct_ci95_low": round(100 * percentile(win_rates, .025), 2),
        "win_pct_ci95_high": round(100 * percentile(win_rates, .975), 2),
        "probability_profit": round(sum(value > 0 for value in pnls) / replications, 4),
        "median_trades": round(median(trade_counts), 2),
    }


def read(path):
    with open(path, newline="") as source:
        return list(csv.DictReader(source))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ledger", type=Path)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--replications", type=int, default=10000)
    parser.add_argument("--seed", type=int, default=2025)
    args = parser.parse_args()

    trades = read(args.ledger)
    if not trades:
        raise ValueError("The ledger contains no trades")
    reports = []
    period_filters = (
        ("all", lambda date: True),
        ("2023-24", lambda date: date.startswith("2023") or date.startswith("2024")),
        ("2023", lambda date: date.startswith("2023")),
        ("2024", lambda date: date.startswith("2024")),
        ("2025", lambda date: date.startswith("2025")),
    )
    for period, matches in period_filters:
        sample = [trade for trade in trades if matches(trade["date"])]
        if sample:
            reports.append(dict(period=period, **bootstrap(
                sample, args.replications, args.seed)))

    for report in reports:
        print(report)

    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        with open(args.out, "w", newline="") as target:
            writer = csv.DictWriter(target, fieldnames=list(reports[0]))
            writer.writeheader()
            writer.writerows(reports)


if __name__ == "__main__":
    main()
