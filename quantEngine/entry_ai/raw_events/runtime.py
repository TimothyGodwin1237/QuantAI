"""Frozen development model adapter for Strategy Monitor's candle transport."""
from pathlib import Path
from dataclasses import asdict
import numpy as np
import pandas as pd
from entry_ai.artifacts import digest
from .candles import CandleHistory
from .common import read
from .workflow_verify import frozen_integrity
from .workflow_data import read_market, stamp, regenerate_features_with_audit
from .preprocessing import LEGACY,resolve_version
from .options_context import QUERY, finalize_snapshots
from .prediction import load_models,predict_frame

class DevelopmentPipeline(CandleHistory):
    """No training or retrospective labels. Same predictor as frozen replay."""
    def __init__(self,directory,seed):
        self.directory=Path(directory).resolve()
        dataset=frozen_integrity(self.directory)
        self.preprocessing_version=resolve_version(read(dataset/'dataset.json'))
        manifest=read(self.directory/'manifest.json')
        receipt=read(self.directory/'verification.json')
        if (manifest['architecture']!='raw_event_v2' or not receipt['verification_passed']
                or not all(receipt['checks'].values())
                or manifest['verification_sha256']!=digest(self.directory/'verification.json')
                or manifest['freeze_sha256']!=digest(self.directory/'freeze.json')
                or manifest['metadata_sha256']!=digest(self.directory/'metadata.json')):
            raise ValueError('Model lacks valid independent verification')
        self.start=stamp(manifest['supported_replay']['from_date'])
        self.stop=stamp(manifest['supported_replay']['to_date'])+pd.Timedelta(days=1)
        self.models=load_models(self.directory)
        self.run_id=manifest['run_id'];self.history=[];self.last_timestamp=None
        self.snapshots=None;self.options_until=None
        self.replay_start=None
        self.append(seed)

    def process_closed_candles(self,rows):
        if not rows:return []
        for row in rows:
            value=pd.Timestamp(row['timestamp'])
            if value.tzinfo is None or not self.start<=value<self.stop:
                raise ValueError('Requested replay date is outside the model supported range')
        incoming=self.append(rows)
        if self.replay_start is None:self.replay_start=incoming[0]['timestamp']
        features,sessions,_,_,_,preprocessing=regenerate_features_with_audit(
            pd.DataFrame(self.history),preprocessing_version=self.preprocessing_version,show_progress=False)
        rejected_sources={pd.Timestamp(item['timestamp']):item['reasons'] for item in preprocessing['rejected_rows']}
        lookup={}
        if not features.empty:
            start=incoming[0]['timestamp']-pd.Timedelta(minutes=2) if self.options_until is None else self.options_until
            stop=incoming[-1]['timestamp']+pd.Timedelta(minutes=1)
            # Fetch only the elapsed prefix. Never use a future option snapshot.
            additions=read_market(start,stop,QUERY,allow_empty=True)
            additions=finalize_snapshots(additions,cutoff=self.stop)
            self.snapshots=additions if self.snapshots is None else pd.concat([self.snapshots,additions],ignore_index=True)
            self.options_until=stop
            table,context,relative,native,options=predict_frame(features,sessions,self.snapshots,self.models,
                start=self.replay_start,stop=self.stop)
            lookup={row.timestamp:row for row in table.itertuples(index=False)}
        outputs=[];fit=self.models[2]
        for row in incoming:
            ts=row['timestamp'];record=lookup.get(ts);ready=record is not None and record.native_candidate
            signal=['CALL','PUT','NO_TRADE'][int(record.actionable_event)] if record is not None else 'NO_TRADE'
            move=float(record.move_score) if ready else None;call=float(record.call_score) if ready else None
            excluded=rejected_sources.get(ts,[])
            reason='EXCLUDED_FEATURE_SOURCE' if excluded else (str(record.reason) if ready else 'INELIGIBLE_RAW_EVENT_OR_MISSING_CONTEXT')
            trace={'input_timestamp':ts.isoformat(),'input':{k:v.isoformat() if isinstance(v,pd.Timestamp) else v for k,v in row.items()},
                'feature_generation':{'status':'excluded' if excluded else 'ready' if ready else 'ineligible'},
                'stage1':{'status':'executed' if ready else 'skipped','output':[move] if ready else None},
                'stage2':{'status':'executed' if ready else 'skipped','output':[call] if ready else None,
                    'learner_target':'SETUP_CONTINUATION','direction_architecture':'raw_event_v2','output_class':'CALL'},
                'policy':{'parameters':asdict(self.models[3]),'reason':reason,'output':[int(record.actionable_event)] if record is not None else [2]},
                'final_signal':signal,'final_signal_source':'raw_event_confidence_decisions'}
            if self.preprocessing_version!=LEGACY:
                trace['source_eligibility']={'preprocessing_version':self.preprocessing_version,
                    'status':'excluded' if excluded else 'eligible','reasons':excluded}
            if record is not None:
                p=int(record.position)
                trace['feature_generation'].update(
                    model_input_features={k:float(features.iloc[p][k]) if np.isfinite(features.iloc[p][k]) else None for k in fit['move_features']},
                    direction_input_features={k:float(relative.iloc[p][k]) if np.isfinite(relative.iloc[p][k]) else None for k in fit['direction_features']},
                    candidate_eligible=bool(ready),research_event_side=int(record.candidate_side),
                    lagged_option_context_available=bool(options.option_context_available.iloc[p]),
                    options_source_timestamp=None if pd.isna(options.options_source_timestamp.iloc[p]) else options.options_source_timestamp.iloc[p].isoformat())
            item={k:row[k] for k in ('open','high','low','close','volume','symbol')}
            item.update(timestamp=ts.isoformat(),as_of=(ts+pd.Timedelta(minutes=1)).isoformat(),ai_signal=signal,
                move_score=move,call_score=call,put_score=None if call is None else 1-call,reason=reason,
                signal_source='RAW_EVENT_PIPELINE',model_name=self.run_id,pipeline_trace=trace)
            outputs.append(item)
        return outputs
