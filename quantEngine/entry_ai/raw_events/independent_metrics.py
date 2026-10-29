from statistics import NormalDist
import numpy as np
from sklearn.metrics import brier_score_loss, log_loss
from entry_ai.verify_classification_run import independent_binary, independent_metrics

def require(condition, message):
    if not condition:
        raise AssertionError(message)


def independent_mapping(scores, mapping):
    """Apply a saved monotone map without importing research.calibration."""
    probabilities = np.asarray(scores, dtype=float)
    require(probabilities.ndim == 1 and np.isfinite(probabilities).all()
            and np.all((probabilities >= 0) & (probabilities <= 1)), "Invalid raw scores")
    method = mapping["method"]
    if method == "identity":
        return probabilities.copy()
    if method in {"balanced_logit_offset", "logit_offset", "sigmoid"}:
        slope, intercept = float(mapping["slope"]), float(mapping["intercept"])
        require(np.isfinite([slope, intercept]).all() and slope > 0, "Nonmonotone log-odds map")
        require(method == "sigmoid" or slope == 1., "Offset map changed score ranking slope")
        clipped = np.clip(probabilities, 1e-7, 1 - 1e-7)
        log_odds = np.log(clipped / (1 - clipped))
        return 1 / (1 + np.exp(-np.clip(intercept + slope * log_odds, -50, 50)))
    require(method == "isotonic", f"Unknown map: {method}")
    knots = np.asarray(mapping["x_thresholds"], dtype=float)
    values = np.asarray(mapping["y_thresholds"], dtype=float)
    require(knots.ndim == 1 and knots.shape == values.shape and len(knots) > 0,
            "Invalid isotonic knot shape")
    require(np.isfinite(knots).all() and np.isfinite(values).all()
            and np.all(np.diff(knots) > 0) and np.all(np.diff(values) >= 0)
            and np.all((knots >= 0) & (knots <= 1) & (values >= 0) & (values <= 1)),
            "Invalid isotonic knot order or range")
    # Explicit scalar interpolation is separate from the training np.interp path.
    output = np.empty_like(probabilities)
    for index, score in enumerate(probabilities):
        right = int(np.searchsorted(knots, score, side="right"))
        if right == 0:
            output[index] = values[0]
        elif right == len(knots):
            output[index] = values[-1]
        else:
            left = right - 1
            fraction = (score - knots[left]) / (knots[right] - knots[left])
            output[index] = values[left] + fraction * (values[right] - values[left])
    return output


def independent_direction_report(target, scores):
    report = independent_binary(target, scores, ["PUT", "CALL"])
    both = len(np.unique(target)) == 2
    if not both:
        report["balanced_accuracy"] = None
    bins = np.minimum((scores * 10).astype(int), 9)
    calibration, error = [], 0.
    for index in range(10):
        selected = bins == index
        count = int(selected.sum())
        mean_score = float(scores[selected].mean()) if count else None
        frequency = float(target[selected].mean()) if count else None
        if count:
            error += count / len(target) * abs(mean_score - frequency)
        calibration.append({"lower": index / 10, "upper": (index + 1) / 10,
                            "count": count, "mean_score": mean_score, "call_frequency": frequency})
    report.update(both_classes_present=both, majority_accuracy=report["majority_baseline"],
                  brier_score=float(brier_score_loss(target, scores)),
                  log_loss=float(log_loss(target, scores, labels=[0, 1])),
                  ece_10_bins=float(error), calibration_bins=calibration,
                  confusion_matrix_order=["PUT", "CALL"])
    return report


def independent_signal_report(labels, predicted, sessions):
    metrics = independent_metrics(labels, predicted, sessions)

    def interval(wins, count):
        if count == 0:
            return None
        z = NormalDist().inv_cdf(.975)
        proportion, factor = wins / count, 1 + z ** 2 / count
        centre = (proportion + z ** 2 / (2 * count)) / factor
        radius = z * np.sqrt(proportion * (1 - proportion) / count + z ** 2 / (4 * count ** 2)) / factor
        return [float(max(0, centre - radius)), float(min(1, centre + radius))]

    sides = {}
    for side, name in enumerate(("CALL", "PUT")):
        emitted = predicted == side
        correct = int(np.sum(emitted & (labels == side)))
        opposite = int(np.sum(emitted & (labels == 1 - side)))
        no_trade = int(np.sum(emitted & (labels == 2)))
        count, resolved = int(emitted.sum()), correct + opposite
        sides[name] = {"signal_count": count, "correct_count": correct, "opposite_count": opposite,
                       "no_trade_count": no_trade, "resolved_count": resolved,
                       "strict_precision": correct / count if count else None,
                       "resolved_precision": correct / resolved if resolved else None,
                       "strict_precision_wilson_95": interval(correct, count),
                       "resolved_precision_wilson_95": interval(correct, resolved)}
    correct = sum(side["correct_count"] for side in sides.values())
    metrics.update(per_side=sides, correct_signal_count=correct,
                   opposite_signal_count=sum(side["opposite_count"] for side in sides.values()),
                   abstention_rate=1 - metrics["signal_rate"],
                   strict_precision_defined=metrics["signal_count"] > 0,
                   strict_precision_wilson_95=interval(correct, metrics["signal_count"]),
                   resolved_precision_wilson_95=interval(correct, metrics["resolved_signal_count"]),
                   confidence_interval_scope="Descriptive binomial Wilson; not selection- or dependence-adjusted")
    return metrics
