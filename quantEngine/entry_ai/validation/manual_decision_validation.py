import numpy as np
import pandas as pd
from datetime import datetime, timedelta

from entry_ai.labeling.label_config import CALL, PUT, NO_TRADE
from entry_ai.preprocessing.training_preprocessor import PreprocessedDataset
from entry_ai.training import train_entry_ai_model
from entry_ai.decision import (
    DecisionConfig, 
    decide_from_probabilities, 
    select_decision_policy,
    default_candidate_configs
)

print("Running Decision Policy Validation...")

def expect_val_err(func, message="Expected ValueError"):
    try:
        func()
    except ValueError:
        return
    raise AssertionError(message)

def test_decision_policy_rules():
    config = DecisionConfig(minimum_direction_probability=0.70, minimum_probability_margin=0.15)
    
    # Valid CALL decision.
    # CALL=0.76, PUT=0.14, NO_TRADE=0.10
    r1 = decide_from_probabilities(np.array([0.76, 0.14, 0.10]), config)
    assert r1.decision == CALL
    assert r1.selected_probability == 0.76
    assert r1.opposing_probability == 0.14
    assert np.isclose(r1.probability_margin, 0.62)
    assert r1.confidence_passed and r1.margin_passed
    
    # Valid PUT decision.
    r2 = decide_from_probabilities(np.array([0.10, 0.82, 0.08]), config)
    assert r2.decision == PUT
    assert r2.selected_probability == 0.82
    
    # Weak CALL becomes NO_TRADE.
    r3 = decide_from_probabilities(np.array([0.65, 0.20, 0.15]), config)
    assert r3.decision == NO_TRADE
    assert not r3.confidence_passed
    
    # Weak PUT becomes NO_TRADE.
    r4 = decide_from_probabilities(np.array([0.20, 0.65, 0.15]), config)
    assert r4.decision == NO_TRADE
    assert not r4.confidence_passed
    
    # Exact confidence boundary.
    r5 = decide_from_probabilities(np.array([0.70, 0.10, 0.20]), config)
    assert r5.decision == CALL
    
    # Exact margin boundary.
    config2 = DecisionConfig(minimum_direction_probability=0.75, minimum_probability_margin=0.50)
    r6 = decide_from_probabilities(np.array([0.75, 0.25, 0.00]), config2)
    assert r6.decision == CALL
    assert np.isclose(r6.probability_margin, 0.50)

    # Equal probability determinism.
    config3 = DecisionConfig(minimum_direction_probability=0.40, minimum_probability_margin=0.00)
    r7 = decide_from_probabilities(np.array([0.40, 0.40, 0.20]), config3)
    assert r7.decision == CALL
    assert np.isclose(r7.probability_margin, 0.0)
    assert r7.confidence_passed and r7.margin_passed
    
    # Equal probability fails standard margin.
    r8 = decide_from_probabilities(np.array([0.40, 0.40, 0.20]), config)
    assert r8.decision == NO_TRADE
    assert not r8.confidence_passed
    assert not r8.margin_passed
    
    # High NO_TRADE probability does NOT independently block a trade under the current architecture.
    r9 = decide_from_probabilities(np.array([0.75, 0.05, 0.20]), config)
    assert r9.decision == CALL

def test_decision_config_type_validation():
    probabilities = np.array([0.70, 0.20, 0.10])
    expect_val_err(lambda: decide_from_probabilities(probabilities, "invalid"))
    expect_val_err(lambda: decide_from_probabilities(probabilities, None))

