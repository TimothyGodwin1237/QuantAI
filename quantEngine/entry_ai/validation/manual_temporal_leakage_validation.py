import os
import sys
import pandas as pd
import numpy as np
from datetime import datetime, timedelta

# Adjust path if executed from root
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '../..')))

from entry_ai.features.feature_generator import generate_features
from entry_ai.features.feature_config import FEATURE_NAMES
from entry_ai.labeling.triple_barrier import generate_triple_barrier_labels
from entry_ai.dataset.dataset_builder import build_entry_ai_dataset

def create_synthetic_market_data(n_rows: int = 1500) -> tuple[pd.DataFrame, pd.Series]:
    base = datetime(2025, 1, 1, 9, 15)
    
    # 1 session per day, 375 mins each (standard NSE hours)
    ts = []
    sessions = []
    
    current_time = base
    sess_id = 0
    for i in range(n_rows):
        if i > 0 and i % 375 == 0:
            current_time += timedelta(days=1)
            current_time = current_time.replace(hour=9, minute=15)
            sess_id += 1
            
        ts.append(current_time)
        sessions.append(sess_id)
        current_time += timedelta(minutes=1)
        
    # Create deterministic non-flat data to ensure indicators calculate properly
    prices = np.linspace(100, 200, n_rows) + np.sin(np.linspace(0, 50, n_rows)) * 10
    
    df = pd.DataFrame({
        'timestamp': ts,
        'open': prices,
        'high': prices + 2,
        'low': prices - 2,
        'close': prices + 0.5,
        'session_progress_percent': (np.arange(n_rows) % 375) / 375.0,
        'is_muhurat': [False] * n_rows
    })
    
    return df, pd.Series(sessions, index=df.index)

def test_1_feature_causality():
    df, sessions = create_synthetic_market_data(1500)
    
    # Test multiple cutoffs: early, mid, late session, and boundary
    cutoffs = [20, 200, 374, 375, 500, 749, 750, 1000]
    
    for T in cutoffs:
        df_feat_a = generate_features(df.copy(), sessions.copy())
        
        # Mutate all potential inputs in the future
        df_mutated = df.copy()
        for col in ['open', 'high', 'low', 'close']:
            df_mutated.loc[T:, col] *= 1.5
            
        df_feat_b = generate_features(df_mutated, sessions.copy())
        
        # Features before T must be identical. T-1 is the last unmutated candle.
        pd.testing.assert_frame_equal(
            df_feat_a.loc[:T-1, FEATURE_NAMES],
            df_feat_b.loc[:T-1, FEATURE_NAMES]
        )

def test_2_label_future_sensitivity():
    # Construct a deterministic scenario where T hits a known outcome
    df, sessions = create_synthetic_market_data(1000)
    
    # Set flat price so volatility is extremely low but non-zero, then target is reachable
    df['open'] = 100.0
    df['high'] = 100.1
    df['low'] = 99.9
    df['close'] = 100.0
    
    df_feat = generate_features(df.copy(), sessions.copy())
    
    # Use a fixed small volatility for predictable targets
    vol = pd.Series(0.01, index=df.index)
    
    labels_a = generate_triple_barrier_labels(df_feat.copy(), sessions, vol)
    
    T = 500
    df_feat_mutated = df_feat.copy()
    
    # Force a massive spike right after T to guarantee a CALL target hit
    df_feat_mutated.loc[T+1:T+10, 'high'] = 200.0
    df_feat_mutated.loc[T+1:T+10, 'close'] = 200.0
    
    labels_b = generate_triple_barrier_labels(df_feat_mutated, sessions, vol)
    
    label_a_T = labels_a.loc[T, 'label']
    label_b_T = labels_b.loc[T, 'label']
    
    # Label at T should now be CALL (0) due to future upward price spike
    from entry_ai.labeling.label_config import CALL
    assert label_b_T == CALL, f"Expected label at T to become CALL ({CALL}), got {label_b_T}"

def test_3_no_negative_shifts():
    import ast
    base_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), '../features'))
    for file in os.listdir(base_dir):
        if not file.endswith('.py'): continue
        with open(os.path.join(base_dir, file), 'r', encoding='utf-8') as f:
            code = f.read()
        tree = ast.parse(code)
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == 'shift':
                for arg in node.args:
                    if isinstance(arg, ast.UnaryOp) and isinstance(arg.op, ast.USub):
                        assert False, f"Negative shift detected in {file}"
                for kw in node.keywords:
                    if kw.arg == 'periods' and isinstance(kw.value, ast.UnaryOp) and isinstance(kw.value.op, ast.USub):
                        assert False, f"Negative shift detected in {file}"

def test_4_no_centered_rolling():
    import ast
    base_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), '../features'))
    for file in os.listdir(base_dir):
        if not file.endswith('.py'): continue
        with open(os.path.join(base_dir, file), 'r', encoding='utf-8') as f:
            code = f.read()
        tree = ast.parse(code)
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == 'rolling':
                for kw in node.keywords:
                    if kw.arg == 'center' and getattr(kw.value, 'value', False) is True:
                        assert False, f"Centered rolling window detected in {file}"

