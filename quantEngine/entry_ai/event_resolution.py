import numpy as np
from enum import Enum
from dataclasses import dataclass

class TradeOutcome(Enum):
    TARGET_HIT = "TARGET_HIT"
    STOPPED = "STOPPED"
    TIMEOUT = "TIMEOUT"
    AMBIGUOUS = "AMBIGUOUS"

@dataclass(frozen=True)
class TradeResolution:
    outcome: TradeOutcome
    event_offset: int | None
    event_price: float | None
    direction: str | None = None

def resolve_first_successful_directional_event(
    call_result: TradeResolution,
    put_result: TradeResolution,
    call_target: float,
    put_target: float
) -> TradeResolution:
    """
    Determines the final trade label by comparing the independent directional results.
    A successful target in one direction is NOT invalidated by a stop in the opposite direction.
    """
    c_target = call_result.outcome == TradeOutcome.TARGET_HIT
    p_target = put_result.outcome == TradeOutcome.TARGET_HIT
    
    if c_target and not p_target:
        return TradeResolution(TradeOutcome.TARGET_HIT, call_result.event_offset, call_target, "CALL")
        
    if p_target and not c_target:
        return TradeResolution(TradeOutcome.TARGET_HIT, put_result.event_offset, put_target, "PUT")
        
    if c_target and p_target:
        if call_result.event_offset < put_result.event_offset:
            return TradeResolution(TradeOutcome.TARGET_HIT, call_result.event_offset, call_target, "CALL")
        elif put_result.event_offset < call_result.event_offset:
            return TradeResolution(TradeOutcome.TARGET_HIT, put_result.event_offset, put_target, "PUT")
        else:
            return TradeResolution(TradeOutcome.AMBIGUOUS, call_result.event_offset, np.nan, None)
            
    # Neither is TARGET_HIT, so return NO_TRADE.
    # Keep deterministic fallback metadata.
    if call_result.outcome == TradeOutcome.STOPPED and put_result.outcome != TradeOutcome.STOPPED:
        return TradeResolution(TradeOutcome.STOPPED, call_result.event_offset, call_result.event_price, None)
    elif put_result.outcome == TradeOutcome.STOPPED and call_result.outcome != TradeOutcome.STOPPED:
        return TradeResolution(TradeOutcome.STOPPED, put_result.event_offset, put_result.event_price, None)
    elif call_result.outcome == TradeOutcome.STOPPED and put_result.outcome == TradeOutcome.STOPPED:
        # Both stopped, just pick the earlier one
        if call_result.event_offset <= put_result.event_offset:
            return TradeResolution(TradeOutcome.STOPPED, call_result.event_offset, call_result.event_price, None)
        else:
            return TradeResolution(TradeOutcome.STOPPED, put_result.event_offset, put_result.event_price, None)
    else:
        # Both timeout, or one timeout and other something else (not stopped/target)
        return TradeResolution(TradeOutcome.TIMEOUT, call_result.event_offset, call_result.event_price, None)


def resolve_first_barrier_event(
    entry_price: float,
    call_target: float,
    call_stop: float,
    put_target: float,
    put_stop: float,
    future_highs: np.ndarray,
    future_lows: np.ndarray,
    future_closes: np.ndarray
) -> TradeResolution:
    """
    Deprecated/Refactored: This now acts as a wrapper around the independent directional resolvers
    to maintain API compatibility while enforcing the correct cross-direction logic.
    """
    call_result = resolve_dynamic_barrier_trade(
        "CALL", entry_price, call_target, call_stop, future_highs, future_lows, future_closes
    )
    put_result = resolve_dynamic_barrier_trade(
        "PUT", entry_price, put_target, put_stop, future_highs, future_lows, future_closes
    )
    return resolve_first_successful_directional_event(call_result, put_result, call_target, put_target)