def test_probability_validation():
    config = DecisionConfig(0.70, 0.15)
    
    # Invalid probability length.
    expect_val_err(lambda: decide_from_probabilities(np.array([0.5, 0.5]), config))
    
    # NaN probability.
    expect_val_err(lambda: decide_from_probabilities(np.array([np.nan, 0.5, 0.5]), config))
    
    # Inf probability.
    expect_val_err(lambda: decide_from_probabilities(np.array([np.inf, 0.5, 0.5]), config))
    
    # Negative probability.
    expect_val_err(lambda: decide_from_probabilities(np.array([-0.1, 0.8, 0.3]), config))
    
    # Probability greater than 1.
    expect_val_err(lambda: decide_from_probabilities(np.array([1.1, -0.1, 0.0]), config))
    
    # Probabilities not summing to 1.
    expect_val_err(lambda: decide_from_probabilities(np.array([0.5, 0.5, 0.5]), config))
    
def test_config_validation():
    # Invalid configuration bounds
    expect_val_err(lambda: DecisionConfig(0.0, 0.1))
    expect_val_err(lambda: DecisionConfig(1.1, 0.1))
    expect_val_err(lambda: DecisionConfig(0.5, -0.1))
    expect_val_err(lambda: DecisionConfig(0.5, 1.1))
    
    # Non-finite values
    expect_val_err(lambda: DecisionConfig(float("nan"), 0.1))
    expect_val_err(lambda: DecisionConfig(float("inf"), 0.1))
    expect_val_err(lambda: DecisionConfig(0.5, float("nan")))
    expect_val_err(lambda: DecisionConfig(0.5, float("inf")))
    
def create_mock_dataset():
    base = datetime(2025, 1, 1, 9, 0)
    ts = [base + timedelta(minutes=i) for i in range(100)]
    rng = np.random.default_rng(42)
    
    X_train = pd.DataFrame({'f1': rng.random(70), 'f2': rng.random(70)})
    y_train = pd.Series([CALL, PUT, NO_TRADE, CALL] * 17 + [CALL, PUT])
    m_train = pd.DataFrame({'signal_timestamp': ts[:70]})
    X_train.index = np.arange(70); y_train.index = np.arange(70); m_train.index = np.arange(70)
    
    X_val = pd.DataFrame({'f1': rng.random(15), 'f2': rng.random(15)})
    y_val = pd.Series([CALL, PUT, NO_TRADE] * 5)
    m_val = pd.DataFrame({'signal_timestamp': ts[70:85]})
    X_val.index = np.arange(70, 85); y_val.index = np.arange(70, 85); m_val.index = np.arange(70, 85)
    
    X_test = pd.DataFrame({'f1': rng.random(15), 'f2': rng.random(15)})
    y_test = pd.Series([NO_TRADE, CALL, PUT] * 5)
    m_test = pd.DataFrame({'signal_timestamp': ts[85:100]})
    X_test.index = np.arange(85, 100); y_test.index = np.arange(85, 100); m_test.index = np.arange(85, 100)
    
    return PreprocessedDataset(X_train, y_train, m_train, X_val, y_val, m_val, X_test, y_test, m_test, {})

class HostileDataset:
    def __init__(self, ds): self._ds = ds
    @property
    def X_train(self): raise RuntimeError("Accessed X_train")
    @property
    def y_train(self): raise RuntimeError("Accessed y_train")
    @property
    def metadata_train(self): raise RuntimeError("Accessed metadata_train")
    @property
    def X_test(self): raise RuntimeError("Accessed X_test")
    @property
    def y_test(self): raise RuntimeError("Accessed y_test")
    @property
    def metadata_test(self): raise RuntimeError("Accessed metadata_test")
    @property
    def X_validation(self): return self._ds.X_validation
    @property
    def y_validation(self): return self._ds.y_validation
    @property
    def metadata_validation(self): return self._ds.metadata_validation

def test_policy_selector_leakage():
    ds = create_mock_dataset()
    art = train_entry_ai_model(ds)
    h_ds = HostileDataset(ds)
    configs = default_candidate_configs()
    
    import entry_ai.decision.policy_selector as psel
    orig_isinstance = isinstance
    def fake_isinstance(obj, cls):
        if cls == PreprocessedDataset and obj.__class__.__name__ == 'HostileDataset': return True
        return orig_isinstance(obj, cls)
    psel.isinstance = fake_isinstance
    try:
        res = select_decision_policy(art, h_ds, configs, min_trade_rate=0.01) # type: ignore
        assert res.selected_config is not None
    finally:
        psel.isinstance = orig_isinstance

