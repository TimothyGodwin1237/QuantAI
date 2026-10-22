from dataclasses import dataclass

import numpy as np
import pandas as pd

from .label_config import CALL, PUT, NO_TRADE


@dataclass(frozen=True)
class BreakoutConfig:
    horizon: int = 20
    lookback: int = 20
    minimum_move: float = .0015
    atr_multiple: float = 2.5
    minimum_efficiency: float = .30
    outcome: str = "terminal_breakout"

    def __post_init__(self):
        for value in (self.horizon, self.lookback):
            if isinstance(value, bool) or not isinstance(value, int) or value < 1:
                raise ValueError("Window lengths must be positive integers")
        if not np.isfinite([self.minimum_move, self.atr_multiple, self.minimum_efficiency]).all():
            raise ValueError("Label configuration must be finite")
        if self.minimum_move <= 0 or self.atr_multiple <= 0 or not 0 < self.minimum_efficiency <= 1:
            raise ValueError("Invalid market-move definition")
        if self.outcome not in {"terminal_breakout", "first_passage"}:
            raise ValueError("Unknown outcome definition")


def label_breakouts(frame, sessions, config=BreakoutConfig()):
    """Forecast a clean close displacement beyond the observed local range.

    Future closes are supervision only. Features and the local range end at T.
    The future net displacement must exceed the current ATR-scaled move size,
    with sufficient net displacement / total close-path movement.
    """
    if len(frame) != len(sessions):
        raise ValueError("Session and candle rows must align")
    ts = pd.to_datetime(frame["timestamp"], utc=True)
    if not ts.is_monotonic_increasing or not ts.is_unique:
        raise ValueError("Candles must have unique increasing timestamps")
    groups = pd.Series(np.asarray(sessions), index=frame.index)
    close = frame["close"].astype(float)
    high = frame["high"].groupby(groups).transform(lambda values: values.rolling(config.lookback).max())
    low = frame["low"].groupby(groups).transform(lambda values: values.rolling(config.lookback).min())
    earlier = ts.groupby(groups).shift(config.lookback - 1)
    later = ts.groupby(groups).shift(-config.horizon)
    valid = ((ts - earlier == pd.Timedelta(minutes=config.lookback - 1))
             & (later - ts == pd.Timedelta(minutes=config.horizon))
             & (close > 0) & (frame["atr_pct"] > 0)
             & np.isfinite(frame[["close", "high", "low", "atr_pct"]]).all(axis=1))
    terminal = close.groupby(groups).shift(-config.horizon)
    step = close.groupby(groups).diff().abs()
    path = step.groupby(groups).transform(
        lambda values: values.rolling(config.horizon).sum().shift(-config.horizon))
    displacement = terminal - close
    efficiency = displacement.abs() / path.replace(0, np.nan)
    efficiency = efficiency.where(path != 0, 0.)
    magnitude = np.maximum(config.minimum_move, frame["atr_pct"].to_numpy(float) * config.atr_multiple)
    delta = displacement / close
    valid &= np.isfinite(terminal) & np.isfinite(path) & np.isfinite(high) & np.isfinite(low)
    if config.outcome == "first_passage":
        # Symmetric barriers, earliest CLOSE crossing: a short move remains a
        # move even if it reverses before horizon close. Opposite first = loss.
        # Wicks cannot imply an unknowable intrabar hit order.
        labels = np.full(len(frame), -1, dtype=int)
        labels[valid.to_numpy()] = NO_TRADE
        unresolved = valid.to_numpy().copy()
        for step_number in range(1, config.horizon + 1):
            future = close.groupby(groups).shift(-step_number).to_numpy(float)
            change = future / close.to_numpy(float) - 1
            up = unresolved & (change >= magnitude)
            down = unresolved & (change <= -magnitude)
            labels[up], labels[down] = CALL, PUT
            unresolved &= ~(up | down)
        return {"label": labels, "valid": valid.to_numpy(bool)}
    clean = valid & (efficiency >= config.minimum_efficiency)
    call = clean & (delta >= magnitude) & (terminal > high)
    put = clean & (delta <= -magnitude) & (terminal < low)
    labels = np.full(len(frame), -1, dtype=int)
    labels[valid.to_numpy()] = NO_TRADE
    labels[call.to_numpy()] = CALL
    labels[put.to_numpy()] = PUT
    return {"label": labels, "valid": valid.to_numpy(bool)}
