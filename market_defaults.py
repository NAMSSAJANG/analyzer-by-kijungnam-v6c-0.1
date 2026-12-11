"""Market rules and realistic default assumptions (pure functions, no Streamlit).

Defaults are a starting point, not advice: brokers' fees differ, so every
screen still lets the user edit them. Keeping them here means the sizing
calculator and the execution study start from the same, non-zero costs.
"""
from __future__ import annotations

import math
from dataclasses import replace

# Percent values. KR sell tax: 2026 securities transaction tax, KOSPI 0.05% +
# rural special tax 0.15%, KOSDAQ 0.20%, so 0.20% on both boards.
# KR brokerage fee: typical online rate. US fee: typical Korean broker online
# rate for US stocks (varies by broker and promotion; SEC fee is negligible).
DEFAULT_COSTS_PCT = {
    "KR": {"buy_fee": 0.015, "sell_fee": 0.015, "sell_tax": 0.20, "slippage": 0.05},
    "US": {"buy_fee": 0.07, "sell_fee": 0.07, "sell_tax": 0.0, "slippage": 0.05},
}

# Stop-gap stress default: half of ATR%, clamped. Used when ATR is unknown too.
GAP_ATR_MULTIPLE = 0.5
GAP_MIN_PCT, GAP_MAX_PCT, GAP_FALLBACK_PCT = 0.5, 10.0, 1.0

# Risk score used when the next earnings date is unknown on the live screen.
# Same level as "earnings within 8-21 days": unknown is not treated as safe.
UNKNOWN_EARNINGS_RISK = 45.0

# KRX unified tick table (KOSPI and KOSDAQ, since 2023-01-25): (upper bound, tick).
KRX_TICKS = ((2_000, 1), (5_000, 5), (20_000, 10), (50_000, 50),
             (200_000, 100), (500_000, 500), (math.inf, 1_000))


def market_of(symbol: str) -> str:
    return "KR" if str(symbol).upper().endswith((".KS", ".KQ")) else "US"


def default_costs_pct(symbol_or_market: str) -> dict:
    market = symbol_or_market if symbol_or_market in DEFAULT_COSTS_PCT else market_of(symbol_or_market)
    return dict(DEFAULT_COSTS_PCT[market])


def default_gap_pct(atr_pct: float | None) -> float:
    if atr_pct is None or not math.isfinite(atr_pct) or atr_pct <= 0:
        return GAP_FALLBACK_PCT
    return round(min(GAP_MAX_PCT, max(GAP_MIN_PCT, atr_pct * GAP_ATR_MULTIPLE)), 1)


def krx_tick_size(price: float) -> int:
    for upper, tick in KRX_TICKS:
        if price < upper:
            return tick
    return KRX_TICKS[-1][1]


def round_to_krx_tick(price: float | None, direction: str = "down") -> float | None:
    """Round to a valid KRX order price. direction: 'down' or 'up'.

    The tick is chosen from the price band of the unrounded price; a result
    that lands on a band edge is still a valid price in the next band.
    """
    if price is None or not math.isfinite(price) or price <= 0:
        return price
    tick = krx_tick_size(price)
    steps = price / tick
    # Guard against float noise such as 70000.00000001.
    steps = round(steps) if abs(steps - round(steps)) < 1e-9 else (math.floor(steps) if direction == "down" else math.ceil(steps))
    return float(max(tick, steps * tick))


def _risk_reward(entry, stop, target):
    if entry is None or stop is None or target is None or entry - stop <= 0:
        return None
    return round((target - entry) / (entry - stop), 2)


def apply_krx_ticks(setup):
    """Return a SetupScore whose prices can be typed into a KRX order screen.

    Conservative: entry and trigger round up (worse fill), stop and targets
    round down (larger loss, smaller gain). Reward/risk is recomputed.
    """
    up = lambda v: round_to_krx_tick(v, "up")
    down = lambda v: round_to_krx_tick(v, "down")
    entry, stop = up(setup.entry_price), down(setup.stop_loss)
    t1, t2 = down(setup.target1), down(setup.target2)
    risk_pct = round((entry - stop) / entry * 100, 2) if entry and stop is not None and entry > 0 else setup.risk_pct
    return replace(setup, entry_price=entry, stop_loss=stop, target1=t1, target2=t2,
                   trigger=up(setup.trigger), invalidation=down(setup.invalidation),
                   risk_reward1=_risk_reward(entry, stop, t1), risk_reward2=_risk_reward(entry, stop, t2),
                   risk_pct=risk_pct)


def apply_krx_ticks_to_snapshot(snapshot):
    return replace(snapshot, pullback=apply_krx_ticks(snapshot.pullback), momentum=apply_krx_ticks(snapshot.momentum))
