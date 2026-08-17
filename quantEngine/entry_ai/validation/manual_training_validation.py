import pandas as pd
import numpy as np
import tempfile
import os
import shutil
import json
from datetime import datetime, timedelta
from entry_ai.labeling.label_config import CALL, PUT, NO_TRADE
from entry_ai.preprocessing.training_preprocessor import PreprocessedDataset
from entry_ai.training import train_entry_ai_model, save_model_artifact, load_model_artifact
from entry_ai.training.model_artifact import make_json_serializable

print("Running Model Training Validation...")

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
        "validation_end_timestamp": pd.Timestamp("2025-01-01 10:24:00"),
        "nested": {
            "some_value": np.int64(10)
        }
    }
    
    return PreprocessedDataset(X_train, y_train, m_train, X_val, y_val, m_val, X_test, y_test, m_test, summary=summary)

def expect_error(ds_mod, msg):
    try:
        train_entry_ai_model(ds_mod)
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

def test_valid_training():
    ds = create_mock_preprocessed()
    art = train_entry_ai_model(ds)
    assert art.model.__class__.__name__ == 'XGBClassifier'
    assert art.model.get_params()['objective'] == 'multi:softprob'
    assert art.model.n_classes_ == 3
    assert art.class_names == [CALL, PUT, NO_TRADE]
    assert art.class_to_index == {CALL: 0, PUT: 1, NO_TRADE: 2}
    assert art.index_to_class == {0: CALL, 1: PUT, 2: NO_TRADE}
    assert art.feature_names == ['f2', 'f1']
    assert 'feature_count' in art.training_summary
    assert art.training_summary['training_rows'] == 70
    assert art.training_summary['validation_used_for_fit'] is False
    assert art.training_summary['test_used_for_fit'] is False

    probas = art.model.predict_proba(ds.X_train)
    assert probas.shape[1] == 3
    assert np.allclose(probas.sum(axis=1), 1.0, atol=1e-12)

def test_input_validation():
    expect_error(mod_dataset('X_train', None), "Empty X_train")
    expect_error(mod_dataset('y_train', None), "Empty y_train")
    
    try: train_entry_ai_model(None); assert False
    except ValueError: pass

    ds_zero_feat = create_mock_preprocessed()
    ds_zero_feat = PreprocessedDataset(
        ds_zero_feat.X_train.iloc[:, 0:0], ds_zero_feat.y_train, ds_zero_feat.metadata_train,
        ds_zero_feat.X_validation, ds_zero_feat.y_validation, ds_zero_feat.metadata_validation,
        ds_zero_feat.X_test, ds_zero_feat.y_test, ds_zero_feat.metadata_test, {}
    )
    expect_error(ds_zero_feat, "Zero feature columns")

    ds10 = create_mock_preprocessed()
    ds10 = PreprocessedDataset(ds10.X_train.iloc[:-1], ds10.y_train, ds10.metadata_train, ds10.X_validation, ds10.y_validation, ds10.metadata_validation, ds10.X_test, ds10.y_test, ds10.metadata_test, {})
    expect_error(ds10, "X/y length mismatch")

    ds11 = create_mock_preprocessed()
    new_y = ds11.y_train.copy()
    new_y.index = new_y.index + 999
    ds11 = PreprocessedDataset(ds11.X_train, new_y, ds11.metadata_train, ds11.X_validation, ds11.y_validation, ds11.metadata_validation, ds11.X_test, ds11.y_test, ds11.metadata_test, {})
    expect_error(ds11, "X/y index mismatch")

    expect_error(mod_dataset('X_train', 'f2', np.nan), "NaN feature")
    expect_error(mod_dataset('X_train', 'f2', np.inf), "Inf feature")
    expect_error(mod_dataset('X_train', 'f2', "string"), "Non-numeric feature")

    ds18 = create_mock_preprocessed()
    X_dup = ds18.X_train.copy()
    X_dup['f2_dup'] = X_dup['f2']
    X_dup.columns = ['f2', 'f1', 'f2']
    ds18 = PreprocessedDataset(X_dup, ds18.y_train, ds18.metadata_train, ds18.X_validation, ds18.y_validation, ds18.metadata_validation, ds18.X_test, ds18.y_test, ds18.metadata_test, {})
    expect_error(ds18, "Duplicate feature names")
    
    # Input immutability
    ds = create_mock_preprocessed()
    orig_X = ds.X_train.copy(deep=True)
    orig_y = ds.y_train.copy(deep=True)
    orig_m = ds.metadata_train.copy(deep=True)
    train_entry_ai_model(ds)
    pd.testing.assert_frame_equal(orig_X, ds.X_train)
    pd.testing.assert_series_equal(orig_y, ds.y_train)
    pd.testing.assert_frame_equal(orig_m, ds.metadata_train)

