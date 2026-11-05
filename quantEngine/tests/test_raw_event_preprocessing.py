"""Regression checks for source filtering without altering model supervision."""
import pandas as pd
import pytest

from entry_ai.raw_events.preprocessing import (
    CORRECTED, LEGACY, filter_feature_sources, resolve_version,
)
from entry_ai.trading_calendar import previous_trading_day_ohlc


def candles(timestamps, prices=None):
    prices = list(range(100, 100 + len(timestamps))) if prices is None else prices
    return pd.DataFrame({
        'timestamp': [pd.Timestamp(t, tz='Asia/Kolkata') for t in timestamps],
        'open': prices, 'high': [p+2 for p in prices], 'low': [p-2 for p in prices],
        'close': [p+1 for p in prices], 'volume': [0]*len(timestamps), 'symbol':'NIFTY',
    })


def test_version_resolution_is_explicit_and_fail_closed():
    assert resolve_version({}) == LEGACY
    assert resolve_version({'preprocessing_version':CORRECTED}) == CORRECTED
    for value in [None, '', 'corrected', False, {}, []]:
        with pytest.raises(ValueError, match='Unsupported preprocessing'):
            resolve_version({'preprocessing_version':value})
    with pytest.raises(ValueError, match='mapping'):
        resolve_version(None)


def test_legacy_keeps_values_indices_and_sources_with_zero_applied_exclusions():
    original = candles(['2022-04-08 10:00:05','2022-04-09 10:00','2022-04-11 10:00'])
    original.index = [8,13,21]
    before = original.copy(deep=True)
    result, report = filter_feature_sources(original, LEGACY)
    pd.testing.assert_frame_equal(result, before)
    pd.testing.assert_frame_equal(original, before)
    assert result is not original
    assert report == dict(version=LEGACY, off_minute_rows=0, confirmed_mock_rows=0,
                          combined_exclusions=0, rejected_rows=[], mock_sessions={})


@pytest.mark.parametrize('offset',['10:00:01','10:00:00.000001','10:00:00.000000001'])
def test_exact_minute_grid_rejects_seconds_microseconds_and_nanoseconds(offset):
    raw = candles(['2023-01-02 10:00',f'2023-01-02 {offset}','2023-01-02 10:02'])
    before = raw.copy(deep=True)
    result, report = filter_feature_sources(raw, CORRECTED)
    pd.testing.assert_frame_equal(result, raw.iloc[[0,2]].reset_index(drop=True))
    pd.testing.assert_frame_equal(raw, before)
    assert report['off_minute_rows'] == report['combined_exclusions'] == 1
    assert report['rejected_rows'][0]['input_position'] == 1
    assert report['rejected_rows'][0]['reasons'] == ['OFF_MINUTE_TIMESTAMP']


def test_overlap_is_counted_once_and_all_reasons_preserved():
    raw = candles(['2022-04-09 10:00:05','2022-04-09 10:01','2022-04-11 10:00'])
    result, report = filter_feature_sources(raw, CORRECTED)
    assert len(result) == 1
    assert report['off_minute_rows'] == 1
    assert report['confirmed_mock_rows'] == report['combined_exclusions'] == 2
    assert report['rejected_rows'][0]['reasons'] == ['OFF_MINUTE_TIMESTAMP','CONFIRMED_MOCK_SESSION']
    assert set(report['mock_sessions']) == {'2022-04-09'}


def test_prefix_and_future_mutation_do_not_change_earlier_sources():
    raw = candles(['2022-04-08 10:00','2022-04-08 10:00:05','2022-04-08 10:01',
                   '2022-04-09 10:00','2022-04-11 10:00'])
    prefix, prefix_report = filter_feature_sources(raw.iloc[:3], CORRECTED)
    full, _ = filter_feature_sources(raw, CORRECTED)
    pd.testing.assert_frame_equal(prefix, full.iloc[:len(prefix)])
    raw.loc[3:,'high'] = 99999
    changed, _ = filter_feature_sources(raw, CORRECTED)
    pd.testing.assert_frame_equal(prefix, changed.iloc[:len(prefix)])
    assert len(prefix_report['rejected_rows']) == 1


def test_confirmed_mock_cannot_become_previous_day_anchor():
    raw = candles(['2022-04-08 10:00','2022-04-08 15:29','2022-04-09 10:00',
                   '2022-04-11 10:00'],prices=[100,110,9000,115])
    corrected, _ = filter_feature_sources(raw, CORRECTED)
    prior = previous_trading_day_ohlc(corrected)
    assert str(prior.trading_date.iloc[-1]) == '2022-04-08'
    assert prior.high.iloc[-1] == 112
    assert prior.low.iloc[-1] == 98
    assert prior.close.iloc[-1] == 111
    legacy, _ = filter_feature_sources(raw, LEGACY)
    assert str(previous_trading_day_ohlc(legacy).trading_date.iloc[-1]) == '2022-04-09'


def test_other_saturday_and_existing_1530_convention_are_unchanged():
    raw = candles(['2024-01-20 10:00','2024-01-20 15:30'])
    result, report = filter_feature_sources(raw, CORRECTED)
    pd.testing.assert_frame_equal(result, raw)
    assert report['combined_exclusions'] == 0
    assert result.volume.tolist() == [0,0]


def test_utc_and_ist_representations_have_identical_selection():
    raw = candles(['2022-04-09 10:00','2022-04-11 10:00'])
    utc = raw.copy()
    utc.timestamp = utc.timestamp.dt.tz_convert('UTC')
    first, first_report = filter_feature_sources(raw, CORRECTED)
    second, second_report = filter_feature_sources(utc, CORRECTED)
    assert first.timestamp.dt.tz_convert('UTC').equals(second.timestamp)
    assert first_report == second_report


def test_empty_and_invalid_timestamp_handling():
    empty = candles([])
    result, report = filter_feature_sources(empty, CORRECTED)
    pd.testing.assert_frame_equal(result, empty)
    assert report['combined_exclusions'] == 0
    invalid = candles(['2023-01-02 10:00'])
    invalid.loc[0,'timestamp'] = pd.NaT
    with pytest.raises(ValueError, match='complete valid timestamps'):
        filter_feature_sources(invalid, CORRECTED)
    with pytest.raises(ValueError, match='require timestamp'):
        filter_feature_sources(pd.DataFrame(), CORRECTED)


def test_unknown_version_cannot_silently_select_legacy():
    with pytest.raises(ValueError, match='Unsupported preprocessing'):
        filter_feature_sources(candles(['2023-01-02 10:00']), 'typo')
