import pandas as pd
import numpy as np
from entry_ai.trading_calendar import indicator_groups, trading_prices

def add_price_features(df_out: pd.DataFrame, session_ids: pd.Series) -> None:
    """
    In-place calculation of price structure and rolling price features.
    Required inputs: 'open', 'high', 'low', 'close'
    """
    op = df_out['open']
    hi = df_out['high']
    lo = df_out['low']
    cl = df_out['close']
    
    groups = indicator_groups(df_out, session_ids)
    movement = trading_prices(df_out, "close").groupby(groups).diff()
    previous = cl.groupby(groups).shift()
    df_out['log_return_1'] = np.log1p(movement / previous)
    
    # Normalized Price-Structure Features
    # candle_range = (high - low) / close
    df_out['candle_range'] = (hi - lo) / cl
    
    # candle_body = abs(close - open) / close
    df_out['candle_body'] = (cl - op).abs() / cl
    
    # upper_wick = (high - max(open, close)) / close
    df_out['upper_wick'] = (hi - np.maximum(op, cl)) / cl
    
    # lower_wick = (min(open, close) - low) / close
    df_out['lower_wick'] = (np.minimum(op, cl) - lo) / cl