def test_4b_no_backward_filling():
    import ast
    base_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), '../features'))
    for file in os.listdir(base_dir):
        if not file.endswith('.py'): continue
        with open(os.path.join(base_dir, file), 'r', encoding='utf-8') as f:
            code = f.read()
        tree = ast.parse(code)
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                if node.func.attr in ['bfill', 'backfill']:
                    assert False, f"{node.func.attr}() detected in {file}"
                elif node.func.attr == 'fillna':
                    for kw in node.keywords:
                        if kw.arg == 'method' and isinstance(kw.value, ast.Constant) and kw.value.value in ['bfill', 'backfill']:
                            assert False, f"fillna(method='{kw.value.value}') detected in {file}"

def test_4c_no_future_groupby_transform():
    import ast
    base_dir = os.path.abspath(os.path.join(os.path.dirname(__file__), '../features'))
    forbidden_aggs = ['max', 'min', 'mean', 'sum', 'median', 'std', 'var', 'first', 'last']
    for file in os.listdir(base_dir):
        if not file.endswith('.py'): continue
        with open(os.path.join(base_dir, file), 'r', encoding='utf-8') as f:
            code = f.read()
        tree = ast.parse(code)
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                if node.func.attr == 'transform':
                    # Walk down the AST of the calling object to see if 'groupby' exists
                    # This handles chained calls like df.groupby(...)[col].transform(...)
                    current = node.func.value
                    is_groupby = False
                    while isinstance(current, (ast.Call, ast.Attribute, ast.Subscript)):
                        if isinstance(current, ast.Call) and isinstance(current.func, ast.Attribute) and current.func.attr == 'groupby':
                            is_groupby = True
                            break
                        if isinstance(current, ast.Call):
                            current = current.func
                        elif isinstance(current, ast.Attribute):
                            current = current.value
                        elif isinstance(current, ast.Subscript):
                            current = current.value
                        else:
                            break
                            
                    if is_groupby:
                        if len(node.args) > 0 and isinstance(node.args[0], ast.Constant):
                            if node.args[0].value in forbidden_aggs:
                                assert False, f"Non-causal groupby.transform('{node.args[0].value}') detected in {file}"

def test_5_session_causality():
    df, sessions = create_synthetic_market_data(1500)
    
    # Session boundaries: 374 (end S1), 375 (start S2), 749 (end S2), 750 (start S3)
    cutoffs = [374, 375, 749, 750]
    
    for T in cutoffs:
        df_feat_a = generate_features(df.copy(), sessions.copy())
        
        df_mutated = df.copy()
        for col in ['open', 'high', 'low', 'close']:
            df_mutated.loc[T:, col] *= 2.0
        
        df_feat_b = generate_features(df_mutated, sessions.copy())
        
        pd.testing.assert_frame_equal(
            df_feat_a.loc[:T-1, FEATURE_NAMES],
            df_feat_b.loc[:T-1, FEATURE_NAMES]
        )

def test_6_volatility_causality():
    df, sessions = create_synthetic_market_data(1500)
    
    cutoffs = [20, 200, 374, 375, 500, 749]
    for T in cutoffs:
        df_feat_a = generate_features(df.copy(), sessions.copy())
        
        df_mutated = df.copy()
        for col in ['open', 'high', 'low', 'close']:
            df_mutated.loc[T:, col] *= 1.5
        
        df_feat_b = generate_features(df_mutated, sessions.copy())
        
        vol_a = df_feat_a['realized_volatility_10'].iloc[:T]
        vol_b = df_feat_b['realized_volatility_10'].iloc[:T]
        
        pd.testing.assert_series_equal(vol_a, vol_b)

def test_7_dataset_alignment():
    df, sessions = create_synthetic_market_data(100)
    df_feat = generate_features(df, sessions)
    df_feat['signal_timestamp'] = df_feat['timestamp']
    labels = generate_triple_barrier_labels(df_feat, sessions, df_feat['realized_volatility_10'])
    
    X, y, meta, stats = build_entry_ai_dataset(df_feat, labels, FEATURE_NAMES)
    assert X.index.equals(y.index)
    assert len(X) == len(y)
    
def test_8_no_future_feature_columns():
    df, sessions = create_synthetic_market_data(100)
    df_feat = generate_features(df, sessions)
    df_feat['signal_timestamp'] = df_feat['timestamp']
    labels = generate_triple_barrier_labels(df_feat, sessions, df_feat['realized_volatility_10'])
    
    X, y, meta, stats = build_entry_ai_dataset(df_feat, labels, FEATURE_NAMES)
    
    from entry_ai.dataset.dataset_builder import FORBIDDEN_COLUMNS
    
    assert list(X.columns) == list(FEATURE_NAMES), "X columns do not match FEATURE_NAMES strictly"
    
    for col in X.columns:
        assert col not in FORBIDDEN_COLUMNS, f"Forbidden column {col} found in X"

if __name__ == "__main__":
    print("Running Temporal Leakage Validation...")
    test_1_feature_causality()
    test_2_label_future_sensitivity()
    test_3_no_negative_shifts()
    test_4_no_centered_rolling()
    test_4b_no_backward_filling()
    test_4c_no_future_groupby_transform()
    test_5_session_causality()
    test_6_volatility_causality()
    test_7_dataset_alignment()
    test_8_no_future_feature_columns()
    print("Temporal Leakage Validation PASSED.")
