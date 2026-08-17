import pandas as pd
import numpy as np
from datetime import datetime, timedelta

from sklearn.metrics import accuracy_score, log_loss, precision_recall_fscore_support, confusion_matrix

from entry_ai.labeling.label_config import CALL, PUT, NO_TRADE
from entry_ai.preprocessing.training_preprocessor import PreprocessedDataset
from entry_ai.training import train_entry_ai_model
from entry_ai.evaluation import evaluate_entry_ai_model

print("Running Model Evaluation Validation...")

def create_mock_preprocessed(n: int = 100) -> PreprocessedDataset:
    base_time = datetime(2025, 1, 1, 9, 0)
    ts = [base_time + timedelta(minutes=i) for i in range(n)]
    rng = np.random.default_rng(42)

    X_train = pd.DataFrame({'f2': rng.random(70), 'f1': rng.random(70) * 2})
    y_train = pd.Series([CALL, PUT, NO_TRADE, CALL] * 17 + [CALL, PUT], name='label')
    m_train = pd.DataFrame({'signal_timestamp': ts[:70]})
    X_train.index = np.arange(70)
    y_train.index = np.arange(70)
    m_train.index = np.arange(70)
    
    X_val = pd.DataFrame({'f2': rng.random(15), 'f1': rng.random(15) * 2})
    y_val = pd.Series([PUT, NO_TRADE, CALL] * 5, name='label')
    m_val = pd.DataFrame({'signal_timestamp': ts[70:85]})
    X_val.index = np.arange(70, 85)
    y_val.index = np.arange(70, 85)
    m_val.index = np.arange(70, 85)
    
    X_test = pd.DataFrame({'f2': rng.random(15), 'f1': rng.random(15) * 2})
    y_test = pd.Series([NO_TRADE, CALL, PUT] * 5, name='label')
    m_test = pd.DataFrame({'signal_timestamp': ts[85:100]})
    X_test.index = np.arange(85, 100)
    y_test.index = np.arange(85, 100)
    m_test.index = np.arange(85, 100)
    
    summary = {
        "feature_count": 2,
        "train_start_timestamp": pd.Timestamp("2025-01-01 09:00:00"),
        "train_end_timestamp": pd.Timestamp("2025-01-01 10:09:00"),
        "validation_start_timestamp": pd.Timestamp("2025-01-01 10:10:00"),
        "validation_end_timestamp": pd.Timestamp("2025-01-01 10:24:00")
    }
    
    return PreprocessedDataset(X_train, y_train, m_train, X_val, y_val, m_val, X_test, y_test, m_test, summary=summary)

def expect_error(art, ds_mod, msg):
    try:
        evaluate_entry_ai_model(art, ds_mod)
        assert False, f"Failed to reject: {msg}"
    except ValueError:
        pass

def mod_dataset(part, col, val=None):
    new_ds = create_mock_preprocessed()
    df = getattr(new_ds, part).copy()
    if val is not None: df[col] = val
    elif col is not None: df = df.drop(columns=[col])
    else: df = df.iloc[0:0]
    kwargs = {k: getattr(new_ds, k) for k in new_ds.__dataclass_fields__}
    kwargs[part] = df
    return PreprocessedDataset(**kwargs)

class HostileDataset:
    def __init__(self, ds):
        self._ds = ds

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

