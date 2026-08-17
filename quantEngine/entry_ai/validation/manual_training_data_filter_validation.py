import pandas as pd
import numpy as np
from datetime import datetime
from zoneinfo import ZoneInfo

from entry_ai.data.training_data_filter import filter_training_data

def run_tests():
    print("Running Training Data Eligibility Layer Exhaustive Tests...\n")
    
    # 24. Missing required columns produce a clear ValueError
    try:
        filter_training_data(pd.DataFrame({'open': [100]}))
        print("FAIL: Test 24 - Missing columns did not raise ValueError")
        return False
    except ValueError as e:
        if "Missing required columns" not in str(e):
            print("FAIL: Test 24 - ValueError message incorrect")
            return False
            
    # Setup base data for the rest of tests
    base_date = "2023-10-01"
    ist = ZoneInfo("Asia/Kolkata")
    
    def make_ts(time_str):
        dt = datetime.strptime(f"{base_date} {time_str}", "%Y-%m-%d %H:%M:%S")
        return dt.replace(tzinfo=ist)
        
    data = []
    
    # 1. Valid 09:15 candle is retained
    data.append({"id": 1, "timestamp": make_ts("09:15:00"), "open": 100.0, "high": 105.0, "low": 95.0, "close": 102.0, "is_muhurat": False, "volume": 1000, "symbol": "NIFTY", "token": "1", "interval": "1m", "test_id": 1})
    
    # 2. 09:14 candle is rejected
    data.append({"id": 2, "timestamp": make_ts("09:14:00"), "open": 100.0, "high": 105.0, "low": 95.0, "close": 102.0, "is_muhurat": False, "volume": 1000, "symbol": "NIFTY", "token": "1", "interval": "1m", "test_id": 2})
    
    # 3. 15:30 candle is retained
    data.append({"id": 3, "timestamp": make_ts("15:30:00"), "open": 100.0, "high": 105.0, "low": 95.0, "close": 102.0, "is_muhurat": False, "volume": 1000, "symbol": "NIFTY", "token": "1", "interval": "1m", "test_id": 3})
    
    # 4. 15:31 candle is rejected
    data.append({"id": 4, "timestamp": make_ts("15:31:00"), "open": 100.0, "high": 105.0, "low": 95.0, "close": 102.0, "is_muhurat": False, "volume": 1000, "symbol": "NIFTY", "token": "1", "interval": "1m", "test_id": 4})
    
    # 5/6. Muhurat
    data.append({"id": 5, "timestamp": make_ts("10:00:00"), "open": 100.0, "high": 105.0, "low": 95.0, "close": 102.0, "is_muhurat": True, "volume": 1000, "symbol": "NIFTY", "token": "1", "interval": "1m", "test_id": 5})
    
    # 7. Invalid high/open
    data.append({"id": 6, "timestamp": make_ts("10:01:00"), "open": 105.0, "high": 100.0, "low": 95.0, "close": 102.0, "is_muhurat": False, "volume": 1000, "symbol": "NIFTY", "token": "1", "interval": "1m", "test_id": 7})
    
    # 8. Invalid high/close
    data.append({"id": 7, "timestamp": make_ts("10:02:00"), "open": 100.0, "high": 101.0, "low": 95.0, "close": 102.0, "is_muhurat": False, "volume": 1000, "symbol": "NIFTY", "token": "1", "interval": "1m", "test_id": 8})
    
    # 9. Invalid low/open
    data.append({"id": 8, "timestamp": make_ts("10:03:00"), "open": 100.0, "high": 105.0, "low": 101.0, "close": 102.0, "is_muhurat": False, "volume": 1000, "symbol": "NIFTY", "token": "1", "interval": "1m", "test_id": 9})
    
    # 10. Invalid low/close
    data.append({"id": 9, "timestamp": make_ts("10:04:00"), "open": 100.0, "high": 105.0, "low": 103.0, "close": 102.0, "is_muhurat": False, "volume": 1000, "symbol": "NIFTY", "token": "1", "interval": "1m", "test_id": 10})
    
    # 11. high < low
    data.append({"id": 10, "timestamp": make_ts("10:05:00"), "open": 100.0, "high": 90.0, "low": 110.0, "close": 102.0, "is_muhurat": False, "volume": 1000, "symbol": "NIFTY", "token": "1", "interval": "1m", "test_id": 11})
    
    # 12. NaN OHLC
    data.append({"id": 11, "timestamp": make_ts("10:06:00"), "open": 100.0, "high": np.nan, "low": 95.0, "close": 102.0, "is_muhurat": False, "volume": 1000, "symbol": "NIFTY", "token": "1", "interval": "1m", "test_id": 12})
    
    # 13. +Infinity OHLC
    data.append({"id": 12, "timestamp": make_ts("10:07:00"), "open": 100.0, "high": np.inf, "low": 95.0, "close": 102.0, "is_muhurat": False, "volume": 1000, "symbol": "NIFTY", "token": "1", "interval": "1m", "test_id": 13})
    
    # 14. -Infinity OHLC
    data.append({"id": 13, "timestamp": make_ts("10:08:00"), "open": 100.0, "high": 105.0, "low": -np.inf, "close": 102.0, "is_muhurat": False, "volume": 1000, "symbol": "NIFTY", "token": "1", "interval": "1m", "test_id": 14})
    
    # 15. Zero-volume candle is retained
    data.append({"id": 14, "timestamp": make_ts("10:09:00"), "open": 100.0, "high": 105.0, "low": 95.0, "close": 102.0, "is_muhurat": False, "volume": 0, "symbol": "NIFTY", "token": "1", "interval": "1m", "test_id": 15})
    
    # 16. Non-zero-second timestamp is retained
    data.append({"id": 15, "timestamp": make_ts("10:10:30"), "open": 100.0, "high": 105.0, "low": 95.0, "close": 102.0, "is_muhurat": False, "volume": 1000, "symbol": "NIFTY", "token": "1", "interval": "1m", "test_id": 16})
    
    # 17/18. Duplicate
    data.append({"id": 16, "timestamp": make_ts("10:11:00"), "open": 100.0, "high": 105.0, "low": 95.0, "close": 102.0, "is_muhurat": False, "volume": 1000, "symbol": "NIFTY", "token": "1", "interval": "1m", "test_id": 17})
    data.append({"id": 17, "timestamp": make_ts("10:11:00"), "open": 100.0, "high": 106.0, "low": 95.0, "close": 102.0, "is_muhurat": False, "volume": 1000, "symbol": "NIFTY", "token": "1", "interval": "1m", "test_id": 18}) # dup, should be dropped deterministically
    
    # 21. Chronological order check
    data.append({"id": 18, "timestamp": make_ts("09:20:00"), "open": 100.0, "high": 105.0, "low": 95.0, "close": 102.0, "is_muhurat": False, "volume": 1000, "symbol": "NIFTY", "token": "1", "interval": "1m", "test_id": 21})
    
    # 25. Overlapping rules (Outside session AND Invalid OHLC)
    data.append({"id": 19, "timestamp": make_ts("09:00:00"), "open": 100.0, "high": np.nan, "low": 95.0, "close": 102.0, "is_muhurat": False, "volume": 1000, "symbol": "NIFTY", "token": "1", "interval": "1m", "test_id": 25})
    
    df_raw = pd.DataFrame(data)
    
    # 19. Input completely unchanged
    df_raw_copy = df_raw.copy()
    
    df_filtered, report = filter_training_data(df_raw)
    
    assert df_raw.equals(df_raw_copy), "Test 19 - DataFrame mutated"
        
    ids = df_filtered['test_id'].values
    
    assert 1 in ids, "Test 1 - 09:15 dropped"
    assert 2 not in ids, "Test 2 - 09:14 not dropped"
    assert 3 in ids, "Test 3 - 15:30 was incorrectly excluded"
    
    # 4. 15:31 candle is dropped
    assert 4 not in ids, "Test 4 - 15:31 kept"
    
    # 5. Missing required cols
    try:
        filter_training_data(df_raw.drop(columns=['open']))
        assert False, "Test 5 - Missing open col not caught"
    except ValueError as e:
        assert "open" in str(e)
        
    # 6. Timestamp type check
    df_bad_ts = df_raw.copy()
    df_bad_ts['timestamp'] = "2023-01-01 10:00:00"
    try:
        filter_training_data(df_bad_ts)
        assert False, "Test 6 - String timestamp not caught"
    except ValueError as e:
        assert "datetime64" in str(e)
        
    # 7. Non-numeric OHLC check
    bad_df = pd.DataFrame({
        "timestamp": [make_ts("10:00:00")],
        "open": ["100"],
        "high": [105.0],
        "low": [95.0],
        "close": [102.0]
    })
    try:
        filter_training_data(bad_df)
        assert False, "Test 7 - Non-numeric OHLC should be rejected"
    except ValueError as e:
        assert "open column must be numeric" in str(e)
        
    # 8. Duplicate removal keeps first deterministic occurrence
    assert 17 in ids, "Test 8 - First duplicate dropped"
    assert 18 not in ids, "Test 8 - Second duplicate kept"
    assert report.excluded_duplicates == 1, "Test 8 - Duplicate metric incorrect"
    
    # 9. Invalid OHLC prices
    assert 7 not in ids, "Test 9 - Invalid high/open kept"
    assert 12 not in ids, "Test 9 - NaN high kept"
    assert 13 not in ids, "Test 9 - Inf high kept"
    
    # 10. Muhurat rule
    assert 5 not in ids, "Test 10 - Muhurat kept when include_muhurat=False"
    
    _, report_muh = filter_training_data(df_raw, include_muhurat=True)
    assert report_muh.excluded_muhurat == 0, "Test 10 - Muhurat dropped when include_muhurat=True"
    
    # 11. Zero volume is retained
    assert 15 in ids, "Test 11 - Zero-volume candle was incorrectly excluded"
    
    # 12. Non-zero seconds retained
    assert 16 in ids, "Test 12 - 10:10:30 dropped"
    
    assert str(df_filtered['timestamp'].dt.tz) == "Asia/Kolkata", "Test 20 - Timezone changed"
        
    assert df_filtered['timestamp'].is_monotonic_increasing, "Test 21 - Not chronologically ordered"
        
    # 26. excluded_rows equals actual unique removed rows
    expected_excluded = len(df_raw) - len(df_filtered)
    assert report.excluded_rows == expected_excluded, "Test 26 - Excluded count mismatch"
        
    # 25. Overlapping counters check
    # Check that individual counters are capturing failures
    assert report.excluded_invalid_ohlc > 0
    assert report.excluded_outside_session > 0
    assert report.excluded_muhurat > 0
    assert report.excluded_duplicates > 0
    
    # Dedicated test for incomplete session (fewer than 375 candles)
    data_inc = []
    start_inc = datetime(2023, 10, 1, 9, 15, tzinfo=ist)
    for i in range(46):
        data_inc.append({"id": 100+i, "timestamp": start_inc + pd.Timedelta(minutes=i), "open": 100.0, "high": 105.0, "low": 95.0, "close": 102.0, "is_muhurat": False, "volume": 1000, "symbol": "NIFTY", "token": "1", "interval": "1m", "test_id": 100+i})
    df_inc, report_inc = filter_training_data(pd.DataFrame(data_inc))
    assert report_inc.eligible_trading_days == 1, "Test 23 - Fewer than 375 candles rejected the day entirely"
    assert len(df_inc) == 46, "Test 23 - Dropped valid candles because day was incomplete"
    assert report_inc.missing_interval_count == 0, "Test 23 - Missing interval should be 0 for continuous sequence"
    
    # Dedicated test for missing intervals
    data_gap = []
    data_gap.append({"id": 200, "timestamp": make_ts("09:15:00"), "open": 100.0, "high": 105.0, "low": 95.0, "close": 102.0, "is_muhurat": False, "volume": 1000, "symbol": "NIFTY", "token": "1", "interval": "1m", "test_id": 200})
    data_gap.append({"id": 201, "timestamp": make_ts("09:16:00"), "open": 100.0, "high": 105.0, "low": 95.0, "close": 102.0, "is_muhurat": False, "volume": 1000, "symbol": "NIFTY", "token": "1", "interval": "1m", "test_id": 201})
    data_gap.append({"id": 202, "timestamp": make_ts("09:20:00"), "open": 100.0, "high": 105.0, "low": 95.0, "close": 102.0, "is_muhurat": False, "volume": 1000, "symbol": "NIFTY", "token": "1", "interval": "1m", "test_id": 202})
    
    df_gap, report_gap = filter_training_data(pd.DataFrame(data_gap))
    assert len(df_gap) == 3, "Test 22 - Missing interval caused data loss"
    assert report_gap.eligible_trading_days == 1, "Test 22 - Missing interval rejected day"
    assert report_gap.missing_interval_count == 3, f"Test 22 - Expected 3 missing intervals, got {report_gap.missing_interval_count}"
        
    print("All training data eligibility constraints validated.")
    return True

if __name__ == "__main__":
    if run_tests():
        print("Validation PASSED.")
        exit(0)
    else:
        print("Validation FAILED.")
        exit(1)