def test_label_validation():
    expect_error(mod_dataset('y_train', 'label', 99), "Invalid label")
    expect_error(mod_dataset('y_train', 'label', np.nan), "NaN label")
    
    # Missing classes
    ds_missing = create_mock_preprocessed()
    y_no_call = ds_missing.y_train.copy()
    y_no_call[:] = PUT
    expect_error(PreprocessedDataset(ds_missing.X_train, y_no_call, ds_missing.metadata_train, ds_missing.X_validation, ds_missing.y_validation, ds_missing.metadata_validation, ds_missing.X_test, ds_missing.y_test, ds_missing.metadata_test, {}), "Missing CALL")

def test_parameter_validation():
    ds = create_mock_preprocessed()
    try: train_entry_ai_model(ds, model_params={"random_state": 999}); assert False
    except ValueError: pass
    try: train_entry_ai_model(ds, model_params={"n_jobs": 4}); assert False
    except ValueError: pass
    try: train_entry_ai_model(ds, model_params={"objective": "multi:softmax"}); assert False
    except ValueError: pass
    try: train_entry_ai_model(ds, model_params={"num_class": 2}); assert False
    except ValueError: pass
    
    try: train_entry_ai_model(ds, model_params={"device": "cuda"}); assert False
    except ValueError: pass
    try: train_entry_ai_model(ds, model_params={"tree_method": "gpu_hist"}); assert False
    except ValueError: pass
    try: train_entry_ai_model(ds, model_params={"booster": "dart"}); assert False
    except ValueError: pass

    art_params = train_entry_ai_model(ds, model_params={"random_state": 42, "n_jobs": 1, "n_estimators": 50})
    assert art_params.model.get_params()['n_estimators'] == 50

def test_determinism():
    ds = create_mock_preprocessed()
    art1 = train_entry_ai_model(ds)
    art2 = train_entry_ai_model(ds)
    probas1 = art1.model.predict_proba(ds.X_train)
    probas2 = art2.model.predict_proba(ds.X_train)
    np.testing.assert_array_equal(probas1, probas2)

def test_leakage():
    ds = create_mock_preprocessed()
    art = train_entry_ai_model(ds)
    probas = art.model.predict_proba(ds.X_train)
    
    # Radically different X
    X_val_ext = ds.X_validation * 999999
    X_test_ext = ds.X_test * -999999
    
    # Radically different y
    y_val_ext = ds.y_validation.copy()
    y_val_ext[:] = CALL
    y_test_ext = ds.y_test.copy()
    y_test_ext[:] = NO_TRADE
    
    # Radically different metadata
    m_val_ext = ds.metadata_validation.copy()
    m_val_ext['signal_timestamp'] = m_val_ext['signal_timestamp'] + timedelta(days=999)
    m_test_ext = ds.metadata_test.copy()
    m_test_ext['signal_timestamp'] = m_test_ext['signal_timestamp'] + timedelta(days=999)
    
    ds_extreme = PreprocessedDataset(
        ds.X_train, ds.y_train, ds.metadata_train, 
        X_val_ext, y_val_ext, m_val_ext, 
        X_test_ext, y_test_ext, m_test_ext, 
        {}
    )
    art_extreme = train_entry_ai_model(ds_extreme)
    probas_ext = art_extreme.model.predict_proba(ds.X_train)
    np.testing.assert_array_equal(probas, probas_ext)

