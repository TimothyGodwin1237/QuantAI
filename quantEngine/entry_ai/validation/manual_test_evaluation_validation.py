import copy
import numpy as np
import pandas as pd
from datetime import datetime, timedelta
import xgboost as xgb

from entry_ai.labeling.label_config import CALL, PUT, NO_TRADE
from entry_ai.preprocessing.training_preprocessor import PreprocessedDataset
from entry_ai.training import train_entry_ai_model
from entry_ai.decision.decision_config import DecisionConfig
from entry_ai.evaluation.test_evaluation import evaluate_test_set
from entry_ai.evaluation.test_evaluation_result import TestEvaluationResult

print("Running Test Evaluation Validation...")

def expect_val_err(func, message="Expected ValueError"):
    try:
        func()
    except ValueError:
        return
    raise AssertionError(message)

def create_mock_dataset():
    base = datetime(2025, 1, 1, 9, 0)
    ts = [base + timedelta(minutes=i) for i in range(100)]
    rng = np.random.default_rng(42)
    
    X_train = pd.DataFrame({
        "f1": rng.standard_normal(100),
        "f2": rng.standard_normal(100)
    }, index=ts)
    y_train = pd.Series(rng.choice([CALL, PUT, NO_TRADE], 100), index=ts)
    meta_train = pd.DataFrame({"close": rng.standard_normal(100), "signal_timestamp": ts}, index=ts)
    
    # 20 validation rows
    ts_val = [base + timedelta(days=1, minutes=i) for i in range(20)]
    X_val = pd.DataFrame({
        "f1": rng.standard_normal(20),
        "f2": rng.standard_normal(20)
    }, index=ts_val)
    y_val = pd.Series(rng.choice([CALL, PUT, NO_TRADE], 20), index=ts_val)
    meta_val = pd.DataFrame({"close": rng.standard_normal(20), "signal_timestamp": ts_val}, index=ts_val)

    # 30 test rows
    ts_test = [base + timedelta(days=2, minutes=i) for i in range(30)]
    X_test = pd.DataFrame({
        "f1": rng.standard_normal(30),
        "f2": rng.standard_normal(30)
    }, index=ts_test)
    y_test = pd.Series(rng.choice([CALL, PUT, NO_TRADE], 30), index=ts_test)
    meta_test = pd.DataFrame({"close": rng.standard_normal(30), "signal_timestamp": ts_test}, index=ts_test)
    
    return PreprocessedDataset(
        X_train=X_train,
        y_train=y_train,
        metadata_train=meta_train,
        X_validation=X_val,
        y_validation=y_val,
        metadata_validation=meta_val,
        X_test=X_test,
        y_test=y_test,
        metadata_test=meta_test,
        summary={}
    )

class HostileTestDataset:
    def __init__(self, ds): self._ds = ds
    @property
    def X_train(self): raise RuntimeError("Leakage!")
    @property
    def y_train(self): raise RuntimeError("Leakage!")
    @property
    def metadata_train(self): raise RuntimeError("Leakage!")
    @property
    def X_validation(self): raise RuntimeError("Leakage!")
    @property
    def y_validation(self): raise RuntimeError("Leakage!")
    @property
    def metadata_validation(self): raise RuntimeError("Leakage!")
    @property
    def X_test(self): return self._ds.X_test
    @property
    def y_test(self): return self._ds.y_test
    @property
    def metadata_test(self): return self._ds.metadata_test
    
def test_evaluation_success_and_determinism():
    ds = create_mock_dataset()
    art = train_entry_ai_model(ds)
    config = DecisionConfig(0.70, 0.15)
    
    r1 = evaluate_test_set(art, ds, config)
    r2 = evaluate_test_set(art, ds, config)
    
    assert isinstance(r1, TestEvaluationResult)
    assert r1.test_row_count == 30
    assert r1 == r2
    
    assert r1.selected_config == DecisionConfig(0.70, 0.15)
    
    # Invariant checks
    assert r1.call_count + r1.put_count + r1.no_trade_count == r1.test_row_count
    assert r1.trade_count == r1.call_count + r1.put_count
    assert 0 <= r1.trade_rate <= 1
    
    cm = r1.confusion_matrix
    assert len(cm) == 3 and all(len(row) == 3 for row in cm)
    assert sum(sum(row) for row in cm) == r1.test_row_count

def test_hostile_leakage():
    ds = create_mock_dataset()
    art = train_entry_ai_model(ds)
    config = DecisionConfig(0.70, 0.15)
    
    hostile_ds = HostileTestDataset(ds)
    
    import entry_ai.evaluation.test_evaluation as teval
    orig_isinstance = isinstance
    def fake_isinstance(obj, cls):
        if cls == PreprocessedDataset and obj.__class__.__name__ == 'HostileTestDataset': return True
        return orig_isinstance(obj, cls)
    teval.isinstance = fake_isinstance
    
    try:
        evaluate_test_set(art, hostile_ds, config) # type: ignore
    finally:
        teval.isinstance = orig_isinstance

