import numpy as np
import pandas as pd
from entry_ai.raw_events.events import cusum_events, expansion_labels


def frame(size=80):
    close=100*np.exp(np.arange(size)*.001)
    return pd.DataFrame({'timestamp':pd.date_range('2023-01-02T03:45Z',periods=size,freq='min'),
        'close':close,'high':close*1.0001,'low':close*.9999,'atr_pct':.001})


def test_cusum_is_prefix_causal_and_uses_prior_atr():
    data=frame()
    raw,spaced=cusum_events(data)
    assert raw[3]==0 and spaced[3]==0
    assert np.diff(np.flatnonzero(spaced!=2)).min()>=24
    for length in (5,25,60):
        a,b=cusum_events(data.iloc[:length])
        np.testing.assert_array_equal(a,raw[:length]);np.testing.assert_array_equal(b,spaced[:length])
    changed=data.copy();changed.loc[3,'atr_pct']=100
    assert cusum_events(changed)[0][3]==raw[3]


def test_gaps_reset_cusum_and_nonregular_rows_cannot_trigger():
    data=frame(12);data.loc[2:,'timestamp']+=pd.Timedelta(minutes=3)
    raw,_=cusum_events(data)
    assert raw[3]==2 and raw[5]==0
    data.timestamp+=pd.Timedelta(hours=7)
    assert np.all(cusum_events(data)[0]==2)


def test_expansion_is_supervised_complete_session_only():
    data=frame();sessions=pd.Series(np.zeros(len(data)))
    labels=expansion_labels(data,sessions)
    assert labels[0]==1 and np.all(labels[-30:]==-1)
    np.testing.assert_array_equal(expansion_labels(data.iloc[:60],sessions.iloc[:60])[:30],labels[:30])
    sessions.iloc[20:]=1
    assert expansion_labels(data,sessions)[0]==-1