def test_valid_evaluation():
    ds = create_mock_preprocessed()
    art = train_entry_ai_model(ds)
    
    orig_X_val = ds.X_validation.copy(deep=True)
    orig_y_val = ds.y_validation.copy(deep=True)
    orig_meta_val = ds.metadata_validation.copy(deep=True)
    
    report = evaluate_entry_ai_model(art, ds)
    
    pd.testing.assert_frame_equal(orig_X_val, ds.X_validation)
    pd.testing.assert_series_equal(orig_y_val, ds.y_validation)
    pd.testing.assert_frame_equal(orig_meta_val, ds.metadata_validation)
    
    assert report.model_type == 'XGBClassifier'
    assert report.validation_rows == 15
    assert report.feature_names == ['f2', 'f1']
    assert report.class_names == [CALL, PUT, NO_TRADE]
    
    # Independent metric parity calculations
    y_pred = art.model.predict(ds.X_validation)
    y_proba = art.model.predict_proba(ds.X_validation)
    c2i = {CALL: 0, PUT: 1, NO_TRADE: 2}
    y_true = ds.y_validation.map(c2i).values
    
    expected_acc = accuracy_score(y_true, y_pred)
    expected_loss = log_loss(y_true, y_proba, labels=[0, 1, 2])
    mac_p, mac_r, mac_f, _ = precision_recall_fscore_support(y_true, y_pred, average='macro', labels=[0, 1, 2], zero_division=0)
    wei_p, wei_r, wei_f, _ = precision_recall_fscore_support(y_true, y_pred, average='weighted', labels=[0, 1, 2], zero_division=0)
    cm = confusion_matrix(y_true, y_pred, labels=[0, 1, 2]).tolist()
    
    assert np.isclose(report.accuracy, expected_acc)
    assert np.isclose(report.log_loss, expected_loss)
    assert np.isclose(report.macro_precision, mac_p)
    assert np.isclose(report.macro_recall, mac_r)
    assert np.isclose(report.macro_f1, mac_f)
    assert np.isclose(report.weighted_precision, wei_p)
    assert np.isclose(report.weighted_recall, wei_r)
    assert np.isclose(report.weighted_f1, wei_f)
    assert report.confusion_matrix == cm
    
    assert set(report.per_class_metrics.keys()) == {str(CALL), str(PUT), str(NO_TRADE)}
    assert len(report.confusion_matrix) == 3
    assert len(report.confusion_matrix[0]) == 3
    
    assert set(report.actual_class_distribution.keys()) == {str(CALL), str(PUT), str(NO_TRADE)}
    assert set(report.predicted_class_distribution.keys()) == {str(CALL), str(PUT), str(NO_TRADE)}
    assert sum(report.actual_class_distribution.values()) == 15
    assert sum(report.predicted_class_distribution.values()) == 15
    
    assert set(report.probability_summary.keys()) == {str(CALL), str(PUT), str(NO_TRADE)}
    for cls_name, p_sum in report.probability_summary.items():
        assert "mean" in p_sum and "min" in p_sum and "max" in p_sum and "count" in p_sum
    
    assert report.validation_used_for_evaluation is True
    assert report.training_used_for_evaluation is False
    assert report.test_used_for_evaluation is False
    
    assert report.validation_start_timestamp == ds.metadata_validation['signal_timestamp'].iloc[0]
    
