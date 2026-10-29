from dataclasses import asdict
from pathlib import Path
import numpy as np
import pandas as pd
import xgboost as xgb
from entry_ai.artifacts import ROOT, digest
from entry_ai.decision.setup_events import setup_event_mask
from entry_ai.evaluation.actionable import regular_session_mask
from entry_ai.features.classification import MOVE_FEATURES, MODEL_INPUT_FEATURES
from entry_ai.features.setup_relative import build_setup_relative, SETUP_RELATIVE_FEATURES
from entry_ai.training.classifiers import EntryClassifiers
from .common import read, atomic_json, check_hashes
from .models import PARAMS, STAGE2_PARAMS, fit_binary, calibrate
from .events import label_quality
from .options_context import OPTIONS_FEATURES

def representation(frame,options,available,cusum,variant):
    context=frame.copy()
    setup=np.ones(len(frame),bool)
    if variant=='strict':
        setup=setup_event_mask(frame,minimum_strength=.75,max_extension_from_vwap_atr=6.,max_consecutive_bars=6)
        native=setup & available
    else:
        context['price_action_side']=cusum
        context['price_action_strength']=np.where(cusum!=2,1.,0.)
        native=(cusum!=2) & available
    context['research_causal_side']=context.price_action_side
    context['research_event_trigger']=context.price_action_side.isin([0,1])
    context['research_setup_allowed']=setup
    context['research_base_available']=np.isfinite(frame[MODEL_INPUT_FEATURES].to_numpy(float)).all(axis=1)
    context['research_options_available']=options.option_context_available.to_numpy(bool)
    local=pd.to_datetime(frame.timestamp,utc=True).dt.tz_convert('Asia/Kolkata')
    minute=local.dt.hour.to_numpy()*60+local.dt.minute.to_numpy()-555
    context['research_clock_allowed']=regular_session_mask(frame.timestamp)&(minute>=15)&(minute<=344)
    relative=build_setup_relative(context)
    columns=list(SETUP_RELATIVE_FEATURES)
    if variant in ('cusum_options','cusum_large'):
        sign=np.where(context.price_action_side.to_numpy()==0,1.,-1.)
        for name in OPTIONS_FEATURES:
            column='relative_'+name;columns.append(column)
            relative[column]=sign*options[name].to_numpy(float)
    native &= np.isfinite(relative[columns].to_numpy(float)).all(axis=1)
    context.loc[~native,'price_action_side']=2
    context['price_action_strength']=context.price_action_strength.fillna(0.)
    return context,relative,columns,native


def periods(frame,regular,year):
    times=pd.DatetimeIndex(pd.to_datetime(frame.timestamp,utc=True))
    def stamp(value):return pd.Timestamp(value,tz='Asia/Kolkata')
    bounds={'fit':(stamp('2020-08-03'),stamp(f'{year-1}-01-01')),
        'cal':(stamp(f'{year-1}-01-01'),stamp(f'{year-1}-07-01')),
        'selection':(stamp(f'{year-1}-07-01'),stamp(f'{year}-01-01')),
        'evaluation':(stamp(f'{year}-01-01'),stamp(f'{year+1}-01-01'))}
    result={name:np.flatnonzero(regular & (times>=start) & (times<end)) for name,(start,end) in bounds.items()}
    # Supervised fitting/calibration never crosses boundaries; replay includes tails.
    for name in ('fit','cal'):
        values=result[name];result[name]=values[times[values]+pd.Timedelta(minutes=30)<bounds[name][1]]
    return result,bounds