def resolve_directional_trade(
    direction: str,
    entry_price: float,
    future_highs: np.ndarray,
    future_lows: np.ndarray,
    future_closes: np.ndarray,
    target_pct: float,
    stop_pct: float
) -> TradeResolution:
    """
    Evaluates a directional hypothetical trade sequentially over future candles.
    """
    if not (len(future_highs) == len(future_lows) == len(future_closes)):
        raise ValueError("Future arrays must have identical lengths")
        
    if len(future_highs) == 0:
        raise ValueError("Future window cannot be empty")
        
    if not np.isfinite(target_pct) or target_pct <= 0:
        raise ValueError("target_pct must be finite and > 0")

    if not np.isfinite(stop_pct) or stop_pct <= 0:
        raise ValueError("stop_pct must be finite and > 0")
        
    if direction == "CALL":
        target_price = entry_price * (1 + target_pct)
        stop_price = entry_price * (1 - stop_pct)
        
        if not (np.isfinite(entry_price) and np.isfinite(target_price) and np.isfinite(stop_price)):
            raise ValueError("Prices must be finite")
        if entry_price <= 0:
            raise ValueError("Entry price must be > 0")
        if not (target_price > entry_price and stop_price > 0 and stop_price < entry_price):
            raise ValueError("Invalid CALL barrier geometry")
        
        for i, (high, low) in enumerate(zip(future_highs, future_lows)):
            target_hit = high >= target_price
            stop_hit = low <= stop_price
            
            if target_hit and stop_hit:
                return TradeResolution(TradeOutcome.STOPPED, i, stop_price)
            elif target_hit:
                return TradeResolution(TradeOutcome.TARGET_HIT, i, target_price)
            elif stop_hit:
                return TradeResolution(TradeOutcome.STOPPED, i, stop_price)
                
        return TradeResolution(TradeOutcome.TIMEOUT, len(future_highs) - 1, future_closes[-1])

    elif direction == "PUT":
        target_price = entry_price * (1 - target_pct)
        stop_price = entry_price * (1 + stop_pct)
        
        if not (np.isfinite(entry_price) and np.isfinite(target_price) and np.isfinite(stop_price)):
            raise ValueError("Prices must be finite")
        if entry_price <= 0:
            raise ValueError("Entry price must be > 0")
        if not (target_price < entry_price and stop_price > entry_price):
            raise ValueError("Invalid PUT barrier geometry")
        
        for i, (high, low) in enumerate(zip(future_highs, future_lows)):
            target_hit = low <= target_price
            stop_hit = high >= stop_price
            
            if target_hit and stop_hit:
                return TradeResolution(TradeOutcome.STOPPED, i, stop_price)
            elif target_hit:
                return TradeResolution(TradeOutcome.TARGET_HIT, i, target_price)
            elif stop_hit:
                return TradeResolution(TradeOutcome.STOPPED, i, stop_price)
                
        return TradeResolution(TradeOutcome.TIMEOUT, len(future_highs) - 1, future_closes[-1])
    else:
        raise ValueError(f"Invalid direction: {direction}")

def resolve_dynamic_barrier_trade(
    direction: str,
    entry_price: float,
    target_price: float,
    stop_price: float,
    future_highs: np.ndarray,
    future_lows: np.ndarray,
    future_closes: np.ndarray
) -> TradeResolution:
    """
    Evaluates a directional hypothetical trade using dynamic barrier prices.
    """
    if not (len(future_highs) == len(future_lows) == len(future_closes)):
        raise ValueError("Future arrays must have identical lengths")
        
    if len(future_highs) == 0:
        raise ValueError("Future window cannot be empty")
        
    if not (np.isfinite(entry_price) and np.isfinite(target_price) and np.isfinite(stop_price)):
        raise ValueError("Prices must be finite")
    if entry_price <= 0:
        raise ValueError("Entry price must be > 0")
        
    if direction == "CALL":
        if not (target_price > entry_price and stop_price > 0 and stop_price < entry_price):
            raise ValueError("Invalid CALL barrier geometry")
        for i, (high, low) in enumerate(zip(future_highs, future_lows)):
            target_hit = high >= target_price
            stop_hit = low <= stop_price
            
            if target_hit and stop_hit:
                return TradeResolution(TradeOutcome.STOPPED, i, stop_price)
            elif target_hit:
                return TradeResolution(TradeOutcome.TARGET_HIT, i, target_price)
            elif stop_hit:
                return TradeResolution(TradeOutcome.STOPPED, i, stop_price)
                
        return TradeResolution(TradeOutcome.TIMEOUT, len(future_highs) - 1, future_closes[-1])

    elif direction == "PUT":
        if not (target_price < entry_price and stop_price > entry_price):
            raise ValueError("Invalid PUT barrier geometry")
        for i, (high, low) in enumerate(zip(future_highs, future_lows)):
            target_hit = low <= target_price
            stop_hit = high >= stop_price
            
            if target_hit and stop_hit:
                return TradeResolution(TradeOutcome.STOPPED, i, stop_price)
            elif target_hit:
                return TradeResolution(TradeOutcome.TARGET_HIT, i, target_price)
            elif stop_hit:
                return TradeResolution(TradeOutcome.STOPPED, i, stop_price)
                
        return TradeResolution(TradeOutcome.TIMEOUT, len(future_highs) - 1, future_closes[-1])
    else:
        raise ValueError(f"Invalid direction: {direction}")