def test_model_immutability():
    ds = create_mock_dataset()
    art = train_entry_ai_model(ds)
    config = DecisionConfig(0.70, 0.15)
    
    def raise_fit(*args, **kwargs):
        raise RuntimeError("Model was refit!")
        
    art.model.fit = raise_fit
    evaluate_test_set(art, ds, config)

def test_predict_proba_called_exactly_once():
    ds = create_mock_dataset()
    art = train_entry_ai_model(ds)
    config = DecisionConfig(0.70, 0.15)
    
    orig_proba = art.model.predict_proba
    calls = 0
    
    def mock_proba(X):
        nonlocal calls
        calls += 1
        return orig_proba(X)
        
    art.model.predict_proba = mock_proba
    evaluate_test_set(art, ds, config)
    assert calls == 1

def test_input_immutability():
    ds = create_mock_dataset()
    art = train_entry_ai_model(ds)
    config = DecisionConfig(0.70, 0.15)
    
    orig_X_test = copy.deepcopy(ds.X_test)
    orig_y_test = copy.deepcopy(ds.y_test)
    orig_meta_test = copy.deepcopy(ds.metadata_test)
    
    evaluate_test_set(art, ds, config)
    
    pd.testing.assert_frame_equal(ds.X_test, orig_X_test)
    pd.testing.assert_series_equal(ds.y_test, orig_y_test)
    pd.testing.assert_frame_equal(ds.metadata_test, orig_meta_test)

def test_config_immutability():
    ds = create_mock_dataset()
    art = train_entry_ai_model(ds)
    config = DecisionConfig(0.70, 0.15)
    
    r = evaluate_test_set(art, ds, config)
    assert r.selected_config is config

def test_schema_validations():
    ds = create_mock_dataset()
    art = train_entry_ai_model(ds)
    config = DecisionConfig(0.70, 0.15)
    
    from dataclasses import replace
    # Empty dataset
    ds_empty = replace(ds, X_test=pd.DataFrame(columns=["f1", "f2"]), y_test=pd.Series(dtype=int))
    expect_val_err(lambda: evaluate_test_set(art, ds_empty, config))
    
    # Feature mismatch
    ds_bad_feat = replace(ds, 
        X_test=pd.DataFrame({"f1": [1.0], "bad": [2.0]}, index=ds.X_test.index[:1]),
        y_test=ds.y_test.iloc[:1]
    )
    expect_val_err(lambda: evaluate_test_set(art, ds_bad_feat, config))
    
    # Invalid labels
    bad_y = ds.y_test.copy().astype(object)
    bad_y.iloc[0] = "INVALID"
    ds_bad_label = replace(ds, y_test=bad_y)
    expect_val_err(lambda: evaluate_test_set(art, ds_bad_label, config))
    
    # Index mismatch
    bad_y_idx = ds.y_test.copy()
    bad_y_idx.index = [i for i in range(len(ds.y_test))]
    ds_bad_idx = replace(ds, y_test=bad_y_idx)
    expect_val_err(lambda: evaluate_test_set(art, ds_bad_idx, config))
    
    # Model classes mismatch
    bad_model = xgb.XGBClassifier()
    bad_model.fit(np.array([[0,0], [1,1]]), np.array([0, 1]))
    art_bad = replace(art, model=bad_model)
    expect_val_err(lambda: evaluate_test_set(art_bad, ds, config))
    
    # Non-numeric dtype
    ds_non_num = replace(ds, X_test=pd.DataFrame({"f1": ["a"] * 30, "f2": [1.0] * 30}, index=ds.X_test.index))
    expect_val_err(lambda: evaluate_test_set(art, ds_non_num, config))

def test_probability_validations():
    ds = create_mock_dataset()
    art = train_entry_ai_model(ds)
    config = DecisionConfig(0.70, 0.15)
    
    orig_proba = art.model.predict_proba
    
    def run_prob(mock_fn):
        art.model.predict_proba = mock_fn
        try:
            expect_val_err(lambda: evaluate_test_set(art, ds, config))
        finally:
            art.model.predict_proba = orig_proba
            
    run_prob(lambda X: np.zeros((len(X), 2)))
    run_prob(lambda X: np.full((len(X), 3), np.nan))
    run_prob(lambda X: np.full((len(X), 3), np.inf))
    run_prob(lambda X: np.full((len(X), 3), -0.1))
    run_prob(lambda X: np.full((len(X), 3), 1.1))
    run_prob(lambda X: np.full((len(X), 3), 0.5))
    run_prob(lambda X: np.tile(np.array([0.60, 0.30, 0.1001]), (len(X), 1)))
    run_prob(lambda X: np.tile(np.array([0.60, 0.30, 0.100005]), (len(X), 1))) # Difference > 1e-6
    
    # Valid exact boundary (difference is 5e-7 < 1e-6)
    art.model.predict_proba = lambda X: np.tile(np.array([0.60, 0.30, 0.1000005]), (len(X), 1))
    evaluate_test_set(art, ds, config)
    art.model.predict_proba = orig_proba

