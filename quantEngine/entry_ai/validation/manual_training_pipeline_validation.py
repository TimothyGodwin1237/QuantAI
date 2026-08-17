import os
import sys
import json
import shutil
import tempfile
from unittest.mock import patch
import pandas as pd
import numpy as np
from datetime import datetime, timedelta

from entry_ai.train import run_pipeline, load_historical_data
from entry_ai.config.training_config import TrainingConfig

def test_imports_successfully():
    import entry_ai.train
    assert entry_ai.train.run_pipeline is not None

def test_invalid_real_data_fails_clearly():
    # Mock the database health check to return False, ensuring offline failure
    config = TrainingConfig(symbol='INVALID_SYMBOL_XYZ')
    try:
        with patch('db.connection.health_check', return_value=False):
            load_historical_data(config.symbol)
        assert False, "Should have failed with RuntimeError due to database unavailable"
    except Exception as e:
        assert "Unable to connect to the database" in str(e) or "No data found" in str(e)

def test_pipeline_execution_mechanics():
    """
    Test the pipeline mechanics using a mocked dataset to ensure:
    - boundaries
    - exactly once training
    - persistence
    - immutability
    """
    from zoneinfo import ZoneInfo
    ist = ZoneInfo("Asia/Kolkata")
    base = datetime(2025, 1, 1, 9, 0, tzinfo=ist)
    ts = [base + timedelta(minutes=i) for i in range(1000)]
    
    rng = np.random.default_rng(42)
    mock_raw = pd.DataFrame({
        'timestamp': ts,
        'open': rng.uniform(100, 200, 1000),
        'high': rng.uniform(100, 200, 1000),
        'low': rng.uniform(100, 200, 1000),
        'close': rng.uniform(100, 200, 1000),
        'session_progress_percent': rng.uniform(0, 1, 1000),
        'is_muhurat': [False] * 1000
    })
    
    # Ensure high >= low etc just to prevent any downstream math warnings
    mock_raw['high'] = mock_raw[['open', 'close', 'high', 'low']].max(axis=1)
    mock_raw['low'] = mock_raw[['open', 'close', 'high', 'low']].min(axis=1)
    
    temp_dir = tempfile.mkdtemp()
    
    config = TrainingConfig(
        symbol='MOCK_SYMBOL',
        output_dir=temp_dir,
        session_start="00:00",
        session_end="23:59",
        xgboost_params={'n_estimators': 2, 'max_depth': 2, 'objective': 'multi:softprob', 'num_class': 3}
    )
    
    # Track calls
    call_counts = {
        'train': 0,
        'select_policy': 0,
        'evaluate': 0
    }
    
    import entry_ai.train as train_mod
    orig_train = train_mod.train_entry_ai_model
    orig_select = train_mod.select_decision_policy
    orig_eval = train_mod.evaluate_test_set
    
    def mock_train(*args, **kwargs):
        call_counts['train'] += 1
        return orig_train(*args, **kwargs)
        
    def mock_select(*args, **kwargs):
        assert call_counts['train'] == 1, "Policy selection must happen after training exactly once"
        call_counts['select_policy'] += 1
        assert kwargs.get('min_trade_rate') == config.min_trade_rate, "Must pass min_trade_rate from config"
        from entry_ai.decision.policy_selector import PolicySelectionResult
        from entry_ai.decision.decision_config import DecisionConfig
        return PolicySelectionResult(
            selected_config=DecisionConfig(0.5, 0.0),
            validation_metrics={"trade_rate": 0.5, "macro_f1": 0.6},
            candidate_results=[],
            selection_criteria={}
        )
        
    def mock_eval(*args, **kwargs):
        assert call_counts['select_policy'] == 1, "Evaluation must happen after policy selection exactly once"
        call_counts['evaluate'] += 1
        from entry_ai.evaluation.test_evaluation_result import TestEvaluationResult
        return TestEvaluationResult(
            selected_config=args[2],
            test_row_count=100,
            call_count=30,
            put_count=30,
            no_trade_count=40,
            trade_count=60,
            trade_rate=0.6,
            accuracy=0.5,
            macro_f1=0.5,
            precision=0.5,
            recall=0.5,
            call_precision=0.5,
            call_recall=0.5,
            put_precision=0.5,
            put_recall=0.5,
            no_trade_precision=0.5,
            no_trade_recall=0.5,
            directional_accuracy=0.5,
            confusion_matrix=((10,10,10),(10,10,10),(10,10,20))
        )
        
    def mock_labels(*args, **kwargs):
        # Return a deterministic label df based on the input df_features size
        df_features = args[0]
        from entry_ai.labeling.label_config import CALL, PUT, NO_TRADE
        n_rows = len(df_features)
        labels = rng.choice([CALL, PUT, NO_TRADE], n_rows)
        label_names = [{CALL: "CALL", PUT: "PUT", NO_TRADE: "NO_TRADE"}[x] for x in labels]
        
        df_l = pd.DataFrame({
            'signal_timestamp': df_features['timestamp'].copy(),
            'label': labels,
            'label_name': label_names
        }, index=df_features.index)
        return df_l
        
    try:
        with patch('entry_ai.train.load_historical_data', return_value=mock_raw):
            with patch('entry_ai.train.generate_entry_labels', side_effect=mock_labels):
                with patch('entry_ai.train.train_entry_ai_model', side_effect=mock_train):
                    with patch('entry_ai.train.select_decision_policy', side_effect=mock_select):
                        with patch('entry_ai.train.evaluate_test_set', side_effect=mock_eval):
                            train_mod.run_pipeline(config)
                        
        assert call_counts['train'] == 1
        assert call_counts['select_policy'] == 1
        assert call_counts['evaluate'] == 1
        
        # Check persistence
        runs = os.listdir(temp_dir)
        assert len(runs) == 1
        run_id = runs[0]
        run_dir = os.path.join(temp_dir, run_id)
        
        assert os.path.exists(os.path.join(run_dir, "model", "xgboost_model.json"))
        assert os.path.exists(os.path.join(run_dir, "manifest.json"))
        
        with open(os.path.join(run_dir, "manifest.json"), 'r') as f:
            manifest = json.load(f)
            
        assert manifest['run_id'] == run_id
        assert manifest['instrument'] == 'MOCK_SYMBOL'
        assert manifest['raw_row_count'] == 1000
        assert 'eligible_row_count' in manifest
        assert 'eligibility_report' in manifest
        assert 'excluded_rows' in manifest['eligibility_report']
        assert 'selected_policy' in manifest
        assert 'final_test_metrics' in manifest
        assert 'trade_rate' in manifest['final_test_metrics']
        
    finally:
        shutil.rmtree(temp_dir)
        
if __name__ == "__main__":
    print("Running Training Pipeline Validation...")
    test_imports_successfully()
    test_invalid_real_data_fails_clearly()
    test_pipeline_execution_mechanics()
    print("Training Pipeline Validation PASSED.")
