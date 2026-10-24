import numpy as np
from sklearn.metrics import average_precision_score, roc_auc_score

NAMES = ["CALL", "PUT", "NO_TRADE"]


def classification_metrics(labels, decisions, sessions=None):
    y, pred = np.asarray(labels), np.asarray(decisions)
    if y.ndim != 1 or y.shape != pred.shape or not len(y) or not np.isin(y, [0, 1, 2]).all() or not np.isin(pred, [0, 1, 2]).all():
        raise ValueError("Invalid classification arrays")
    cm = np.bincount(y.astype(int) * 3 + pred.astype(int), minlength=9).reshape(3, 3)
    supports, counts = cm.sum(axis=1), cm.sum(axis=0)
    precision = np.divide(cm.diagonal(), counts, out=np.zeros(3), where=counts > 0)
    recall = np.divide(cm.diagonal(), supports, out=np.zeros(3), where=supports > 0)
    f1 = np.divide(2 * precision * recall, precision + recall, out=np.zeros(3), where=precision + recall > 0)
    n = int(counts[0] + counts[1])
    correct, opposite = int(cm[0, 0] + cm[1, 1]), int(cm[0, 1] + cm[1, 0])
    resolved = correct + opposite
    if sessions is not None and len(sessions) != len(y):
        raise ValueError("Session exposure must align with predictions")
    days = len(np.unique(sessions)) if sessions is not None else None
    return {
        "rows": len(y), "accuracy": float(np.mean(y == pred)), "macro_f1": float(f1.mean()),
        "macro_precision": float(precision.mean()), "macro_recall": float(recall.mean()),
        "signal_count": n, "signal_rate": n / len(y), "signal_counts": {"CALL": int(counts[0]), "PUT": int(counts[1])},
        "strict_directional_precision": correct / n if n else 0.,
        "resolved_directional_precision": correct / resolved if resolved else None,
        "resolved_signal_count": resolved, "opposite_direction_error_rate": opposite / n if n else 0.,
        "trading_session_count": days, "annualized_signal_count": n * 252 / days if days else None,
        "no_trade_label_signal_count": int(cm[2, 0] + cm[2, 1]),
        "no_trade_baseline": float(supports[2] / len(y)), "confusion_matrix": cm.tolist(),
        "label_distribution": {name: float(supports[i] / len(y)) for i, name in enumerate(NAMES)},
        "per_class": {name: {"precision": float(precision[i]), "recall": float(recall[i]), "f1": float(f1[i]),
                             "support": int(supports[i]), "predicted_count": int(counts[i])}
                      for i, name in enumerate(NAMES)},
    }


def binary_metrics(target, scores, class_names):
    target, scores = np.asarray(target, int), np.asarray(scores, float)
    if target.shape != scores.shape or not len(target) or not np.isin(target, [0, 1]).all():
        raise ValueError("Binary metrics require nonempty aligned targets")
    pred = scores >= .5
    cm = np.bincount(2 * target + pred, minlength=4).reshape(2, 2)
    supports, counts = cm.sum(1), cm.sum(0)
    precision = np.divide(cm.diagonal(), counts, out=np.zeros(2), where=counts > 0)
    recall = np.divide(cm.diagonal(), supports, out=np.zeros(2), where=supports > 0)
    f1 = np.divide(2 * precision * recall, precision + recall, out=np.zeros(2), where=precision + recall > 0)
    both = len(np.unique(target)) == 2
    return {"rows": len(target), "accuracy": float(np.mean(pred == target)), "balanced_accuracy": float(recall.mean()),
            "majority_baseline": float(supports.max() / len(target)), "confusion_matrix": cm.tolist(),
            "roc_auc": float(roc_auc_score(target, scores)) if both else None,
            "average_precision": float(average_precision_score(target, scores)) if both else None,
            "per_class": {name: {"precision": float(precision[i]), "recall": float(recall[i]), "f1": float(f1[i]),
                                 "support": int(supports[i])} for i, name in enumerate(class_names)}}


def precision_requirements(metrics):
    """Evidence requirements, not a quota: timeouts count against precision."""
    return {
        "strict_precision_at_least_80_percent": metrics["strict_directional_precision"] >= .8,
        "resolved_directional_precision_at_least_80_percent": metrics["resolved_directional_precision"] is not None
            and metrics["resolved_directional_precision"] >= .8,
        "call_precision_at_least_80_percent": metrics["per_class"]["CALL"]["precision"] >= .8,
        "put_precision_at_least_80_percent": metrics["per_class"]["PUT"]["precision"] >= .8,
        "at_least_30_call_signals": metrics["signal_counts"]["CALL"] >= 30,
        "at_least_30_put_signals": metrics["signal_counts"]["PUT"] >= 30,
    }


def structural_requirements(metrics):
    """Classification evidence with timeouts retained and no daily quota."""
    return {
        "strict_precision_at_least_55_percent": metrics["strict_directional_precision"] >= .55,
        "resolved_directional_precision_at_least_80_percent": metrics["resolved_directional_precision"] is not None
            and metrics["resolved_directional_precision"] >= .8,
        "at_least_30_resolved_signals": metrics["resolved_signal_count"] >= 30,
        "at_least_10_call_signals": metrics["signal_counts"]["CALL"] >= 10,
        "at_least_10_put_signals": metrics["signal_counts"]["PUT"] >= 10,
    }


def acceptance(metrics, stage1, profile="sniper"):
    annual = metrics.get("annualized_signal_count")
    if profile in {"structural_sniper", "setup_sniper"}:
        return {"stage1_balanced_accuracy_above_chance": stage1["balanced_accuracy"] > .5,
                **structural_requirements(metrics)}
    if profile == "precision_first":
        return {"stage1_balanced_accuracy_above_chance": stage1["balanced_accuracy"] > .5,
                **precision_requirements(metrics)}
    if profile == "active_moves":
        n = metrics["signal_count"]
        return {
            "stage1_balanced_accuracy_above_chance": stage1["balanced_accuracy"] > .5,
            "resolved_directional_precision_at_least_80_percent": metrics["resolved_directional_precision"] is not None
                and metrics["resolved_directional_precision"] >= .8,
            "strict_precision_at_least_55_percent": metrics["strict_directional_precision"] >= .55,
            "at_least_100_resolved_signals": metrics["resolved_signal_count"] >= 100,
            "average_2_to_3_signals_per_session": annual is not None and 504 <= annual <= 756,
            "both_directions_represented": n > 0 and min(metrics["signal_counts"].values()) >= .15 * n,
        }
    return {
        "overall_accuracy_at_least_80_percent": metrics["accuracy"] >= .8,
        "stage1_balanced_accuracy_above_chance": stage1["balanced_accuracy"] > .5,
        "resolved_directional_precision_at_least_80_percent": metrics["resolved_directional_precision"] is not None
            and metrics["resolved_directional_precision"] >= .8,
        "at_least_10_resolved_signals": metrics["resolved_signal_count"] >= 10,
        "annualized_signal_count_between_50_and_100": annual is not None and 50 <= annual <= 100,
    }
