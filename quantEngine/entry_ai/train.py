import os
import sys
import json
import uuid
import pandas as pd
from datetime import datetime

# Adjust path if executed from root
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from db.connection import get_engine
from entry_ai.config.training_config import TrainingConfig
from entry_ai.session_utils import assign_session_id
from entry_ai.features.feature_generator import generate_features
from entry_ai.features.feature_config import FEATURE_NAMES
from entry_ai.labeling.label_generator import generate_entry_labels
from entry_ai.dataset.dataset_builder import build_entry_ai_dataset
from entry_ai.splitting.chronological_split import split_entry_ai_dataset
from entry_ai.preprocessing.training_preprocessor import preprocess_entry_ai_dataset
from entry_ai.training.model_trainer import train_entry_ai_model
from entry_ai.training.model_artifact import save_model_artifact, make_json_serializable
from entry_ai.decision.policy_selector import select_decision_policy, default_candidate_configs
from entry_ai.evaluation.test_evaluation import evaluate_test_set
from entry_ai.labeling.label_config import CALL, PUT, NO_TRADE

def load_historical_data(symbol: str) -> pd.DataFrame:
    from db.connection import health_check
    if not health_check():
        raise RuntimeError(
            "FATAL: Unable to connect to the database. "
            "Please ensure the PostgreSQL service is running and credentials in .env are correct."
        )
        
    engine = get_engine()
    query = """
    SELECT * FROM raw_underlying_candles 
    WHERE symbol = %(symbol)s 
    ORDER BY timestamp ASC, id ASC
    """
    df = pd.read_sql(query, engine, params={'symbol': symbol})
    if df.empty:
        raise ValueError(f"No data found in raw_underlying_candles for symbol: {symbol}")
    return df

