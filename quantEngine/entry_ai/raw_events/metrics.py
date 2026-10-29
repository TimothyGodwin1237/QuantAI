"""Descriptive metrics and train-only feature screening for offline research.

The confidence intervals describe binomial sampling uncertainty conditional on
the chosen policy. They do not correct for policy selection, multiple testing,
or dependence between trading sessions. Production acceptance stays unchanged.
"""
import numpy as np
from sklearn.metrics import brier_score_loss, log_loss

from entry_ai.evaluation.classification import binary_metrics, classification_metrics


def wilson_interval(correct, count):
    """Return a two-sided 95% Wilson interval, or None when undefined."""
    if (isinstance(correct, bool) or isinstance(count, bool)
            or int(correct) != correct or int(count) != count
            or count < 0 or correct < 0 or correct > count):
        raise ValueError("Expected integer counts with 0 <= correct <= count")
    if not count:
        return None
    z = 1.959963984540054
    proportion = correct / count
    denominator = 1 + z * z / count
    centre = (proportion + z * z / (2 * count)) / denominator
    half_width = z * np.sqrt(proportion * (1 - proportion) / count
                             + z * z / (4 * count * count)) / denominator
    return [float(max(0., centre - half_width)), float(min(1., centre + half_width))]


def signal_metrics(labels, predictions, sessions=None):
    """Extend unchanged all-candle metrics with explicit signal denominators."""
    metrics = classification_metrics(labels, predictions, sessions)
    matrix = np.asarray(metrics["confusion_matrix"])
    sides = {}
    for side, name in enumerate(("CALL", "PUT")):
        correct = int(matrix[side, side])
        opposite = int(matrix[1 - side, side])
        no_trade = int(matrix[2, side])
        resolved = correct + opposite
        count = resolved + no_trade
        sides[name] = {
            "signal_count": count,
            "correct_count": correct,
            "opposite_count": opposite,
            "no_trade_count": no_trade,
            "resolved_count": resolved,
            "strict_precision": correct / count if count else None,
            "resolved_precision": correct / resolved if resolved else None,
            "strict_precision_wilson_95": wilson_interval(correct, count),
            "resolved_precision_wilson_95": wilson_interval(correct, resolved),
        }
    correct = sides["CALL"]["correct_count"] + sides["PUT"]["correct_count"]
    metrics.update(
        per_side=sides,
        correct_signal_count=correct,
        opposite_signal_count=sides["CALL"]["opposite_count"] + sides["PUT"]["opposite_count"],
        abstention_rate=1 - metrics["signal_rate"],
        strict_precision_defined=metrics["signal_count"] > 0,
        strict_precision_wilson_95=wilson_interval(correct, metrics["signal_count"]),
        resolved_precision_wilson_95=wilson_interval(correct, metrics["resolved_signal_count"]),
        confidence_interval_scope="Descriptive binomial Wilson; not selection- or dependence-adjusted",
    )
    return metrics


def binary_report(target, scores):
    """Direction metrics with PUT=0, CALL=1 and fixed-bin calibration error.

    A single-class sample has no meaningful two-class balanced accuracy or AUC;
    those fields are None. The production metric helper is otherwise unchanged.
    """
    target, scores = np.asarray(target), np.asarray(scores, dtype=float)
    if (target.ndim != 1 or target.shape != scores.shape or not len(target)
            or not np.isin(target, [0, 1]).all() or not np.isfinite(scores).all()
            or np.any((scores < 0) | (scores > 1))):
        raise ValueError("Expected nonempty aligned binary targets and probabilities")
    target = target.astype(int)
    report = binary_metrics(target, scores, ["PUT", "CALL"])
    both_classes = len(np.unique(target)) == 2
    if not both_classes:
        report["balanced_accuracy"] = None
    bins = np.minimum((scores * 10).astype(int), 9)
    calibration_bins = []
    expected_error = 0.
    for index in range(10):
        selected = bins == index
        count = int(selected.sum())
        mean_score = float(scores[selected].mean()) if count else None
        call_frequency = float(target[selected].mean()) if count else None
        if count:
            expected_error += count / len(target) * abs(mean_score - call_frequency)
        calibration_bins.append({
            "lower": index / 10, "upper": (index + 1) / 10,
            "count": count, "mean_score": mean_score, "call_frequency": call_frequency,
        })
    report.update(
        both_classes_present=both_classes,
        majority_accuracy=report["majority_baseline"],
        brier_score=float(brier_score_loss(target, scores)),
        log_loss=float(log_loss(target, scores, labels=[0, 1])),
        ece_10_bins=float(expected_error),
        calibration_bins=calibration_bins,
        confusion_matrix_order=["PUT", "CALL"],
    )
    return report