def test_serialization():
    ds = create_mock_preprocessed()
    art1 = train_entry_ai_model(ds)
    temp_dir = tempfile.mkdtemp()
    try:
        save_model_artifact(art1, temp_dir)
        loaded_art = load_model_artifact(temp_dir)
        
        assert loaded_art.feature_names == art1.feature_names
        assert loaded_art.class_names == art1.class_names
        assert loaded_art.class_to_index == art1.class_to_index
        assert loaded_art.index_to_class == art1.index_to_class
        assert loaded_art.training_summary == make_json_serializable(art1.training_summary)
        assert loaded_art.model.n_classes_ == art1.model.n_classes_
        assert loaded_art.model.n_features_in_ == art1.model.n_features_in_
        
        probas_loaded = loaded_art.model.predict_proba(ds.X_train)
        probas = art1.model.predict_proba(ds.X_train)
        np.testing.assert_allclose(probas, probas_loaded, rtol=0, atol=1e-12)
    finally:
        shutil.rmtree(temp_dir)

def test_corrupted_artifact():
    ds = create_mock_preprocessed()
    art1 = train_entry_ai_model(ds)
    temp_dir = tempfile.mkdtemp()
    try:
        meta_path = os.path.join(temp_dir, "metadata.json")
        model_path = os.path.join(temp_dir, "xgboost_model.json")
        save_model_artifact(art1, temp_dir)
        
        os.rename(meta_path, meta_path + ".bak")
        try: load_model_artifact(temp_dir); assert False
        except FileNotFoundError: pass
        os.rename(meta_path + ".bak", meta_path)
        
        os.rename(model_path, model_path + ".bak")
        try: load_model_artifact(temp_dir); assert False
        except FileNotFoundError: pass
        os.rename(model_path + ".bak", model_path)
        
        with open(meta_path, 'w') as f: f.write("{invalid_json}")
        try: load_model_artifact(temp_dir); assert False
        except ValueError: pass
            
        def test_corrupt(key, val, expect_err=ValueError):
            save_model_artifact(art1, temp_dir)
            with open(meta_path, 'r') as f: md = json.load(f)
            if val is None: del md[key]
            else: md[key] = val
            with open(meta_path, 'w') as f: json.dump(md, f)
            try: load_model_artifact(temp_dir); assert False, f"Failed to reject corrupt {key}"
            except expect_err: pass
            
        test_corrupt('feature_names', None)
        
        # Corrupted feature_names containing non-string value
        save_model_artifact(art1, temp_dir)
        with open(meta_path, "r", encoding="utf-8") as f:
            md = json.load(f)
        md["feature_names"] = ["f2", 123]
        with open(meta_path, "w", encoding="utf-8") as f:
            json.dump(md, f)
        try:
            load_model_artifact(temp_dir)
            assert False, "Failed to reject non-string feature_names"
        except ValueError:
            pass
        save_model_artifact(art1, temp_dir)
        
        test_corrupt('class_to_index', {'CALL': 99})
        test_corrupt('index_to_class', {'99': 'CALL'})
        test_corrupt('class_names', ['A', 'B', 'C'])
        test_corrupt('training_summary', None)
        
        # loaded model feature contract verified
        save_model_artifact(art1, temp_dir)
        with open(meta_path, 'r') as f: md = json.load(f)
        md['feature_names'] = ['f1', 'f2'] # swapped order
        with open(meta_path, 'w') as f: json.dump(md, f)
        try: load_model_artifact(temp_dir); assert False
        except ValueError: pass

    finally:
        shutil.rmtree(temp_dir)

if __name__ == "__main__":
    test_valid_training()
    test_input_validation()
    test_label_validation()
    test_parameter_validation()
    test_determinism()
    test_leakage()
    test_serialization()
    test_corrupted_artifact()
    print("Model Training Validation PASSED.")
