import numpy as np
import pandas as pd
import pytest

from app.db import make_engine
from app.storage import Store,metadata


@pytest.fixture
def store(tmp_path):
    engine=make_engine('sqlite:///'+str(tmp_path/'test.db'));metadata.create_all(engine)
    result=Store(engine,tmp_path/'cache.json');result.ensure_default()
    yield result
    engine.dispose()


def candles(days=4):
    frames=[]
    for day in pd.bdate_range('2025-01-02',periods=days):
        t=pd.date_range(str(day.date())+' 09:15',periods=375,freq='min',tz='Asia/Kolkata').tz_convert('UTC')
        n=np.arange(375);close=24000+len(frames)*20+np.sin(n/13)*8+n*.15
        frames.append(pd.DataFrame({'timestamp':t,'open':close-.2,'high':close+1,'low':close-1,'close':close,'volume':100.}))
    return pd.concat(frames,ignore_index=True)
