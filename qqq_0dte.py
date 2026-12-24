"""QQQ long-call replay helpers. Python 3, standard library only.
Prices per share, annual rates and IV as decimals, ACT/365 calendar minutes.
European approximation, standard 100-share contracts. No order submission.
Historical daily bars (opening trades may be asynchronous):
https://chartexchange.com/symbol/nasdaq-qqq/historical/
https://chartexchange.com/symbol/opra-qqq20251229c620/historical/
"""
from math import erfc, exp, isfinite, log, pi, sqrt
from statistics import mean

YEAR = 365 * 1440

def cdf(x):
    return erfc(-x / sqrt(2)) / 2

def call(s, k, minutes, iv, r=0.04, q=0.0):
    if not all(map(isfinite, (s,k,minutes,iv,r,q))) or min(s,k)<=0 or min(minutes,iv)<0:
        raise ValueError("Check spot, strike, minutes, volatility and carry")
    t = minutes / YEAR
    a, b = s*exp(-q*t), k*exp(-r*t)
    w = iv*sqrt(t)
    if not w:
        return max(a-b, 0.0)
    d = log(a/b)/w + w/2
    return a*cdf(d) - b*cdf(d-w)

def implied_vol(price, s, k, minutes, r=0.04, q=0.0):
    if minutes <= 0 or not call(s,k,minutes,0,r,q) < price < s*exp(-q*minutes/YEAR):
        raise ValueError("Need positive time and price strictly inside European bounds")
    lo, hi = 0., 1.
    while call(s,k,minutes,hi,r,q) < price:
        hi *= 2
    for _ in range(70):
        mid = (lo+hi)/2
        if call(s,k,minutes,mid,r,q) < price:
            lo = mid
        else:
            hi = mid
    return (lo+hi)/2

def snapshot(price, s, k, minutes, r=0.04, q=0.0):
    iv = implied_vol(price,s,k,minutes,r,q)
    t = minutes/YEAR
    w = iv*sqrt(t)
    d = (log(s/k)+(r-q)*t)/w + w/2
    density = exp(-q*t-d*d/2)/sqrt(2*pi)
    return dict(iv=iv, horizon_sd=w, delta=exp(-q*t)*cdf(d),
                gamma=density/(s*w), vega_per_point=s*density*sqrt(t)/100)

def scenario_pnl(paths, k, minutes_at_exit, entry_ask, exit_half_spread,
                 fees_per_contract, r=0.04, q=0.0):
    """Equal-weight physical paths of (QQQ at exit, annual IV at exit).
    For expiry use (spot, 0), zero spread and assume immediate intrinsic realization.
    Include any additional slippage in entry_ask or exit_half_spread.
    """
    costs = (entry_ask, exit_half_spread, fees_per_contract)
    if not all(map(isfinite,costs)) or min(costs)<0:
        raise ValueError("Invalid costs")
    if minutes_at_exit == 0 and exit_half_spread:
        raise ValueError("Use zero spread for intrinsic payoff")
    values = [max(0.,call(s,k,minutes_at_exit,v,r,q)-exit_half_spread)
              for s,v in paths]
    if not values:
        raise ValueError("Need at least one scenario")
    return 100*(mean(values)-entry_ask)-fees_per_contract

if __name__ == "__main__":
    s, k, minutes, premium = 620.10, 620., 390, 1.64
    info = snapshot(premium,s,k,minutes)
    print("Dec 29 2025 opening approximation",info)
    iv = info["iv"]
    print("Approximate one-sigma dollar move", s*info["horizon_sd"])
    print("Hypothetical 10:00 ET scenarios, unchanged IV, before costs")
    for spot in (619.10,620.10,621.10,622.10):
        p = call(spot,k,360,iv)
        print(f"QQQ {spot:.2f}  call {p:.4f}  P&L {100*(p-premium):+.2f}")
    print("Hypothetical +1 QQQ, IV down 3 points",call(621.10,k,360,iv-.03))
    print("Illustrative net P&L for +1 QQQ, unchanged IV, $1.66 ask, $0.02 exit half-spread, $1 fees",
          scenario_pnl([(621.10,iv)],k,360,1.66,.02,1.))
    print("Historical close intrinsic P&L",round(scenario_pnl([(620.87,0)],k,0,premium,0,0),2))
