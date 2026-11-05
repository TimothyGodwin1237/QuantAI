"""Shared closed-candle inference adapter. No labels, training, or prediction CSVs."""
import json
import sys
from pathlib import Path
from dataclasses import asdict

ENGINE = Path(__file__).resolve().parents[3] / "quantEngine"
sys.path.insert(0, str(ENGINE))

import numpy as np
import pandas as pd
from entry_ai.data.training_data_filter import filter_training_data
from entry_ai.session_utils import assign_session_id
from entry_ai.features.feature_generator import build_causal_features
from entry_ai.training.classifiers import EntryClassifiers
from entry_ai.decision.classification_policy import ConfidencePolicy, confidence_decisions


from entry_ai.raw_events.streaming_runtime import DevelopmentPipeline


class CandlePipeline:
    def __init__(self, directory, seed):
        self.directory = Path(directory)
        manifest = json.loads((self.directory / "manifest.json").read_text(encoding="utf-8"))
        self.model = EntryClassifiers.load(self.directory / "model")
        self.policy = ConfidencePolicy(**manifest["selected_policy"])
        self.run_id = manifest["run_id"]
        self.history = []
        self.scores = []
        self.last_timestamp = None
        self.process_closed_candles(seed)

    def append(self, rows):
        # Validate the complete request before mutating session state.
        previous = self.last_timestamp
        converted = []
        for original in rows:
            row = dict(original)
            ts = pd.Timestamp(row["timestamp"])
            if ts.tzinfo is None:
                raise ValueError("Candle timestamps must carry a timezone")
            ts = ts.tz_convert("UTC")
            if previous is not None and ts <= previous:
                raise ValueError("Closed candles must be strictly increasing and unique")
            if ts.second or ts.microsecond:
                raise ValueError("Expected minute-aligned closed candles")
            for key in ["open", "high", "low", "close", "volume"]:
                row[key] = float(row.get(key, 0))
            if not np.isfinite([row[k] for k in ["open", "high", "low", "close", "volume"]]).all():
                raise ValueError("Candle values must be finite")
            if (min(row[k] for k in ["open", "high", "low", "close"]) <= 0
                    or row["high"] < max(row["open"], row["close"])
                    or row["low"] > min(row["open"], row["close"]) or row["volume"] < 0):
                raise ValueError("Invalid OHLC/volume")
            if row.get("symbol", "NIFTY") != "NIFTY" or row.get("interval", "ONE_MINUTE") != "ONE_MINUTE":
                raise ValueError("Only NIFTY ONE_MINUTE candles are supported")
            row.update(timestamp=ts, symbol="NIFTY", interval="ONE_MINUTE", is_muhurat=bool(row.get("is_muhurat", False)))
            converted.append(row)
            previous = ts
        self.history.extend(converted)
        self.last_timestamp = previous
        return converted

    def process_closed_candles(self, rows):
        """Causal vectorized features; ordered inference/policy is identical for live and replay.

        A transport batch is only an acceleration: every feature at T depends on
        observations <= T. Prefix/batch equivalence is covered by integration tests.
        """
        incoming = self.append(rows)
        if not incoming:
            return []
        frame, _ = filter_training_data(pd.DataFrame(self.history))
        frame = frame.reset_index(drop=True)
        results = {}
        traces = {}
        if len(frame):
            sessions = assign_session_id(frame)
            features = build_causal_features(frame, sessions)
            fresh = features.timestamp >= incoming[0]["timestamp"]
            valid = fresh & np.isfinite(features[self.model.model_input_features].to_numpy(float)).all(axis=1)
            positions = np.flatnonzero(valid)
            # Capture the actual model-input feature values without changing inference.
            # JSON has no NaN/Infinity: expose these as null and name them explicitly.
            for p in np.flatnonzero(fresh):
                values = features.iloc[p][self.model.model_input_features].to_numpy(float)
                missing = [name for name, value in zip(self.model.model_input_features, values)
                           if not np.isfinite(value)]
                traces[features.iloc[p].timestamp] = {
                    "feature_generation": {
                        "status": "ready" if not missing else "non_finite_model_inputs",
                        "model_input_features": {name: float(value) if np.isfinite(value) else None
                                                 for name, value in zip(self.model.model_input_features, values)},
                        "non_finite_features": missing,
                    },
                    "stage1": {"status": "skipped", "output": None},
                    "stage2": {"status": "skipped", "output": None},
                    "policy": {"status": "skipped", "output": None},
                }
            if len(positions):
                move, call = self.model.predict_scores(features.iloc[positions])
                before = len(self.scores)
                self.scores.extend(zip(positions.tolist(), sessions.iloc[positions].tolist(), move.tolist(), call.tolist(),
                    features.iloc[positions].price_action_side.tolist(), features.iloc[positions].price_action_strength.tolist(),
                    features.iloc[positions].ema_3_vs_8.tolist(), features.iloc[positions].return_3m.tolist(),
                    features.iloc[positions].structural_trend_15m.tolist(), features.iloc[positions].structural_vwap_15m.tolist(),
                    features.iloc[positions].structural_vwap_slope_15m.tolist(), features.iloc[positions].session_minute.tolist(),
                    features.iloc[positions].structural_trend_5m.tolist(),
                    features.iloc[positions].vwap_atr.tolist(), features.iloc[positions].candle_streak_signed.tolist()))
                score_array = np.array(self.scores)
                all_decisions, all_reasons = confidence_decisions(score_array[:, 2], score_array[:, 3],
                    score_array[:, 0], score_array[:, 1], self.policy, return_reasons=True,
                    context={"price_action_side": score_array[:, 4], "price_action_strength": score_array[:, 5],
                             "ema_3_vs_8": score_array[:, 6], "return_3m": score_array[:, 7],
                             "structural_trend_15m": score_array[:, 8], "structural_vwap_15m": score_array[:, 9],
                             "structural_vwap_slope_15m": score_array[:, 10], "session_minute": score_array[:, 11],
                             "structural_trend_5m": score_array[:, 12], "vwap_atr": score_array[:, 13],
                             "candle_streak_signed": score_array[:, 14]})
                decisions, reasons = all_decisions[before:], all_reasons[before:]
                for i, p in enumerate(positions):
                    decision = int(decisions[i])
                    reason = str(reasons[i])
                    results[features.iloc[p].timestamp] = {
                        "ai_signal": ["CALL", "PUT", "NO_TRADE"][decision],
                        "move_score": float(move[i]), "call_score": float(call[i]),
                        "put_score": float(1 - call[i]), "reason": reason,
                    }
                    trace = traces[features.iloc[p].timestamp]
                    trace["stage1"] = {
                        "status": "executed", "function": "EntryClassifiers.predict_scores (first array)",
                        "input_feature_order": self.model.move_features,
                        "output": [float(move[i])], "output_class": "MOVE",
                    }
                    trace["stage2"] = {
                        "status": "executed", "function": "EntryClassifiers.predict_scores (second array)",
                        "direction_architecture": getattr(self.model, "direction_architecture", "direct"),
                        "learner_target": ("CONTINUATION" if getattr(self.model, "direction_architecture", "direct") == "continuation" else "CALL"),
                        "score_mapping": ("Setup-relative probability converted to CALL, then CALL-calibrated"
                            if getattr(self.model, "direction_architecture", "direct") == "continuation" else "CALL probability with saved calibration"),
                        "input_feature_order": self.model.direction_features,
                        "output": [float(call[i])], "output_class": "CALL",
                    }
                    trace["policy"] = {
                        "status": "executed", "function": "confidence_decisions",
                        "parameters": asdict(self.policy),
                        "input": {"move_score": float(move[i]), "call_score": float(call[i]),
                                  "price_action_side": int(features.iloc[p].price_action_side),
                                  "price_action_strength": float(features.iloc[p].price_action_strength),
                                  "ema_3_vs_8": float(features.iloc[p].ema_3_vs_8),
                                  "return_3m": float(features.iloc[p].return_3m),
                                  "structural_trend_15m": float(features.iloc[p].structural_trend_15m),
                                  "structural_trend_5m": float(features.iloc[p].structural_trend_5m),
                                  "vwap_atr": float(features.iloc[p].vwap_atr),
                                  "candle_streak_signed": float(features.iloc[p].candle_streak_signed),
                                  "structural_vwap_15m": float(features.iloc[p].structural_vwap_15m),
                                  "structural_vwap_slope_15m": float(features.iloc[p].structural_vwap_slope_15m),
                                  "session_minute": int(features.iloc[p].session_minute),
                                  "position": int(p), "session": str(sessions.iloc[p])},
                        "output": [decision], "classes": {"0": "CALL", "1": "PUT", "2": "NO_TRADE"},
                    }
        output = []
        for row in incoming:
            ts = row["timestamp"]
            item = {k: row[k] for k in ["open", "high", "low", "close", "volume", "symbol"]}
            item.update(timestamp=ts.isoformat(), as_of=(ts + pd.Timedelta(minutes=1)).isoformat(),
                ai_signal="NO_TRADE", move_score=None, call_score=None, put_score=None,
                reason="WARMUP_OR_INELIGIBLE_SESSION", signal_source="SHARED_CANDLE_PIPELINE", model_name=self.run_id)
            item.update(results.get(ts, {}))
            item["pipeline_trace"] = {
                "input_timestamp": ts.isoformat(),
                "input": {k: (v.isoformat() if isinstance(v, pd.Timestamp) else v) for k, v in row.items()},
                **traces.get(ts, {
                    "feature_generation": {"status": "skipped", "reason": "excluded_by_filter_training_data"},
                    "stage1": {"status": "skipped", "output": None},
                    "stage2": {"status": "skipped", "output": None},
                    "policy": {"status": "skipped", "output": None},
                }),
                "final_signal": item["ai_signal"],
                "final_signal_source": "confidence_decisions" if ts in results else "adapter_no_trade_fallback",
            }
            output.append(item)
        return output


def serve():
    pipeline = None
    for line in sys.stdin:
        request = None
        try:
            request = json.loads(line)
            if request["method"] == "init":
                if pipeline is not None and hasattr(pipeline, 'close'):
                    pipeline.close()
                pipeline = None
                directory = Path(request["directory"])
                manifest = json.loads((directory / 'manifest.json').read_text(encoding='utf-8'))
                pipeline_type = DevelopmentPipeline if manifest.get('architecture') == 'raw_event_v2' else CandlePipeline
                pipeline = pipeline_type(directory, request.get("seed", []))
                result = {"ready": True, "run_id": pipeline.run_id, "warmup_candles": len(pipeline.history)}
            elif request["method"] == "process" and pipeline:
                result = pipeline.process_closed_candles(request["candles"])
            else:
                raise ValueError("Initialize the candle processor first")
            response = {"id": request["id"], "result": result}
        except Exception as exc:
            response = {"id": request.get("id") if request else None, "error": str(exc)}
        print(json.dumps(response, allow_nan=False), flush=True)
    if pipeline is not None and hasattr(pipeline, 'close'):
        pipeline.close()


if __name__ == "__main__":
    serve()