def test_model_immutability():
    ds = create_mock_dataset()
    art = train_entry_ai_model(ds)
    configs = default_candidate_configs()
    
    fit_called = False
    orig_fit = art.model.fit
    def hostile_fit(*args, **kwargs):
        nonlocal fit_called
        fit_called = True
        raise RuntimeError("Model was refit!")
    art.model.fit = hostile_fit
    
    try:
        select_decision_policy(art, ds, configs, min_trade_rate=0.01)
    finally:
        art.model.fit = orig_fit
        
    assert not fit_called

def test_always_no_trade_rejected():
    ds = create_mock_dataset()
    art = train_entry_ai_model(ds)
    
    orig_predict_proba = art.model.predict_proba
    
    def mock_proba(X):
        p = np.zeros((len(X), 3))
        p[:, 0] = 0.60
        p[:, 1] = 0.30
        p[:, 2] = 0.10
        return p
        
    art.model.predict_proba = mock_proba
    
    try:
        # Very high threshold so trade rate is 0
        config = DecisionConfig(1.0, 1.0)
        expect_val_err(lambda: select_decision_policy(art, ds, [config], min_trade_rate=0.01))
    finally:
        art.model.predict_proba = orig_predict_proba

def test_input_immutability():
    ds = create_mock_dataset()
    art = train_entry_ai_model(ds)
    configs = default_candidate_configs()
    
    orig_X = ds.X_validation.copy(deep=True)
    orig_y = ds.y_validation.copy(deep=True)
    orig_m = ds.metadata_validation.copy(deep=True)
    
    select_decision_policy(art, ds, configs, min_trade_rate=0.01)
    
    pd.testing.assert_frame_equal(orig_X, ds.X_validation)
    pd.testing.assert_series_equal(orig_y, ds.y_validation)
    pd.testing.assert_frame_equal(orig_m, ds.metadata_validation)

