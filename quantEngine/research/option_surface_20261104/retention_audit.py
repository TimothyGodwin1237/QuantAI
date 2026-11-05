"""Measure prospective feature availability without accessing target outcomes."""
import hashlib
import json
from pathlib import Path

import joblib
import pandas as pd

from .context import extract_context,align_surface_context


def digest(path):
    result=hashlib.sha256()
    with path.open('rb') as handle:
        for block in iter(lambda:handle.read(1024*1024),b''):
            result.update(block)
    return result.hexdigest()


def main():
    study=Path(__file__).parent
    output=study/'native_retention.json'
    if output.exists():
        raise FileExistsError('Preserve completed availability audit; do not repeat it')
    print('Option surface native retention audit started.')
    cache=study.parent/'directional_recovery_20261029/development.joblib'
    data=joblib.load(cache)
    # Only timestamps and the preexisting causal eligibility mask are consumed.
    # Outcome arrays in the tuple are never indexed, scored, or inspected.
    frame=data[0][['timestamp']]
    native=data[8]
    del data
    source,meta=extract_context(study)
    counts=pd.DataFrame({'year':pd.to_datetime(frame.timestamp,utc=True).dt.tz_convert('Asia/Kolkata').dt.year,
                         'native':native.astype(bool)})
    for include_change,name in [(False,'levels'),(True,'three_features')]:
        first=align_surface_context(frame,source,lag_minutes=1,include_change=include_change)
        third=align_surface_context(frame,source,lag_minutes=3,include_change=include_change)
        counts[name+'_lag1']=native&first.option_surface_available.to_numpy()
        counts[name+'_lag3']=native&third.option_surface_available.to_numpy()
        counts[name+'_matched']=counts[name+'_lag1']&counts[name+'_lag3']
    result=counts.groupby('year').sum().reset_index()
    for name in ['levels_matched','three_features_matched']:
        result[name+'_retention']=result[name]/result.native
    report={'status':'complete','client_date':'2026-11-05','outcomes_consumed':False,
            'calculation':'Preexisting causal native mask intersected with IV availability at lag1 and lag3; labels not used.',
            'coverage':result.to_dict('records'),'context_cache_sha256':meta['cache_sha256'],
            'baseline_development_cache_sha256':digest(cache),'context_source_sha256':digest(study/'context.py'),
            'audit_source_sha256':digest(Path(__file__))}
    output.write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8')
    print('Option surface native retention audit complete. Report saved:',output)


if __name__=='__main__':
    main()
