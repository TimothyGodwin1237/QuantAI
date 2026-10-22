"""Closed-candle movement evidence; no future bars or outcome labels."""
import numpy as np

from entry_ai.trading_calendar import indicator_groups, trading_prices, trading_ema


def add_price_action_context(frame, sessions):
    out = frame.copy()
    groups = indicator_groups(out, sessions)
    close = trading_prices(out, "close")
    op = trading_prices(out, "open")
    atr = (out["atr_14"] * out.close).replace(0, np.nan)
    delta = close.groupby(groups).diff()
    prior_delta = delta.groupby(groups).shift()
    net2 = close.groupby(groups).diff(2)
    net3 = close.groupby(groups).diff(3)
    preceding = close.groupby(groups).shift(2) - close.groupby(groups).shift(5)
    high = trading_prices(out, "high").groupby(groups).transform(lambda x: x.shift().rolling(5).max())
    low = trading_prices(out, "low").groupby(groups).transform(lambda x: x.shift().rolling(5).min())
    ema3 = trading_ema(out, 3, sessions)
    # Breakouts require a directional body and movement, not merely a wick.
    up_break = (close > high) & (close - op >= .25 * atr) & (net3 > 0)
    down_break = (close < low) & (op - close >= .25 * atr) & (net3 < 0)
    # Two closes against the preceding leg confirm a reversal; no guessed peak.
    up_turn = (delta > 0) & (prior_delta > 0) & (preceding < 0) & (close > ema3) & (net2 >= .75 * atr)
    down_turn = (delta < 0) & (prior_delta < 0) & (preceding > 0) & (close < ema3) & (-net2 >= .75 * atr)
    side = np.full(len(out), 2, dtype=np.int8)
    side[(up_break | up_turn).to_numpy()] = 0
    side[(down_break | down_turn).to_numpy()] = 1
    strength = np.where(up_turn | down_turn, net2.abs() / atr, net3.abs() / atr)
    out["price_action_side"] = side
    out["price_action_strength"] = np.where(np.isfinite(strength), strength, 0.)
    out["price_action_direction"] = np.where(side == 0, 1., np.where(side == 1, -1., 0.))
    out["price_action_strength_signed"] = out.price_action_strength * out.price_action_direction
    return out
