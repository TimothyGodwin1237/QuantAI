"""Fixed, matched continuation learners for the isolated actionable study."""
from dataclasses import asdict
import numpy as np
import pandas as pd
import xgboost as xgb
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import brier_score_loss, log_loss, balanced_accuracy_score
from sklearn.utils.class_weight import compute_sample_weight

from entry_ai.training.classifiers import EntryClassifiers

PARAMS = dict(objective='binary:logistic', tree_method='hist', n_jobs=1,
    random_state=42, max_depth=3, n_estimators=180, learning_rate=.04,
    min_child_weight=20, subsample=.7, colsample_bytree=.7, reg_lambda=20, reg_alpha=2)
STAGE2_PARAMS = dict(PARAMS, min_child_weight=100, reg_lambda=60,
    reg_alpha=5, subsample=.65, colsample_bytree=.5)


def fit_binary(X, target, params):
    target = np.asarray(target, int)
    if set(np.unique(target)) != {0, 1} or not np.isfinite(X.to_numpy(float)).all():
        raise ValueError('Fitting requires finite features and both target classes')
    weights = compute_sample_weight('balanced', target)
    model = xgb.XGBClassifier(**params)
    model.fit(X, target, sample_weight=weights)
    info = {'rows':len(target),'class_counts':np.bincount(target,minlength=2).tolist(),
        'class_weights':[float(weights[target==side][0]) for side in (0,1)],'parameters':params}
    return model, info


def calibrate(scores, target, times, stage, *, refit_on_audit=True):
    """Production calibration semantics on H1 instead of the 2024 full year.

    Jan-Mar mapping / Apr-Jun audit with 30-minute label purge. Stage1 natural
    prior sigmoid requires improved losses AND non-degraded >.5 balanced
    accuracy. Stage2 fixed-slope balanced intercept cannot manufacture AUC.
    """
    scores, target = np.asarray(scores,float), np.asarray(target,int)
    times = pd.DatetimeIndex(pd.to_datetime(times,utc=True))
    local = times.tz_convert('Asia/Kolkata')
    if len(times)==0 or len(np.unique(local.year))!=1 or local.year[0]>=2026 or (local.month>6).any():
        raise ValueError('Calibration must be a single pre-2026 H1 reserve')
    year=int(local.year[0]); boundary=pd.Timestamp(f'{year}-04-01',tz='Asia/Kolkata')
    end=pd.Timestamp(f'{year}-07-01',tz='Asia/Kolkata')
    if ((times+pd.Timedelta(minutes=30))>=end).any():
        raise ValueError('Calibration label horizon crosses reserve')
    mapping=np.asarray(times+pd.Timedelta(minutes=30)<boundary)
    audit=np.asarray(times>=boundary)
    info={'method':'identity','rows':len(times),'mapping_fit_rows':int(mapping.sum()),
        'audit_rows':int(audit.sum()),'audit_start':boundary.isoformat(),'purge_minutes':30,
        'first_timestamp':times[0].isoformat(),'last_timestamp':times[-1].isoformat()}
    if min(mapping.sum(),audit.sum())<100 or any(len(np.unique(target[m]))!=2 for m in (mapping,audit)):
        return info
    logits=np.log(np.clip(scores,1e-7,1-1e-7)/(1-np.clip(scores,1e-7,1-1e-7)))
    if stage=='stage2':
        offset=EntryClassifiers.balanced_logit_intercept(scores[mapping],target[mapping])
        mapped=EntryClassifiers.apply_calibration(scores[audit],dict(method='balanced_logit_offset',slope=1.,intercept=offset))
        weights=compute_sample_weight('balanced',target[audit])
        info.update(method='balanced_logit_offset',slope=1.,
            intercept=EntryClassifiers.balanced_logit_intercept(scores,target) if refit_on_audit else offset,mapping_intercept=offset,
            raw_brier=brier_score_loss(target[audit],scores[audit],sample_weight=weights),
            mapped_brier=brier_score_loss(target[audit],mapped,sample_weight=weights),
            raw_log_loss=log_loss(target[audit],scores[audit],sample_weight=weights),
            mapped_log_loss=log_loss(target[audit],mapped,sample_weight=weights))
        return info
    model=LogisticRegression(C=1.,solver='lbfgs').fit(logits[mapping,None],target[mapping])
    mapped=model.predict_proba(logits[audit,None])[:,1]
    raw_ba=balanced_accuracy_score(target[audit],scores[audit]>=.5)
    mapped_ba=balanced_accuracy_score(target[audit],mapped>=.5)
    info.update(raw_brier=brier_score_loss(target[audit],scores[audit]),mapped_brier=brier_score_loss(target[audit],mapped),
        raw_log_loss=log_loss(target[audit],scores[audit]),mapped_log_loss=log_loss(target[audit],mapped),
        raw_balanced_accuracy=raw_ba,mapped_balanced_accuracy=mapped_ba)
    if (model.coef_[0,0]>0 and info['mapped_brier']<info['raw_brier']
            and info['mapped_log_loss']<info['raw_log_loss'] and mapped_ba>=raw_ba and mapped_ba>.5):
        if refit_on_audit:
            model.fit(logits[:,None],target)
        if model.coef_[0,0]>0:
            info.update(method='sigmoid',slope=float(model.coef_[0,0]),intercept=float(model.intercept_[0]))
    return info


def policy_candidates(move, call, native, context, strict):
    from entry_ai.decision.classification_policy import ConfidencePolicy
    side=context.price_action_side.to_numpy()
    bullish=call[native & (side==0)]; bearish=1-call[native & (side==1)]
    if min(len(bullish),len(bearish))<30:
        raise ValueError('Insufficient prior selection population for directional quantiles')
    records=[]
    for move_floor in (.5,.6):
        for quantile in (0.,.5,.75,.9):
            policy=ConfidencePolicy(move_floor,max(.55,float(np.quantile(bullish,quantile))),
                max(.55,float(np.quantile(bearish,quantile))),minimum_direction_margin=.1,
                cooldown_bars=24,reversal_cooldown_bars=24,confirmation_bars=1,
                direction_source='price_action',minimum_price_strength=.75,
                require_setup_event=strict, require_structural_alignment=strict,
                block_chop_windows=strict,max_extension_from_vwap_atr=6. if strict else None,
                max_consecutive_bars=6 if strict else None)
            records.append({'policy':asdict(policy),'quantile':quantile,
                'bullish_quantile_rows':len(bullish),'bearish_quantile_rows':len(bearish)})
    return records


def selection_rank(metrics, sessions):
    """Prior-period ranking; failed candidates remain explicit diagnostics."""
    n=metrics['signal_count']; sides=metrics['signal_counts']; resolved=metrics['resolved_signal_count']
    mean=n/sessions if sessions else 0.
    support=resolved>=100 and n>0 and min(sides.values())>=.15*n
    coverage=2<=mean<=3
    quality=metrics['strict_directional_precision']>=.55 and (metrics['resolved_directional_precision'] or 0)>=.8
    lower=(metrics['strict_precision_wilson_95'] or [0])[0]
    return (quality and support and coverage, support and coverage, support,
            lower, metrics['strict_directional_precision'], -abs(mean-2.5))
