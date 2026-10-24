"""Audit every inferable test candle, including tails without outcome labels.

This is post-freeze reporting only. It is never input to policy/model selection.
"""
import numpy as np
import pandas as pd

from entry_ai.decision.classification_policy import confidence_decisions
from entry_ai.evaluation.classification import classification_metrics


def replay_audit(models, frame, sessions, labels, policy, test_start, test_end=None):
    timestamp = pd.to_datetime(frame.timestamp, utc=True)
    finite = np.isfinite(frame[models.model_input_features].to_numpy(float)).all(axis=1)
    in_period = timestamp >= pd.Timestamp(test_start)
    if test_end is not None:
        in_period &= timestamp <= pd.Timestamp(test_end)
    positions = np.flatnonzero(finite & in_period.to_numpy())
    move, call = models.predict_scores(frame.iloc[positions])
    decisions, reasons = confidence_decisions(move, call, positions, sessions.iloc[positions], policy,
        return_reasons=True, context=frame.iloc[positions])
    local = timestamp.iloc[positions].dt.tz_convert("Asia/Kolkata")
    predictions = pd.DataFrame({"timestamp": timestamp.iloc[positions].to_numpy(),
        "local_timestamp": local.astype(str).to_numpy(), "position": positions,
        "move_score": move, "call_score": call, "prediction": decisions,
        "reason": reasons, "label": labels[positions], "close": frame.iloc[positions].close.to_numpy()})
    reports = {}
    for name, keys in [("monthly", local.dt.strftime("%Y-%m")), ("daily", local.dt.strftime("%Y-%m-%d"))]:
        output = {}
        for key in keys.unique():
            selected = (keys == key).to_numpy()
            known = selected & (labels[positions] >= 0)
            emitted = decisions[selected] != 2
            eligible_metrics = classification_metrics(labels[positions][known], decisions[known],
                local.dt.date.to_numpy()[known]) if known.any() else None
            output[str(key)] = {"signals": int(emitted.sum()),
                "call_signals": int(np.sum(decisions[selected] == 0)),
                "put_signals": int(np.sum(decisions[selected] == 1)),
                "trading_sessions": len(set(local.dt.date.to_numpy()[selected])),
                "signals_without_complete_outcome": int(np.sum(selected & (labels[positions] < 0) & (decisions != 2))),
                "evaluated": eligible_metrics}
        reports[name] = output
    return predictions, {"scope": "Frozen policy; all finite-input test candles, no future eligibility used for emission. "
        "First-passage close outcomes are market classification, not executed option P&L. "
        "Month/day results are reporting only and are not used to retune.", **reports}
