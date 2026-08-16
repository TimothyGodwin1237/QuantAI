import pytest
import numpy as np
from entry_ai.event_resolution import resolve_directional_trade, TradeOutcome

def test_call_target_hit():
    # Entry at 100, Target at 100.3, Stop at 99.85
    highs = np.array([100.1, 100.2, 100.4, 100.5])
    lows = np.array([100.0, 99.9, 100.1, 100.0])
    
    result = resolve_directional_trade(
        direction="CALL",
        entry_price=100.0,
        future_highs=highs,
        future_lows=lows,
        target_pct=0.003,
        stop_pct=0.0015
    )
    assert result == TradeOutcome.TARGET_HIT

def test_call_stop_hit():
    # Entry at 100, Target at 100.3, Stop at 99.85
    highs = np.array([100.1, 100.2, 100.1, 100.0])
    lows = np.array([100.0, 99.9, 99.8, 99.7])
    
    result = resolve_directional_trade(
        direction="CALL",
        entry_price=100.0,
        future_highs=highs,
        future_lows=lows,
        target_pct=0.003,
        stop_pct=0.0015
    )
    assert result == TradeOutcome.STOPPED

def test_put_target_hit():
    # Entry at 100, Target at 99.7, Stop at 100.15
    highs = np.array([100.1, 100.0, 99.9, 99.8])
    lows = np.array([99.9, 99.8, 99.6, 99.5])
    
    result = resolve_directional_trade(
        direction="PUT",
        entry_price=100.0,
        future_highs=highs,
        future_lows=lows,
        target_pct=0.003,
        stop_pct=0.0015
    )
    assert result == TradeOutcome.TARGET_HIT

def test_put_stop_hit():
    # Entry at 100, Target at 99.7, Stop at 100.15
    highs = np.array([100.1, 100.0, 100.2, 100.3])
    lows = np.array([99.9, 99.8, 100.0, 100.1])
    
    result = resolve_directional_trade(
        direction="PUT",
        entry_price=100.0,
        future_highs=highs,
        future_lows=lows,
        target_pct=0.003,
        stop_pct=0.0015
    )
    assert result == TradeOutcome.STOPPED

def test_timeout():
    # Price stays between target and stop
    highs = np.array([100.1, 100.2, 100.1])
    lows = np.array([99.9, 100.0, 99.9])
    
    result = resolve_directional_trade(
        direction="CALL",
        entry_price=100.0,
        future_highs=highs,
        future_lows=lows,
        target_pct=0.003,
        stop_pct=0.0015
    )
    assert result == TradeOutcome.TIMEOUT

def test_same_candle_conservative_rule():
    # Both target and stop hit in the very first candle
    highs = np.array([100.4])
    lows = np.array([99.8])
    
    result = resolve_directional_trade(
        direction="CALL",
        entry_price=100.0,
        future_highs=highs,
        future_lows=lows,
        target_pct=0.003,
        stop_pct=0.0015
    )
    assert result == TradeOutcome.STOPPED
