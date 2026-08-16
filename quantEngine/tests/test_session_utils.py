import pytest
import pandas as pd
from entry_ai.session_utils import assign_session_id
from config.settings import get_settings

def test_empty_dataframe():
    df = pd.DataFrame()
    sessions = assign_session_id(df)
    assert len(sessions) == 0

def test_contiguous_normal_session():
    # 5 minutes, 1 minute apart -> same session
    timestamps = pd.date_range("2024-01-01 09:15:00", periods=5, freq="1min")
    df = pd.DataFrame({"is_muhurat": False}, index=timestamps)
    
    sessions = assign_session_id(df)
    assert len(sessions.unique()) == 1
    assert sessions.iloc[0] == 1

def test_overnight_gap():
    # Gap > 90 minutes
    timestamps = [
        pd.Timestamp("2024-01-01 15:28:00"),
        pd.Timestamp("2024-01-01 15:29:00"),
        pd.Timestamp("2024-01-02 09:15:00"),
        pd.Timestamp("2024-01-02 09:16:00")
    ]
    df = pd.DataFrame({"is_muhurat": False}, index=timestamps)
    
    sessions = assign_session_id(df)
    assert sessions.iloc[0] == 1
    assert sessions.iloc[1] == 1
    assert sessions.iloc[2] == 2
    assert sessions.iloc[3] == 2

def test_intra_session_gap_exceeds_threshold():
    # Gap > configured threshold inside the same day
    settings = get_settings()
    settings.session_gap_minutes = 90
    
    timestamps = [
        pd.Timestamp("2024-01-01 10:00:00"),
        pd.Timestamp("2024-01-01 10:01:00"),
        pd.Timestamp("2024-01-01 11:45:00"), # 104 mins gap
        pd.Timestamp("2024-01-01 11:46:00")
    ]
    df = pd.DataFrame({"is_muhurat": False}, index=timestamps)
    
    sessions = assign_session_id(df)
    assert sessions.iloc[1] == 1
    assert sessions.iloc[2] == 2

def test_muhurat_boundary():
    # Even without a time gap > 90m, is_muhurat flag change forces a boundary
    timestamps = [
        pd.Timestamp("2024-01-01 18:00:00"),
        pd.Timestamp("2024-01-01 18:01:00"),
        pd.Timestamp("2024-01-01 18:02:00")
    ]
    df = pd.DataFrame({
        "is_muhurat": [False, True, True]
    }, index=timestamps)
    
    sessions = assign_session_id(df)
    assert sessions.iloc[0] == 1
    assert sessions.iloc[1] == 2
    assert sessions.iloc[2] == 2
