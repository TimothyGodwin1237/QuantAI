import numpy as np
import pandas as pd
import pytest

from research.option_surface_20261104.context import (
    SURFACE_FEATURES, align_surface_context, finalize_snapshots,
)


def aggregates(n=16):
    i=np.arange(n)
    return pd.DataFrame({
        'timestamp':pd.date_range('2023-01-02 10:00',periods=n,freq='min',tz='Asia/Kolkata'),
        'expiry_date':'2023-01-05','selected_rows':22,'call_rows':11,'put_rows':11,
        'strike_count':11,'paired_strikes':11,'valid_rows':22,'spot_min':18010.,'spot_max':18010.,
        'volume':1000.,'oi':3000.,'strike_grid':','.join(str(k) for k in range(17750,18251,50)),
        'regular_grid':True,'atm_strike':18000.,'atm_call_iv':20.+i*.1,'atm_put_iv':22.,
        'otm_call_count':3,'otm_put_count':3,'otm_call_valid':3,'otm_put_valid':3,
        'otm_call_iv':20.+i*.2,'otm_put_iv':23.,
    })


def targets(times):
    return pd.DataFrame({'timestamp':times})


def test_formulas_and_exact_five_minute_change():
    raw=aggregates()
    out=finalize_snapshots(raw)
    assert not out.valid_snapshot.iloc[:5].any()
    assert out.valid_snapshot.iloc[5:].all()
    assert out[SURFACE_FEATURES[0]].iloc[8]==pytest.approx((20.8-22)/(20.8+22))
    expected=(21.6-23)/(21.6+23)-(20.6-23)/(20.6+23)
    assert out[SURFACE_FEATURES[2]].iloc[8]==pytest.approx(expected)


def test_prefix_and_future_mutation_invariance():
    raw=aggregates()
    prefix=finalize_snapshots(raw.iloc[:10])
    whole=finalize_snapshots(raw)
    pd.testing.assert_frame_equal(prefix,whole.iloc[:10])
    changed=raw.copy()
    changed.loc[10:,'otm_call_iv']=290
    pd.testing.assert_frame_equal(prefix,finalize_snapshots(changed).iloc[:10])
    target=targets(raw.timestamp.iloc[:10])
    pd.testing.assert_frame_equal(align_surface_context(target,raw),align_surface_context(target,changed))


@pytest.mark.parametrize('lag',[1,3])
def test_completed_bar_lag_and_maximum_staleness(lag):
    raw=aggregates()
    when=raw.timestamp.iloc[10]
    out=align_surface_context(targets([when]),raw,lag_minutes=lag)
    assert out.option_surface_available.iloc[0]
    assert out.options_source_timestamp.iloc[0]==when-pd.Timedelta(minutes=lag)
    raw=raw[raw.timestamp!=when-pd.Timedelta(minutes=lag)]
    out=align_surface_context(targets([when]),raw,lag_minutes=lag)
    assert out.options_source_timestamp.iloc[0]==when-pd.Timedelta(minutes=lag+1)
    raw=raw[raw.timestamp!=when-pd.Timedelta(minutes=lag+1)]
    assert not align_surface_context(targets([when]),raw,lag_minutes=lag).option_surface_available.iloc[0]


def test_same_minute_is_never_used():
    raw=aggregates()
    target=targets([raw.timestamp.iloc[10]])
    base=align_surface_context(target,raw)
    raw.loc[10,'otm_call_iv']=299.
    pd.testing.assert_frame_equal(base,align_surface_context(target,raw))


def test_invalid_latest_snapshot_does_not_fall_back():
    raw=aggregates()
    raw.loc[9,'valid_rows']=21
    out=align_surface_context(targets([raw.timestamp.iloc[10]]),raw)
    assert out.options_source_timestamp.iloc[0]==raw.timestamp.iloc[9]
    assert not out.option_surface_available.iloc[0]
    assert out[SURFACE_FEATURES].isna().all().all()


@pytest.mark.parametrize('field,value',[('expiry_date','2023-01-12'),('atm_strike',18050.),
                                      ('strike_grid','different-actual-strike-grid')])
