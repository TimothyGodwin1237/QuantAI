import json
import os
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Dict, List

import numpy as np
import pandas as pd
import xgboost as xgb

from entry_ai.labeling.label_config import CALL, PUT, NO_TRADE

@dataclass(frozen=True)
class ModelArtifact:
    model: xgb.XGBClassifier
    feature_names: List[str]
    class_names: List[int]
    class_to_index: Dict[int, int]
    index_to_class: Dict[int, int]
    training_summary: Dict[str, Any]

def make_json_serializable(obj: Any) -> Any:
    """Recursively converts non-serializable objects (like timestamps) to serializable formats."""
    if isinstance(obj, dict):
        return {str(k): make_json_serializable(v) for k, v in obj.items()}

    if isinstance(obj, (list, tuple)):
        return [make_json_serializable(v) for v in obj]

    if isinstance(obj, np.ndarray):
        return make_json_serializable(obj.tolist())

    if isinstance(obj, (pd.Timestamp, datetime)):
        return obj.isoformat()

    if isinstance(obj, np.integer):
        return int(obj)

    if isinstance(obj, np.floating):
        value = float(obj)
        return None if not np.isfinite(value) else value

    if isinstance(obj, (np.bool_, bool)):
        return bool(obj)

    if isinstance(obj, float):
        return None if not np.isfinite(obj) else obj

    if obj is None or isinstance(obj, (str, int)):
        return obj

    raise TypeError(f"Object of type {type(obj).__name__} is not JSON serializable")

def save_model_artifact(artifact: ModelArtifact, path: str):
    """
    Deterministically serializes the XGBoost model separately from the artifact metadata.
    """
    if not isinstance(artifact, ModelArtifact): raise ValueError("Must provide ModelArtifact")
    if not isinstance(artifact.model, xgb.XGBClassifier): raise ValueError("model is not XGBClassifier")
    if not artifact.feature_names or not isinstance(artifact.feature_names, list): raise ValueError("feature_names must be a non-empty list")
    if not all(isinstance(f, str) for f in artifact.feature_names): raise ValueError("feature_names must be strings")
    if len(artifact.feature_names) != len(set(artifact.feature_names)): raise ValueError("feature_names must be unique")
    
    if artifact.class_names != [CALL, PUT, NO_TRADE]: raise ValueError("Invalid class_names")
    if artifact.class_to_index != {CALL: 0, PUT: 1, NO_TRADE: 2}: raise ValueError("Invalid class_to_index")
    if artifact.index_to_class != {0: CALL, 1: PUT, 2: NO_TRADE}: raise ValueError("Invalid index_to_class")
    if not isinstance(artifact.training_summary, dict): raise ValueError("training_summary must be dict")
    
    if hasattr(artifact.model, 'n_features_in_') and artifact.model.n_features_in_ != len(artifact.feature_names):
        raise ValueError("Model feature count does not match feature_names length")
    if hasattr(artifact.model, 'feature_names_in_') and artifact.model.feature_names_in_ is not None:
        if list(artifact.model.feature_names_in_) != artifact.feature_names:
            raise ValueError("Model feature names do not match feature_names list")

    os.makedirs(path, exist_ok=True)
    
    model_path = os.path.join(path, "xgboost_model.json")
    artifact.model.save_model(model_path)
    
    metadata = {
        'feature_names': artifact.feature_names,
        'class_names': artifact.class_names,
        'class_to_index': artifact.class_to_index,
        'index_to_class': artifact.index_to_class,
        'training_summary': artifact.training_summary
    }
    
    # 1. FIX REAL JSON SERIALIZATION OF training_summary
    serializable_metadata = make_json_serializable(metadata)
    
    meta_path = os.path.join(path, "metadata.json")
    with open(meta_path, 'w', encoding="utf-8") as f:
        json.dump(
            serializable_metadata,
            f,
            indent=4,
            allow_nan=False
        )

def load_model_artifact(path: str) -> ModelArtifact:
    """
    Safely reconstructs the ModelArtifact.
    """
    meta_path = os.path.join(path, "metadata.json")
    model_path = os.path.join(path, "xgboost_model.json")
    
    if not os.path.exists(meta_path): raise FileNotFoundError("metadata.json missing")
    if not os.path.exists(model_path): raise FileNotFoundError("xgboost_model.json missing")
    
    with open(meta_path, 'r', encoding="utf-8") as f:
        try:
            metadata = json.load(f)
        except json.JSONDecodeError:
            raise ValueError("metadata.json is corrupted")
            
    if 'feature_names' not in metadata or not isinstance(metadata['feature_names'], list): raise ValueError("missing or invalid feature_names")
    if not all(isinstance(f, str) for f in metadata["feature_names"]): raise ValueError("feature_names must contain only strings")
    if len(metadata['feature_names']) != len(set(metadata['feature_names'])): raise ValueError("feature_names not unique")
    if 'class_names' not in metadata: raise ValueError("missing class_names")
    if metadata['class_names'] != [CALL, PUT, NO_TRADE]: raise ValueError("corrupted class_names")
    if 'class_to_index' not in metadata or 'index_to_class' not in metadata: raise ValueError("missing class mappings")
        
    class_to_idx = {int(k): v for k, v in metadata['class_to_index'].items()}
    idx_to_class = {int(k): int(v) for k, v in metadata['index_to_class'].items()}
    
    expected_c2i = {CALL: 0, PUT: 1, NO_TRADE: 2}
    expected_i2c = {0: CALL, 1: PUT, 2: NO_TRADE}
    if class_to_idx != expected_c2i: raise ValueError("corrupted class_to_index mapping")
    if idx_to_class != expected_i2c: raise ValueError("corrupted index_to_class mapping")
    
    if 'training_summary' not in metadata or not isinstance(metadata['training_summary'], dict):
        raise ValueError("missing or invalid training_summary")
        
    model = xgb.XGBClassifier()
    model.load_model(model_path)
    
    if hasattr(model, 'n_features_in_') and model.n_features_in_ != len(metadata['feature_names']):
        raise ValueError("loaded model feature count does not match metadata")
    if hasattr(model, 'feature_names_in_') and model.feature_names_in_ is not None:
        if list(model.feature_names_in_) != metadata['feature_names']:
            raise ValueError("loaded model feature names do not match metadata")
    if hasattr(model, 'n_classes_') and model.n_classes_ != 3:
        raise ValueError("loaded model does not have exactly 3 classes")
    
    return ModelArtifact(
        model=model,
        feature_names=metadata['feature_names'],
        class_names=metadata['class_names'],
        class_to_index=class_to_idx,
        index_to_class=idx_to_class,
        training_summary=metadata['training_summary']
    )
