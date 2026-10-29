"""Closed-candle validation shared by model replay transports."""
import numpy as np
import pandas as pd

class CandleHistory:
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

