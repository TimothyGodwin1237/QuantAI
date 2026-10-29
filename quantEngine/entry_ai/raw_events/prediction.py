"""Shared label-free inference for offline transport and frozen evaluation."""
from pathlib import Path
import numpy as np
import pandas as pd
import xgboost as xgb
from entry_ai.evaluation.actionable import regular_session_mask, deduplicate_actionable_events
from entry_ai.features.classification import MODEL_INPUT_FEATURES
from entry_ai.decision.classification_policy import ConfidencePolicy, confidence_decisions
from .common import read
from .options_context import align_options_context
from .events import cusum_events
from .core import representation, scores

def load_models(directory):
    models=[]
    for name in ('stage1','stage2'):
        model=xgb.XGBClassifier();model.load_model(Path(directory)/f'{name}.json');models.append(model)
    return *models,read(Path(directory)/'fit.json'),ConfidencePolicy(**read(Path(directory)/'frozen_selection.json')['policy'])

def predict_frame(frame, sessions, snapshots, models, *, start, stop):
    """Causal transforms may be vectorized; decisions/cooldown are ordered.

    No labels, saved predictions, fitting or outcome-conditioned filtering enters
    this function. Prefix invariance is tested against one-candle replay.
    """
    times=pd.DatetimeIndex(pd.to_datetime(frame.timestamp,utc=True))
    local=times.tz_convert('Asia/Kolkata');minute=local.hour*60+local.minute
    regular=regular_session_mask(frame.timestamp)
    options=align_options_context(frame,snapshots,cutoff=stop)
    available=(np.isfinite(frame[MODEL_INPUT_FEATURES].to_numpy(float)).all(axis=1)
        & options.option_context_available.to_numpy(bool) & regular & (minute>=570) & (minute<=899))
    raw,_=cusum_events(frame)
    context,relative,columns,native=representation(frame,options,available,raw,'raw_cusum')
    p=np.flatnonzero(regular&(times>=start)&(times<stop))
    m1,m2,info,policy=models
    move,call,r1,r2=scores(frame,relative,columns,native,context,p,m1,m2,info)
    decisions,reasons,trace=confidence_decisions(move,call,p,np.asarray(sessions)[p],policy,
        context=context.iloc[p],return_trace=True)
    events,_=deduplicate_actionable_events(times[p],decisions,horizon_bars=24)
    table=pd.DataFrame(dict(position=p,timestamp=times[p],as_of=times[p]+pd.Timedelta(minutes=1),
        move_score=move,call_score=call,raw_move_score=r1,raw_call_score=r2,
        raw_qualified=trace['raw_qualified_decisions'],decision=decisions,actionable_event=events,
        native_candidate=native[p],candidate_side=raw[p],causal_side=context.price_action_side.to_numpy()[p],reason=reasons))
    return table,context,relative,native,options
