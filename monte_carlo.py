"""Physical QQQ scenarios. Calendar-minute volatility and per-minute log drift."""
from math import exp, sqrt, isfinite
from random import Random
from qqq_0dte import YEAR

def simulate(spot, horizons, annual_vol, log_drift_per_minute=0., n=2000, seed=42):
    """Return {holding_minutes: [(future_spot, additive_IV_change), ...]}.
    Coupled antithetic paths across horizons. Flat strike IV by default.
    """
    if (not all(map(isfinite,(spot,annual_vol,log_drift_per_minute))) or
        min(spot,annual_vol)<=0 or n<2 or n%2):
        raise ValueError("Need positive spot and volatility and an even path count >= 2")
    rng = Random(seed)
    shocks = [0.]*(n//2)
    result = {}
    prev = 0
    for h in sorted(set(horizons)):
        if not isinstance(h,int) or h<=0:
            raise ValueError("Horizons must be positive integer minutes")
        scale = annual_vol*sqrt((h-prev)/YEAR)
        paths = []
        for i in range(len(shocks)):
            shocks[i] += rng.gauss(0,scale)
            for sign in (-1,1):
                paths.append((spot*exp(log_drift_per_minute*h+sign*shocks[i]),0.))
        result[h] = paths
        prev = h
    return result