def run_pipeline(config: TrainingConfig):
    run_id = str(uuid.uuid4())
    run_timestamp = datetime.now()
    
    print("========================================")
    print("ENTRY AI TRAINING PIPELINE")
    print("========================================")
    
    print("\nLoading historical data...")
    df_raw = load_historical_data(config.symbol)
    print(f"Rows loaded: {len(df_raw)}")
    
    from entry_ai.data.training_data_filter import filter_training_data
    df_eligible, report = filter_training_data(
        df_raw,
        include_muhurat=config.include_muhurat,
        session_start=config.session_start,
        session_end=config.session_end,
        session_timezone=config.session_timezone
    )
    
    print("\n--- Data Eligibility Report ---")
    print(f"Raw rows: {report.raw_rows}")
    print(f"Eligible rows: {report.eligible_rows}")
    print(f"Excluded rows: {report.excluded_rows}")
    print(f"\nOutside session: {report.excluded_outside_session}")
    print(f"Muhurat: {report.excluded_muhurat}")
    print(f"Invalid OHLC: {report.excluded_invalid_ohlc}")
    print(f"Duplicate timestamps: {report.excluded_duplicates}")
    print(f"\nTrading days: {report.trading_days}")
    print(f"Missing intervals: {report.missing_interval_count}")
    print("-------------------------------")
    
    print("\nAssigning session IDs...")
    sessions = assign_session_id(df_eligible)
    
    if not sessions.index.equals(df_eligible.index):
        raise RuntimeError("Session ID index does not match eligible training data index")
    
    print("\nGenerating features...")
    df_features = generate_features(df_eligible, sessions)
    
    if not df_features.index.equals(df_eligible.index):
        raise RuntimeError("Feature generation changed the training data index")
    if not df_features.index.equals(sessions.index):
        raise RuntimeError("Feature dataframe and session IDs are misaligned")
        
    print(f"Features: {len(FEATURE_NAMES)}")
    
    print("\nGenerating labels...")
    # Assume 'realized_volatility_10' is available from features
    volatility = df_features['realized_volatility_10'] if 'realized_volatility_10' in df_features.columns else None
    df_labels = generate_entry_labels(
        df_features, # Using df_features since generate_features preserves original columns
        sessions, 
        volatility_series=volatility, 
        labeling_method=config.labeling_method
    )
    
    label_counts = df_labels['label_name'].value_counts()
    print(f"CALL: {label_counts.get('CALL', 0)}")
    print(f"PUT: {label_counts.get('PUT', 0)}")
    print(f"NO_TRADE: {label_counts.get('NO_TRADE', 0)}")
    
    print("\nBuilding dataset...")
    df_features['signal_timestamp'] = df_features['timestamp']
    X, y, meta, dataset_stats = build_entry_ai_dataset(df_features, df_labels, FEATURE_NAMES)
    print(f"Rows: {dataset_stats['output_rows']}")
    
    print("\nFinal training label distribution:")
    print(y.value_counts())
    
    print("\nChronological split...")
    split_ds = split_entry_ai_dataset(
        X, y, meta, 
        train_ratio=config.train_ratio,
        validation_ratio=config.validation_ratio,
        test_ratio=config.test_ratio,
        purge_candles=config.purge_candles
    )
    print(f"Train: {split_ds.summary['train_rows']}")
    print(f"Validation: {split_ds.summary['validation_rows']}")
    print(f"Test: {split_ds.summary['test_rows']}")
    
    prep_ds = preprocess_entry_ai_dataset(
        split_ds.X_train, split_ds.y_train, split_ds.metadata_train,
        split_ds.X_validation, split_ds.y_validation, split_ds.metadata_validation,
        split_ds.X_test, split_ds.y_test, split_ds.metadata_test
    )
    print("Completed.")
    
    print("\nTraining XGBoost model...")
    model_artifact = train_entry_ai_model(prep_ds, config.xgboost_params)
    print("Completed.")
    
    print("\nSelecting decision policy from validation set...")
    candidates = default_candidate_configs()
    policy_result = select_decision_policy(
        model_artifact, 
        prep_ds, 
        candidates, 
        min_trade_rate=config.min_trade_rate
    )
    print("Selected:")
    print(f"minimum_direction_probability: {policy_result.selected_config.minimum_direction_probability}")
    print(f"minimum_probability_margin: {policy_result.selected_config.minimum_probability_margin}")
    
    print("\nFinal test evaluation...")
    test_result = evaluate_test_set(model_artifact, prep_ds, policy_result.selected_config)
    print(f"Test rows: {test_result.test_row_count}")
    print(f"Trade rate: {test_result.trade_rate:.4f}")
    print(f"Accuracy: {test_result.accuracy:.4f}")
    print(f"Macro F1: {test_result.macro_f1:.4f}")
    print(f"Directional Accuracy: {test_result.directional_accuracy:.4f}")
    
    # Save artifacts
    run_dir = os.path.join(config.output_dir, run_id)
    os.makedirs(run_dir, exist_ok=True)
    
    model_dir = os.path.join(run_dir, "model")
    save_model_artifact(model_artifact, model_dir)
    
    manifest = {
        "run_id": run_id,
        "timestamp": run_timestamp.isoformat(),
        "instrument": config.symbol,
        "data_source": "raw_underlying_candles",
        "raw_row_count": len(df_raw),
        "eligible_row_count": report.eligible_rows,
        "eligibility_report": {
            "excluded_rows": report.excluded_rows,
            "excluded_outside_session": report.excluded_outside_session,
            "excluded_muhurat": report.excluded_muhurat,
            "excluded_invalid_ohlc": report.excluded_invalid_ohlc,
            "excluded_duplicates": report.excluded_duplicates,
            "trading_days": report.trading_days,
            "eligible_trading_days": report.eligible_trading_days,
            "missing_interval_count": report.missing_interval_count
        },
        "eligibility_configuration": {
            "session_timezone": config.session_timezone,
            "session_start": config.session_start,
            "session_end": config.session_end,
            "include_muhurat": config.include_muhurat
        },
        "train_row_count": split_ds.summary['train_rows'],
        "validation_row_count": split_ds.summary['validation_rows'],
        "test_row_count": split_ds.summary['test_rows'],
        "feature_count": len(FEATURE_NAMES),
        "feature_names": FEATURE_NAMES,
        "label_configuration": config.labeling_method,
        "model_configuration": config.xgboost_params,
        "selected_policy": {
            "minimum_direction_probability": policy_result.selected_config.minimum_direction_probability,
            "minimum_probability_margin": policy_result.selected_config.minimum_probability_margin
        },
        "validation_policy_metrics": {
            "trade_rate": policy_result.validation_metrics.get("trade_rate"),
            "macro_f1": policy_result.validation_metrics.get("macro_f1")
        },
        "final_test_metrics": {
            "trade_rate": test_result.trade_rate,
            "accuracy": test_result.accuracy,
            "macro_f1": test_result.macro_f1,
            "precision": test_result.precision,
            "recall": test_result.recall,
            "directional_accuracy": test_result.directional_accuracy,
            "confusion_matrix": test_result.confusion_matrix,
            "call_precision": test_result.call_precision,
            "call_recall": test_result.call_recall,
            "put_precision": test_result.put_precision,
            "put_recall": test_result.put_recall,
            "no_trade_precision": test_result.no_trade_precision,
            "no_trade_recall": test_result.no_trade_recall
        }
    }
    
    manifest_path = os.path.join(run_dir, "manifest.json")
    with open(manifest_path, 'w') as f:
        json.dump(make_json_serializable(manifest), f, indent=4)
        
    print("\nArtifacts saved:")
    print(run_dir)
    print("\n========================================")
    print("TRAINING COMPLETE")
    print("========================================")

if __name__ == "__main__":
    config = TrainingConfig()
    try:
        run_pipeline(config)
    except Exception as e:
        print(f"\n[FATAL ERROR] {e}")
        sys.exit(1)