def test_policy_selector_tie_breaker():
    ds = create_mock_dataset()
    art = train_entry_ai_model(ds)
    
    c1 = DecisionConfig(0.60, 0.10)
    c2 = DecisionConfig(0.60, 0.20)
    c3 = DecisionConfig(0.70, 0.10)
    c4 = DecisionConfig(0.80, 0.10)
    
    import entry_ai.decision.policy_selector as psel
    orig_f1 = psel.f1_score
    try:
        orig_predict_proba = art.model.predict_proba
        def mock_proba(X):
            p = np.zeros((len(X), 3))
            p[:, 0] = 0.95
            p[:, 1] = 0.05
            return p
        art.model.predict_proba = mock_proba
        
        # Test C: Same F1, Same trade rate, Same direction -> Margin wins
        psel.f1_score = lambda *args, **kwargs: 0.8
        res = select_decision_policy(art, ds, [c1, c2], min_trade_rate=0.01)
        assert res.selected_config == c2
        
        # Test B: Same F1, Same trade rate -> Direction wins
        psel.f1_score = lambda *args, **kwargs: 0.8
        res = select_decision_policy(art, ds, [c2, c3], min_trade_rate=0.01)
        assert res.selected_config == c3
        
        # Test A: Same F1, different trade rate -> Trade rate wins
        # To simulate different trade rate, we can force trade_rate calculation
        # Instead of mocking probabilities per config (which is hard because it's vectorized inside), 
        # we can just use the fact that config thresholds directly affect trade_rate internally.
        # Since p[:, 0] = 0.95 and p[:, 1] = 0.05, ALL configs below 0.95 will have 100% trade rate.
        # Let's mock `f1_score` dynamically based on the config being evaluated.
        # Actually, if we just mock f1_score to be identical, and if one config naturally produces fewer trades,
        # trade rate will drop.
        # Let's set p[:, 0] = 0.85 for half the dataset, and 0.95 for the other half.
        def mock_proba_split(X):
            p = np.zeros((len(X), 3))
            p[:len(X)//2, 0] = 0.85
            p[len(X)//2:, 0] = 0.95
            p[:, 1] = 0.05
            p[:len(X)//2, 2] = 0.10
            p[len(X)//2:, 2] = 0.00
            return p
        art.model.predict_proba = mock_proba_split
        
        psel.f1_score = lambda *args, **kwargs: 0.8 # Same F1
        # c3 (0.70 threshold) -> 100% trades. c4 (0.90 threshold) -> 50% trades.
        # c3 has higher trade rate.
        c_high_tr = DecisionConfig(0.70, 0.10)
        c_low_tr = DecisionConfig(0.90, 0.10)
        res = select_decision_policy(art, ds, [c_high_tr, c_low_tr], min_trade_rate=0.01)
        assert res.selected_config == c_high_tr
        
        # Primary Metric: Higher F1 wins
        # We can dynamically return F1 based on the length of decisions array, or we can just 
        # patch f1_score using a stateful mock.
        f1_returns = [0.9, 0.8]
        def mock_f1(*args, **kwargs):
            return f1_returns.pop(0)
        psel.f1_score = mock_f1
        
        # The first config evaluated gets 0.9, second gets 0.8
        res = select_decision_policy(art, ds, [c1, c2], min_trade_rate=0.01)
        assert res.selected_config == c1 # c1 got 0.9, c2 got 0.8
        
    finally:
        psel.f1_score = orig_f1
        if 'orig_predict_proba' in locals():
            art.model.predict_proba = orig_predict_proba

def test_policy_selector_validation_guards():
    ds = create_mock_dataset()
    art = train_entry_ai_model(ds)
    configs = default_candidate_configs()
    
    expect_val_err(lambda: select_decision_policy("not_model", ds, configs))
    expect_val_err(lambda: select_decision_policy(art, "not_dataset", configs))
    expect_val_err(lambda: select_decision_policy(art, ds, []))
    expect_val_err(lambda: select_decision_policy(art, ds, [configs[0], "invalid"]))
    
    expect_val_err(lambda: select_decision_policy(art, ds, configs, min_trade_rate=-0.1))
    expect_val_err(lambda: select_decision_policy(art, ds, configs, min_trade_rate=1.1))
    expect_val_err(lambda: select_decision_policy(art, ds, configs, min_trade_rate=float("nan")))
    
    # Model Artifact Mismatches
    import dataclasses
    art_bad = dataclasses.replace(art, class_names=["WRONG"])
    expect_val_err(lambda: select_decision_policy(art_bad, ds, configs))
    
    # Feature mismatches
    ds_feat = create_mock_dataset()
    X_val_bad = ds_feat.X_validation.copy()
    X_val_bad.columns = ['wrong', 'names']
    ds_feat = PreprocessedDataset(ds_feat.X_train, ds_feat.y_train, ds_feat.metadata_train, X_val_bad, ds_feat.y_validation, ds_feat.metadata_validation, ds_feat.X_test, ds_feat.y_test, ds_feat.metadata_test, {})
    expect_val_err(lambda: select_decision_policy(art, ds_feat, configs))
    
    ds_feat2 = create_mock_dataset()
    X_val_bad2 = ds_feat2.X_validation.copy()
    X_val_bad2.iloc[0, 0] = np.nan
    ds_feat2 = PreprocessedDataset(ds_feat2.X_train, ds_feat2.y_train, ds_feat2.metadata_train, X_val_bad2, ds_feat2.y_validation, ds_feat2.metadata_validation, ds_feat2.X_test, ds_feat2.y_test, ds_feat2.metadata_test, {})
    expect_val_err(lambda: select_decision_policy(art, ds_feat2, configs))
    
    # Index mismatches
    ds_idx = create_mock_dataset()
    X_val_idx = ds_idx.X_validation.copy()
    X_val_idx.index = X_val_idx.index + 999
    ds_idx = PreprocessedDataset(ds_idx.X_train, ds_idx.y_train, ds_idx.metadata_train, X_val_idx, ds_idx.y_validation, ds_idx.metadata_validation, ds_idx.X_test, ds_idx.y_test, ds_idx.metadata_test, {})
    expect_val_err(lambda: select_decision_policy(art, ds_idx, configs))
    
    # Label mismatches
    ds_lab = create_mock_dataset()
    y_val_bad = ds_lab.y_validation.copy().astype(object)
    y_val_bad.iloc[0] = "INVALID"
    ds_lab = PreprocessedDataset(ds_lab.X_train, ds_lab.y_train, ds_lab.metadata_train, ds_lab.X_validation, y_val_bad, ds_lab.metadata_validation, ds_lab.X_test, ds_lab.y_test, ds_lab.metadata_test, {})
    expect_val_err(lambda: select_decision_policy(art, ds_lab, configs))

def test_policy_selector_probability_validation():
    ds = create_mock_dataset()
    art = train_entry_ai_model(ds)
    configs = default_candidate_configs()
    orig_proba = art.model.predict_proba
    
    def run_prob(mock_fn):
        art.model.predict_proba = mock_fn
        try:
            expect_val_err(lambda: select_decision_policy(art, ds, configs))
        finally:
            art.model.predict_proba = orig_proba
            
    run_prob(lambda X: np.zeros((len(X), 2))) # Wrong shape
    run_prob(lambda X: np.full((len(X), 3), np.nan)) # NaN
    run_prob(lambda X: np.full((len(X), 3), np.inf)) # Inf
    run_prob(lambda X: np.full((len(X), 3), -0.1)) # Out of bounds
    run_prob(lambda X: np.full((len(X), 3), 1.1)) # Out of bounds
    run_prob(lambda X: np.full((len(X), 3), 0.5)) # Not sum to 1
    run_prob(lambda X: np.tile(np.array([0.60, 0.30, 0.1001]), (len(X), 1))) # Near valid, fails atol
    run_prob(lambda X: np.tile(np.array([0.60, 0.30, 0.100005]), (len(X), 1))) # Difference exceeds atol=1e-6; rtol=0 prevents relative tolerance

def test_default_candidate_grid():
    configs = default_candidate_configs()
    assert len(configs) == 63
    assert len(set(configs)) == 63
    assert configs[0] == DecisionConfig(0.50, 0.00)
    assert configs[-1] == DecisionConfig(0.90, 0.30)

def test_policy_selector_determinism():
    ds = create_mock_dataset()
    art = train_entry_ai_model(ds)
    configs = default_candidate_configs()

    r1 = select_decision_policy(art, ds, configs)
    r2 = select_decision_policy(art, ds, configs)

    assert r1 == r2

def test_predict_proba_called_exactly_once():
    ds = create_mock_dataset()
    art = train_entry_ai_model(ds)
    configs = default_candidate_configs()
    
    orig_proba = art.model.predict_proba
    call_count = 0
    
    def mock_proba(X):
        nonlocal call_count
        call_count += 1
        return orig_proba(X)
        
    art.model.predict_proba = mock_proba
    try:
        select_decision_policy(art, ds, configs)
        assert call_count == 1, f"predict_proba called {call_count} times, expected 1"
    finally:
        art.model.predict_proba = orig_proba

if __name__ == "__main__":
    test_decision_policy_rules()
    test_decision_config_type_validation()
    test_probability_validation()
    test_config_validation()
    test_policy_selector_leakage()
    test_model_immutability()
    test_always_no_trade_rejected()
    test_input_immutability()
    test_policy_selector_tie_breaker()
    test_policy_selector_validation_guards()
    test_policy_selector_probability_validation()
    test_default_candidate_grid()
    test_policy_selector_determinism()
    test_predict_proba_called_exactly_once()
    print("Decision Policy Validation PASSED.")