def test_input_validation():
    ds = create_mock_preprocessed()
    art = train_entry_ai_model(ds)
    
    expect_error(art, mod_dataset('X_validation', None), "Empty X_val")
    expect_error(art, mod_dataset('y_validation', None), "Empty y_val")
    
    ds_zero_feat = create_mock_preprocessed()
    ds_zero_feat = PreprocessedDataset(
        ds_zero_feat.X_train, ds_zero_feat.y_train, ds_zero_feat.metadata_train,
        ds_zero_feat.X_validation.iloc[:, 0:0], ds_zero_feat.y_validation, ds_zero_feat.metadata_validation,
        ds_zero_feat.X_test, ds_zero_feat.y_test, ds_zero_feat.metadata_test, {}
    )
    expect_error(art, ds_zero_feat, "Zero feature columns")
    
    ds_len = create_mock_preprocessed()
    ds_len = PreprocessedDataset(
        ds_len.X_train, ds_len.y_train, ds_len.metadata_train,
        ds_len.X_validation.iloc[:-1], ds_len.y_validation, ds_len.metadata_validation,
        ds_len.X_test, ds_len.y_test, ds_len.metadata_test, {}
    )
    expect_error(art, ds_len, "X/y length mismatch")

    # X/y index mismatch
    ds_idx_mismatch = create_mock_preprocessed()
    new_y = ds_idx_mismatch.y_validation.copy()
    new_y.index = new_y.index + 999
    ds_idx_mismatch = PreprocessedDataset(ds_idx_mismatch.X_train, ds_idx_mismatch.y_train, ds_idx_mismatch.metadata_train, ds_idx_mismatch.X_validation, new_y, ds_idx_mismatch.metadata_validation, ds_idx_mismatch.X_test, ds_idx_mismatch.y_test, ds_idx_mismatch.metadata_test, {})
    expect_error(art, ds_idx_mismatch, "X/y index mismatch")
    
    # X/metadata index mismatch
    ds_idx_mismatch2 = create_mock_preprocessed()
    new_meta = ds_idx_mismatch2.metadata_validation.copy()
    new_meta.index = new_meta.index + 999
    ds_idx_mismatch2 = PreprocessedDataset(ds_idx_mismatch2.X_train, ds_idx_mismatch2.y_train, ds_idx_mismatch2.metadata_train, ds_idx_mismatch2.X_validation, ds_idx_mismatch2.y_validation, new_meta, ds_idx_mismatch2.X_test, ds_idx_mismatch2.y_test, ds_idx_mismatch2.metadata_test, {})
    expect_error(art, ds_idx_mismatch2, "X/metadata index mismatch")

    expect_error(art, mod_dataset('X_validation', 'f2', np.nan), "NaN feature")
    expect_error(art, mod_dataset('X_validation', 'f2', np.inf), "Inf feature")
    expect_error(art, mod_dataset('X_validation', 'f2', "string"), "Non-numeric feature")
    
    expect_error(art, mod_dataset('y_validation', 'label', 99), "Invalid label")
    expect_error(art, mod_dataset('y_validation', 'label', np.nan), "NaN label")

    # duplicate feature
    ds_dup = create_mock_preprocessed()
    X_dup = ds_dup.X_validation.copy()
    X_dup['f2_dup'] = X_dup['f2']
    X_dup.columns = ['f2', 'f1', 'f2']
    ds_dup = PreprocessedDataset(ds_dup.X_train, ds_dup.y_train, ds_dup.metadata_train, X_dup, ds_dup.y_validation, ds_dup.metadata_validation, ds_dup.X_test, ds_dup.y_test, ds_dup.metadata_test, {})
    expect_error(art, ds_dup, "Duplicate validation feature names")
    
    # Validation feature order mismatch
    ds_ord = create_mock_preprocessed()
    X_ord = ds_ord.X_validation[['f1', 'f2']]
    ds_ord = PreprocessedDataset(ds_ord.X_train, ds_ord.y_train, ds_ord.metadata_train, X_ord, ds_ord.y_validation, ds_ord.metadata_validation, ds_ord.X_test, ds_ord.y_test, ds_ord.metadata_test, {})
    expect_error(art, ds_ord, "Validation feature order mismatch")
    
    # Missing timestamp
    ds_notm = create_mock_preprocessed()
    ds_notm = PreprocessedDataset(ds_notm.X_train, ds_notm.y_train, ds_notm.metadata_train, ds_notm.X_validation, ds_notm.y_validation, ds_notm.metadata_validation.drop(columns=['signal_timestamp']), ds_notm.X_test, ds_notm.y_test, ds_notm.metadata_test, {})
    expect_error(art, ds_notm, "Missing signal_timestamp")
    
    # NaN timestamp
    expect_error(art, mod_dataset('metadata_validation', 'signal_timestamp', pd.NaT), "NaN timestamp")
    
    # Non-datetime timestamp
    expect_error(art, mod_dataset('metadata_validation', 'signal_timestamp', "string"), "Invalid timestamp dtype")

    # Duplicate timestamp
    ds_dup_ts = create_mock_preprocessed()
    meta_dup = ds_dup_ts.metadata_validation.copy()
    meta_dup.iloc[1, meta_dup.columns.get_loc('signal_timestamp')] = meta_dup.iloc[0]['signal_timestamp']
    ds_dup_ts = PreprocessedDataset(ds_dup_ts.X_train, ds_dup_ts.y_train, ds_dup_ts.metadata_train, ds_dup_ts.X_validation, ds_dup_ts.y_validation, meta_dup, ds_dup_ts.X_test, ds_dup_ts.y_test, ds_dup_ts.metadata_test, {})
    expect_error(art, ds_dup_ts, "Duplicate timestamps")
    
    # Non-monotonic timestamp
    ds_mono_ts = create_mock_preprocessed()
    meta_mono = ds_mono_ts.metadata_validation.copy()
    ts0 = meta_mono.iloc[0]['signal_timestamp']
    ts1 = meta_mono.iloc[1]['signal_timestamp']
    meta_mono.iloc[0, meta_mono.columns.get_loc('signal_timestamp')] = ts1
    meta_mono.iloc[1, meta_mono.columns.get_loc('signal_timestamp')] = ts0
    ds_mono_ts = PreprocessedDataset(ds_mono_ts.X_train, ds_mono_ts.y_train, ds_mono_ts.metadata_train, ds_mono_ts.X_validation, ds_mono_ts.y_validation, meta_mono, ds_mono_ts.X_test, ds_mono_ts.y_test, ds_mono_ts.metadata_test, {})
    expect_error(art, ds_mono_ts, "Non-monotonic timestamps")
    
    # Invalid model.classes_
    from unittest.mock import patch, PropertyMock
    ds_val = create_mock_preprocessed()
    art_val = train_entry_ai_model(ds_val)
    with patch('xgboost.XGBClassifier.classes_', new_callable=PropertyMock) as mock_classes:
        mock_classes.return_value = np.array([1, 0, 2])
        expect_error(art_val, ds_val, "Invalid model.classes_")