def test_contract_change_blocks_five_minute_difference(field,value):
    raw=aggregates()
    raw.loc[8,field]=value
    out=finalize_snapshots(raw)
    assert out.valid_level.iloc[8]
    assert not out.valid_snapshot.iloc[8]
    assert np.isnan(out[SURFACE_FEATURES[2]].iloc[8])


@pytest.mark.parametrize('field,value',[('atm_call_iv',0),('atm_put_iv',301),('spot_max',18011.),
                                      ('paired_strikes',10),('regular_grid',False),('otm_put_valid',2)])
def test_invalid_surface_contract_rejected(field,value):
    raw=aggregates()
    raw.loc[8,field]=value
    assert not finalize_snapshots(raw).valid_snapshot.iloc[8]


def test_missing_five_minute_reference_is_not_filled():
    raw=aggregates().drop(index=3)
    out=finalize_snapshots(raw)
    row=out[out.timestamp==pd.Timestamp('2023-01-02 10:08',tz='Asia/Kolkata')].iloc[0]
    assert not row.valid_snapshot


def test_cutoff_and_invalid_lag_rejected():
    raw=aggregates()
    with pytest.raises(ValueError,match='2020-2025'):
        align_surface_context(targets([pd.Timestamp('2026-01-01',tz='Asia/Kolkata')]),raw)
    raw.loc[15,'timestamp']=pd.Timestamp('2026-01-01',tz='Asia/Kolkata')
    with pytest.raises(ValueError,match='2020-2025'):
        finalize_snapshots(raw)
    with pytest.raises(ValueError,match='Predeclared'):
        align_surface_context(targets(aggregates().timestamp),aggregates(),lag_minutes=0)


def test_next_session_does_not_reuse_previous_day():
    raw=aggregates()
    out=align_surface_context(targets([pd.Timestamp('2023-01-03 09:16',tz='Asia/Kolkata')]),raw)
    assert not out.option_surface_available.iloc[0]


def test_level_only_alignment_does_not_require_contract_change_feature():
    raw=aggregates()
    raw.loc[9,'atm_strike']=18050.
    target=targets([raw.timestamp.iloc[10]])
    assert not align_surface_context(target,raw).option_surface_available.iloc[0]
    levels=align_surface_context(target,raw,include_change=False)
    assert levels.option_surface_available.iloc[0]
    assert levels[SURFACE_FEATURES[:2]].notna().all().all()
    assert levels[SURFACE_FEATURES[2]].isna().all()


def test_off_minute_and_after_close_targets_are_unavailable():
    raw=aggregates()
    bad=targets([raw.timestamp.iloc[10]+pd.Timedelta(seconds=30)])
    assert not align_surface_context(bad,raw,include_change=False).option_surface_available.iloc[0]
    raw.timestamp=raw.timestamp+pd.Timedelta(hours=5,minutes=14)
    bad=targets([pd.Timestamp('2023-01-02 15:30',tz='Asia/Kolkata')])
    assert not align_surface_context(bad,raw,include_change=False).option_surface_available.iloc[0]


def test_cache_derived_feature_integrity(tmp_path):
    import hashlib
    import json
    import joblib
    from research.option_surface_20261104.context import QUERY,VERSION,IV_CEILING,extract_context
    cached=finalize_snapshots(aggregates())
    path=tmp_path/'surface_snapshots.joblib'
    meta={'version':VERSION,'features':SURFACE_FEATURES,'iv_ceiling_percent':IV_CEILING,
          'query_sha256':hashlib.sha256(QUERY.encode()).hexdigest()}
    joblib.dump(cached,path)
    meta['cache_sha256']=hashlib.sha256(path.read_bytes()).hexdigest()
    (tmp_path/'surface_snapshots.json').write_text(json.dumps(meta))
    pd.testing.assert_frame_equal(extract_context(tmp_path)[0],cached)
    cached.loc[9,SURFACE_FEATURES[0]]=0.99
    joblib.dump(cached,path)
    meta['cache_sha256']=hashlib.sha256(path.read_bytes()).hexdigest()
    (tmp_path/'surface_snapshots.json').write_text(json.dumps(meta))
    with pytest.raises(AssertionError):
        extract_context(tmp_path)
