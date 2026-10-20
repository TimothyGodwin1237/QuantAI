import pandas as pd
import numpy as np

def add_price_features(df_out: pd.DataFrame, session_ids: pd.Series) -> None:
    """
    In-place calculation of price structure and rolling price features.
    Required inputs: 'open', 'high', 'low', 'close'
    """
    op = df_out['open']
    hi = df_out['high']
    lo = df_out['low']
    cl = df_out['close']
    
    df_out['log_return_1'] = np.log(cl / cl.shift(1))
    
    # Normalized Price-Structure Features
    # candle_range = (high - low) / close
    df_out['candle_range'] = (hi - lo) / cl
    
    # candle_body = abs(close - open) / close
    df_out['candle_body'] = (cl - op).abs() / cl
    
    # upper_wick = (high - max(open, close)) / close
    df_out['upper_wick'] = (hi - np.maximum(op, cl)) / cl
    
    # lower_wick = (min(open, close) - low) / close
    df_out['lower_wick'] = (np.minimum(op, cl) - lo) / cl
