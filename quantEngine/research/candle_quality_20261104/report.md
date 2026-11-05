# Pre-2026 source-quality audit — 2026-11-05

The audit found a reproducible input-preparation defect, not evidence that a new
directional model has achieved the requested precision. No model was fit, no
2026 records were accessed, and the original model/source was not modified.

## Confirmed malformed-timestamp propagation

The pinned market snapshot contains 622,425 candles. Existing OHLC, session and
volume cleaning leaves 559,214. Of those, 833 have off-minute timestamps. The
production `regenerate_features` path computes all indicators **before** removing
these 833 rows. The live `CandleHistory` path rejects off-minute candles before
they enter history. This is an actual historical-versus-live input discrepancy.

831 of the 833 rows share their minute with an already present aligned candle;
none have identical OHLC. Consequently, rounding timestamps or merging rows
would require an unsupported market-data reconstruction assumption.

`audit2.py` reused the actual saved native-candidate mask and fitted positions,
then recomputed the corrected features from an exact 2020 prefix. Across all 28
affected dates (2021-08-07 through 2021-09-17):

| Measure | Original | Reject off-minute rows before indicators |
| --- | ---: | ---: |
| On-minute rows compared | 10,455 | 10,455 |
| Rows with finite model inputs | 420 | 9,739 |
| Native event candidates | 29 | 666 |

All 29 existing fitted Stage 1/Stage 2 rows on those dates have changed causal
inputs. Most of the damage is lost feature warmup and lost training candidates,
not large numbers of directly trained malformed rows. No forecast-performance
gain is inferred from these counts. Per-date counts are in `result2.json`.

## Confirmed mock-session anchors

The [NSE Capital Market circular CMTR51892](https://nsearchives.nseindia.com/content/circulars/CMTR51892.pdf)
identifies 2022-04-09 as a mock session. 235 rows from that date survive current
cleaning. The next observed day, 2022-04-11, receives those mock prices as its
previous-day high/low/close:

| Previous-day anchor | Current input | After excluding confirmed mock day |
| --- | ---: | ---: |
| High | 18,969.00 | 17,842.40 |
| Low | 15,984.35 | 17,602.20 |
| Close | 18,651.75 | 17,800.65 |

All 369 observed April 11 rows inherit those anchors, but that day has **zero**
actual native candidates and zero saved fitting rows. Direct Stage 2 exposure on
that Monday must not be claimed. Broader effects through indicator state need a
full corrected regeneration, which is prepared separately for comparison.

Other anomalous Saturdays exist, including flat sequences and large simulated-
looking jumps. They are not automatically removed: genuine special Saturday
sessions exist, and each exclusion requires exchange-calendar evidence.

## Volume regime changes without stored provenance

On ordinary 2025 sessions the source volume is zero until 2025-11-03 09:15 IST.
There are then 15,383 positive-volume rows across 41 dates through December 31.
The median nonzero value is 508,551; values range from 131,800 to 51,477,496.

The current Dhan collector stores the response's volume directly; the repository
casts it to a number and inserts it. No random-volume writer was found in the
current collector, repository or Entry AI source. The table lacks provider,
retrieval timestamp and original-response hash fields. The stored dataset alone
cannot establish whether this is a legitimate vendor index-volume proxy or an
upstream data problem. Positive index volume alone is not proof of corruption.

This is nevertheless a feature-semantics shift: `vwap_atr` and completed-bar VWAP
use a time-weighted fallback when cumulative volume is zero, then become
volume-weighted in late 2025. It is inappropriate to claim these are identical
predictors. Volume has deliberately **not** been changed in the corrected-input
comparison. Resolving its provenance is separate work, not a reason to tune on
already inspected 2026 behavior.

## Timing and remaining limits

Input timestamps represent one-minute candle opens. Predictions are available
one minute later; first-passage supervision scans subsequent closes T+1 through
T+24. No direct future-bar leakage was found in that contract. The
`minimum_efficiency` configuration field is unused in the first-passage branch;
the current target therefore cannot be described as an efficiency-filtered
breakout target. Its definition is preserved for comparative experiments.

Zero duplicate timestamps were found. Existing cleaning already rejects three
invalid OHLC rows, out-of-session/Muhurat rows and 232 additional invalid
price/volume rows. The audit does not claim that all remaining data are valid or
that the broker's historical timestamps prove real-time publication latency.

## Isolated correction and commands

`preparation.py` supplies `load_corrected()` with the existing nine-element data
interface. It rejects malformed timestamps before indicators and excludes only
the confirmed April 9 mock session. It preserves labels, model architecture,
thresholds, other Saturdays and volume. It writes `corrected.joblib` and
`corrected.json`, including source/input hashes and ATR-induced label-change
counts. Existing production hashes and baseline files remain untouched.

Commands from `D:\QuantAI\quantEngine`:

```powershell
.\.venv\Scripts\python.exe -B -u -m research.candle_quality_20261104.audit
.\.venv\Scripts\python.exe -B -u -m research.candle_quality_20261104.audit2
.\.venv\Scripts\python.exe -B -m pytest -q tests/test_candle_quality_preparation.py
.\.venv\Scripts\python.exe -B -u -m research.candle_quality_20261104.preparation
```

The first two audit commands completed and refuse to overwrite their reports.
The six focused tests passed. Corrected preparation supports checked reuse once
its completion metadata exists. No training/evaluation result is claimed here.

For production, an additive versioned data-preparation/training path can retain
the original source-bound model unchanged. Replacing existing hashed modules
requires a complete legacy-compatible runtime migration; accepting new hashes
for old artifacts would weaken verification and is not an acceptable shortcut.