def train_or_load(directory,frame,sessions,relative,columns,native,labels,large,context,parts,variant,study,
                  *, input_cache_sha256, refit_on_audit=True):
    fit_path=directory/'fit.json'
    if fit_path.exists():
        info=read(fit_path);check_hashes(directory,info['hashes'])
        check_hashes(ROOT,info['source_hashes'])
        models=[]
        for stage in ('stage1','stage2'):
            model=xgb.XGBClassifier();model.load_model(directory/f'{stage}.json');models.append(model)
        return *models,info
    directory.mkdir(parents=True,exist_ok=True)
    target1=large if variant=='cusum_large' else (labels!=2).astype(int)
    valid=(labels>=0)&(large>=0)&native
    fit=parts['fit'];fit=fit[valid[fit]];fit2=fit[labels[fit]!=2]
    cal=parts['cal'];cal=cal[valid[cal]];cal2=cal[labels[cal]!=2]
    stage1,info1=fit_binary(frame.iloc[fit][MOVE_FEATURES],target1[fit],PARAMS)
    stage2,info2=fit_binary(relative.iloc[fit2][columns],(labels[fit2]==context.price_action_side.to_numpy()[fit2]).astype(int),STAGE2_PARAMS)
    raw1=stage1.predict_proba(frame.iloc[cal][MOVE_FEATURES])[:,1]
    cont=stage2.predict_proba(relative.iloc[cal2][columns])[:,1]
    raw2=np.where(context.price_action_side.to_numpy()[cal2]==0,cont,1-cont)
    maps={'stage1':calibrate(raw1,target1[cal],frame.timestamp.iloc[cal],'stage1',refit_on_audit=refit_on_audit),
        'stage2':calibrate(raw2,(labels[cal2]==0).astype(int),frame.timestamp.iloc[cal2],'stage2',refit_on_audit=refit_on_audit)}
    for name,model in [('stage1',stage1),('stage2',stage2)]:model.save_model(directory/f'{name}.json')
    np.savez_compressed(directory/'training_positions.npz',fit=fit,fit2=fit2,cal=cal,cal2=cal2)
    sources=[Path(__file__),Path(__file__).with_name('models.py'),Path(__file__).with_name('events.py'),
        ROOT/'entry_ai/features/setup_relative.py',ROOT/'entry_ai/labeling/breakout.py',ROOT/'entry_ai/training/classifiers.py']
    info={'variant':variant,'stage1':info1,'stage2':info2,'move_features':MOVE_FEATURES,'direction_features':columns,
        'stage1_target':'large_expansion' if variant=='cusum_large' else 'primary_move','direction_target':'primary_label equals causal event side; only primary move rows',
        'calibration':maps,'input_cache_sha256':input_cache_sha256,'options_cache_sha256':read(study/'options_context.json')['cache_sha256'],
        'protocol_sha256':digest(study/'protocol.json'), 'source_hashes':{str(p.relative_to(ROOT)):digest(p) for p in sources},
        'hashes':{name:digest(directory/name) for name in ('stage1.json','stage2.json','training_positions.npz')},
        'training_label_quality':label_quality(frame,sessions,fit2,labels),
        'fit_first_timestamp':frame.timestamp.iloc[fit[0]],'fit_last_timestamp':frame.timestamp.iloc[fit[-1]],
        'cal_first_timestamp':frame.timestamp.iloc[cal[0]],'cal_last_timestamp':frame.timestamp.iloc[cal[-1]]}
    atomic_json(fit_path,info)
    return stage1,stage2,info


def scores(frame,relative,columns,native,context,positions,m1,m2,info):
    raw1=np.zeros(len(positions));raw2=np.full(len(positions),.5)
    mask=native[positions];p=positions[mask]
    if len(p):
        raw1[mask]=m1.predict_proba(frame.iloc[p][MOVE_FEATURES])[:,1]
        cont=m2.predict_proba(relative.iloc[p][columns])[:,1]
        raw2[mask]=np.where(context.price_action_side.to_numpy()[p]==0,cont,1-cont)
    move=EntryClassifiers.apply_calibration(raw1,info['calibration']['stage1'])
    call=EntryClassifiers.apply_calibration(raw2,info['calibration']['stage2'])
    move[~mask]=0.;call[~mask]=.5
    return move,call,raw1,raw2
