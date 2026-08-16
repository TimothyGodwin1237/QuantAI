import numpy as np
from enum import Enum
from dataclasses import dataclass

class TradeOutcome(Enum):
    TARGET_HIT = "TARGET_HIT"
    STOPPED = "STOPPED"
    TIMEOUT = "TIMEOUT"

@dataclass(frozen=True)
class TradeResolution:
    outcome: TradeOutcome
    event_offset: int | None
    event_price: float | None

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
    The caller must provide EXACTLY the array of future candles to evaluate
    (e.g., T+1 through T+LOOKAHEAD_CANDLES).
    This function does not know about T or T+1.
    
    Args:
        direction: "CALL" or "PUT"
        entry_price: The execution price (e.g., open[T+1])
        future_highs: Array of future candle highs
        future_lows: Array of future candle lows
        future_closes: Array of future candle closes (used for TIMEOUT price)
        target_pct: Target percentage (e.g., 0.003 for 0.3%)
        stop_pct: Stop loss percentage (e.g., 0.0015 for 0.15%)
        
    Returns:
        TradeResolution containing outcome, event offset, and event price.
    """
    if len(future_highs) == 0:
        return TradeResolution(TradeOutcome.TIMEOUT, None, None)
        
    if direction == "CALL":
        target_price = entry_price * (1 + target_pct)
        stop_price = entry_price * (1 - stop_pct)
        
        for i, (high, low) in enumerate(zip(future_highs, future_lows)):
            target_hit = high >= target_price
            stop_hit = low <= stop_price
            
            # Same-candle conservative rule: if both hit, assume stop was hit first
            if target_hit and stop_hit:
                return TradeResolution(TradeOutcome.STOPPED, i, entry_price)
            elif target_hit:
                return TradeResolution(TradeOutcome.TARGET_HIT, i, target_price)
            elif stop_hit:
                return TradeResolution(TradeOutcome.STOPPED, i, stop_price)
                
        return TradeResolution(TradeOutcome.TIMEOUT, len(future_highs) - 1, future_closes[-1])

    elif direction == "PUT":
        target_price = entry_price * (1 - target_pct)
        stop_price = entry_price * (1 + stop_pct)
        
        for i, (high, low) in enumerate(zip(future_highs, future_lows)):
            target_hit = low <= target_price
            stop_hit = high >= stop_price
            
            if target_hit and stop_hit:
                return TradeResolution(TradeOutcome.STOPPED, i, entry_price)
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
    
    Args:
        direction: "CALL" or "PUT"
        entry_price: The execution price
        target_price: Pre-calculated dynamic target barrier
        stop_price: Pre-calculated dynamic stop barrier
        future_highs: Array of future candle highs
        future_lows: Array of future candle lows
        future_closes: Array of future candle closes
        
    Returns:
        TradeResolution containing outcome, event offset, and event price.
    """
    if len(future_highs) == 0:
        return TradeResolution(TradeOutcome.TIMEOUT, None, None)
        
    if direction == "CALL":
        for i, (high, low) in enumerate(zip(future_highs, future_lows)):
            target_hit = high >= target_price
            stop_hit = low <= stop_price
            
            # Same-candle conservative rule: if both hit, assume stop was hit first
            if target_hit and stop_hit:
                return TradeResolution(TradeOutcome.STOPPED, i, entry_price)
            elif target_hit:
                return TradeResolution(TradeOutcome.TARGET_HIT, i, target_price)
            elif stop_hit:
                return TradeResolution(TradeOutcome.STOPPED, i, stop_price)
                
        return TradeResolution(TradeOutcome.TIMEOUT, len(future_highs) - 1, future_closes[-1])

    elif direction == "PUT":
        for i, (high, low) in enumerate(zip(future_highs, future_lows)):
            target_hit = low <= target_price
            stop_hit = high >= stop_price
            
            if target_hit and stop_hit:
                return TradeResolution(TradeOutcome.STOPPED, i, entry_price)
            elif target_hit:
                return TradeResolution(TradeOutcome.TARGET_HIT, i, target_price)
            elif stop_hit:
                return TradeResolution(TradeOutcome.STOPPED, i, stop_price)
                
        return TradeResolution(TradeOutcome.TIMEOUT, len(future_highs) - 1, future_closes[-1])
    else:
        raise ValueError(f"Invalid direction: {direction}")