def test_exact_metrics_calculation():
    from entry_ai.evaluation.test_evaluation import evaluate_test_set
    from dataclasses import replace
    ds = create_mock_dataset()
    art = train_entry_ai_model(ds)
    config = DecisionConfig(0.70, 0.15)
    
    # We want 6 test rows: CALL, PUT, NO_TRADE, CALL, PUT, NO_TRADE
    y_test_fixed = pd.Series([CALL, PUT, NO_TRADE, CALL, PUT, NO_TRADE], index=ds.y_test.index[:6])
    ds_fixed = replace(ds, X_test=ds.X_test.iloc[:6], y_test=y_test_fixed, metadata_test=ds.metadata_test.iloc[:6])
    
    orig_proba = art.model.predict_proba
    
    # Force probabilities to produce decisions: CALL, PUT, NO_TRADE, CALL, CALL, NO_TRADE
    # DecisionConfig(0.70, 0.15)
    # Row 0: CALL (0.80, 0.10, 0.10)
    # Row 1: PUT (0.10, 0.80, 0.10)
    # Row 2: NO_TRADE (0.40, 0.40, 0.20)
    # Row 3: CALL (0.80, 0.10, 0.10)
    # Row 4: CALL (0.80, 0.10, 0.10) -> WRONG (True is PUT)
    # Row 5: NO_TRADE (0.40, 0.40, 0.20)
    
    probs = np.array([
        [0.80, 0.10, 0.10],
        [0.10, 0.80, 0.10],
        [0.40, 0.40, 0.20],
        [0.80, 0.10, 0.10],
        [0.80, 0.10, 0.10],
        [0.40, 0.40, 0.20],
    ])
    
    art.model.predict_proba = lambda X: probs
    try:
        r = evaluate_test_set(art, ds_fixed, config)
    finally:
        art.model.predict_proba = orig_proba
        
    assert r.call_count == 3
    assert r.put_count == 1
    assert r.no_trade_count == 2
    assert r.trade_count == 4
    assert np.isclose(r.trade_rate, 4.0 / 6.0)
    
    # Exact decisions: [0, 1, 2, 0, 0, 2]
    # True labels: [0, 1, 2, 0, 1, 2]
    # Accuracy: 5/6 correct
    assert np.isclose(r.accuracy, 5.0 / 6.0)
    
    # Precision: CALL=2/3, PUT=1/1, NO_TRADE=2/2
    assert np.isclose(r.call_precision, 2.0 / 3.0)
    assert np.isclose(r.put_precision, 1.0)
    assert np.isclose(r.no_trade_precision, 1.0)
    
    # Recall: CALL=2/2, PUT=1/2, NO_TRADE=2/2
    assert np.isclose(r.call_recall, 1.0)
    assert np.isclose(r.put_recall, 0.5)
    assert np.isclose(r.no_trade_recall, 1.0)
    
    # Macro F1
    f1_call = 2 * (2/3 * 1.0) / (2/3 + 1.0) # 0.8
    f1_put = 2 * (1.0 * 0.5) / (1.0 + 0.5) # 0.666...
    f1_nt = 2 * (1.0 * 1.0) / (1.0 + 1.0) # 1.0
    assert np.isclose(r.macro_f1, (f1_call + f1_put + f1_nt) / 3.0)
    
    # Directional Accuracy
    # Trade mask: rows 0, 1, 3, 4. 
    # Decisions: CALL, PUT, CALL, CALL
    # True: CALL, PUT, CALL, PUT
    # Correct: True, True, True, False -> 3/4 = 0.75
    assert np.isclose(r.directional_accuracy, 0.75)
    
    cm = r.confusion_matrix
    assert cm[0][0] == 2 # True CALL, Pred CALL
    assert cm[1][0] == 1 # True PUT, Pred CALL
    assert cm[1][1] == 1 # True PUT, Pred PUT
    assert cm[2][2] == 2 # True NT, Pred NT

if __name__ == "__main__":
    test_evaluation_success_and_determinism()
    test_hostile_leakage()
    test_model_immutability()
    test_predict_proba_called_exactly_once()
    test_input_immutability()
    test_config_immutability()
    test_schema_validations()
    test_probability_validations()
    test_exact_metrics_calculation()
    print("Test Evaluation Validation PASSED.")