def test_determinism():
    ds = create_mock_preprocessed()
    art = train_entry_ai_model(ds)
    
    r1 = evaluate_entry_ai_model(art, ds)
    r2 = evaluate_entry_ai_model(art, ds)
    
    assert r1 == r2

def test_leakage():
    ds = create_mock_preprocessed()
    art = train_entry_ai_model(ds)
    r1 = evaluate_entry_ai_model(art, ds)
    
    h_ds = HostileDataset(ds)
    
    import entry_ai.evaluation.model_evaluator as ev
    orig_isinstance = isinstance
    def fake_isinstance(obj, cls):
        if cls == PreprocessedDataset and obj.__class__.__name__ == 'HostileDataset': return True
        return orig_isinstance(obj, cls)
    
    ev.isinstance = fake_isinstance
    try:
        r_hostile = evaluate_entry_ai_model(art, h_ds) # type: ignore
        assert r1 == r_hostile
    finally:
        ev.isinstance = orig_isinstance

def test_model_immutability():
    ds = create_mock_preprocessed()
    art = train_entry_ai_model(ds)
    
    fit_called = False
    orig_fit = art.model.fit
    
    def hostile_fit(*args, **kwargs):
        nonlocal fit_called
        fit_called = True
        raise RuntimeError("Model was refit!")
        
    art.model.fit = hostile_fit
    try:
        evaluate_entry_ai_model(art, ds)
    finally:
        art.model.fit = orig_fit
        
    assert not fit_called, "fit was called"

def test_probability_validation():
    ds = create_mock_preprocessed()
    art = train_entry_ai_model(ds)
    
    orig_predict_proba = art.model.predict_proba
    
    def run_prob_test(mock_proba, msg):
        art.model.predict_proba = mock_proba
        try:
            expect_error(art, ds, msg)
        finally:
            art.model.predict_proba = orig_predict_proba
        
    # 1. Invalid probability shape / wrong number of columns
    run_prob_test(lambda X: np.zeros((len(X), 2)), "predict_proba must return exactly 3 columns")
    
    # 2. Non-finite probability
    def prob_non_finite(X):
        p = np.zeros((len(X), 3))
        p[0, 0] = np.inf
        return p
    run_prob_test(prob_non_finite, "Probabilities contain non-finite values")
    
    # 3. Probability outside [0, 1]
    def prob_outside(X):
        p = np.full((len(X), 3), 1/3)
        p[0, 0] = -0.1
        p[0, 1] = 0.766
        return p
    run_prob_test(prob_outside, "Probabilities out of range [0, 1]")
    
    # 4. Probability rows not summing to 1
    def prob_not_sum(X):
        p = np.full((len(X), 3), 1/3)
        p[0, 0] = 0.5
        return p
    run_prob_test(prob_not_sum, "Probabilities do not sum to 1")

if __name__ == "__main__":
    test_valid_evaluation()
    test_input_validation()
    test_probability_validation()
    test_determinism()
    test_leakage()
    test_model_immutability()
    print("Model Evaluation Validation PASSED.")
