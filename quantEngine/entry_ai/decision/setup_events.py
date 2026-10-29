"""Causal setup eligibility shared by fitting, calibration, policy and replay."""
import numpy as np


SETUP_CONTEXT_FEATURES = [
    "price_action_side", "price_action_strength", "structural_trend_5m",
    "structural_trend_15m", "structural_vwap_15m", "structural_vwap_slope_15m",
    "session_minute",
]


def setup_event_mask(frame, minimum_strength=.75, maximum_strength=None,
                     max_extension_from_vwap_atr=None, max_consecutive_bars=None,
                     return_components=False):
    """Return eligible closed-candle setups without reading outcome information.

    CALL=0, PUT=1 and no observed setup=2. Higher-timeframe estimates must
    already refer to completed bars. Session minutes identify candle opens;
    entry decisions occur one minute later. Missing/unfinished history fails
    closed rather than borrowing any future value.

    ``return_components`` exposes the same predicates used to compute the
    result, for retrospective veto attribution. The ordinary return is unchanged.
    """
    if not isinstance(return_components, bool):
        raise ValueError("return_components must be boolean")
    if not np.isfinite(minimum_strength) or minimum_strength <= 0:
        raise ValueError("Minimum setup strength must be positive and finite")
    if maximum_strength is not None and (not np.isfinite(maximum_strength)
                                        or maximum_strength < minimum_strength):
        raise ValueError("Maximum setup strength must be finite and >= minimum")
    if max_extension_from_vwap_atr is not None and (
            not np.isfinite(max_extension_from_vwap_atr) or max_extension_from_vwap_atr <= 0):
        raise ValueError("Maximum VWAP extension must be positive and finite")
    if max_consecutive_bars is not None and (
            isinstance(max_consecutive_bars, bool) or not isinstance(max_consecutive_bars, int)
            or max_consecutive_bars < 1):
        raise ValueError("Maximum consecutive bars must be a positive integer")
    missing = [name for name in SETUP_CONTEXT_FEATURES if name not in frame]
    if missing:
        raise ValueError(f"Missing setup context: {missing}")
    values = {name: np.asarray(frame[name], dtype=float) for name in SETUP_CONTEXT_FEATURES}
    shape = values["price_action_side"].shape
    if len(shape) != 1 or any(value.shape != shape for value in values.values()):
        raise ValueError("Setup context columns must be aligned one-dimensional arrays")
    side, strength = values["price_action_side"], values["price_action_strength"]
    components = {}

    def include(name, predicate):
        if return_components:
            components[name] = np.asarray(predicate, dtype=bool).copy()
        return predicate

    result = include("finite_context", np.logical_and.reduce([np.isfinite(value) for value in values.values()])).copy()
    result &= include("directional_trigger", np.isin(side, [0, 1]))
    result &= include("minimum_strength", strength >= minimum_strength)
    if maximum_strength is not None:
        result &= include("maximum_strength", strength <= maximum_strength)
    sign = np.where(side == 0, 1., -1.)
    for name in ["structural_trend_5m", "structural_trend_15m",
                 "structural_vwap_15m", "structural_vwap_slope_15m"]:
        result &= include(name, sign * values[name] > 0)
    minute = values["session_minute"] + 1
    result &= include("session_window", (minute > 0) & (minute < 360) & ~((minute >= 120) & (minute < 255)))
    for name, bound in [("vwap_atr", max_extension_from_vwap_atr),
                        ("candle_streak_signed", max_consecutive_bars)]:
        if bound is None:
            continue
        if name not in frame:
            raise ValueError(f"Missing setup exhaustion context: {name}")
        value = np.asarray(frame[name], dtype=float)
        if value.shape != shape:
            raise ValueError("Setup exhaustion context must align with rows")
        # Both signs fail closed when an entry is overextended. These are only
        # observed closed-bar measurements, never future peak/exit values.
        result &= include(name + "_within_bound", np.isfinite(value) & (np.abs(value) <= bound))
    return (result, components) if return_components else result
