import asyncio
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import logging

import pandas as pd

from .analytics import metrics
from .engine import STRATEGY_VERSION, RuleState, generate, score
from .market import bounds
from .schemas import Rules

log=logging.getLogger(__name__)


class Jobs:
    def __init__(self,store,market):
        self.store=store;self.market=market;self.pool=ThreadPoolExecutor(max_workers=1,thread_name_prefix='rule-backtest')

    def recover(self):
        # Results are session memory only; no historical job/state writes.
        return None

    def submit(self,request):
        record,new=self.store.start_run(request,STRATEGY_VERSION)
        if new:self.pool.submit(self.execute,record['id'])
        return record

    def execute(self,ident):
        try:
            r=self.store.get_run(ident);config=Rules.model_validate(r['snapshot']['parameters'])
            self.store.set_run(ident,status='running',progress=.05)
            start,end=bounds(r['from_date'],r['to_date'])
            raw=self.market.load(start,end,config)
            if raw.empty:raise ValueError('No NIFTY candles in this range')
            self.store.set_run(ident,progress=.3)
            observed=min(pd.Timestamp.now(tz='UTC'),end)
            records,quality=generate(raw,config,start,end,observed_at=observed)
            if not records:raise ValueError('No completed regular-session aggregate candles in this range')
            self.store.set_run(ident,progress=.65)
            # This distinct pass attaches outcomes only after signals are frozen in memory.
            scored=score(records,raw,observed_at=observed)
            result=metrics(scored);result['data_quality']=quality
            result['observation_cutoff']=observed.isoformat()
            result['evaluation_design']='User-selected historical research; not an untouched-test claim.'
            result['signal_price']='Last1-minute close of completed aggregate; target exact1-minute close at as_of+horizon.'
            self.store.save_predictions(ident,r['snapshot'],STRATEGY_VERSION,scored)
            self.store.set_run(ident,status='completed',progress=1.,metrics=result,completed_at=datetime.now(timezone.utc))
        except Exception as exc:
            log.exception('Backtest failed: %s',ident)
            self.store.set_run(ident,status='failed',error=str(exc) if isinstance(exc,ValueError) else 'Backtest failed; check backend logs.',completed_at=datetime.now(timezone.utc))

    def close(self):self.pool.shutdown(wait=True,cancel_futures=False)


class Live:
    """Poll source candles; shared batch functions, session-local dedup/cooldown.

    Bootstrap records the latest known source time without pretending old prices
    are live. New active settings apply only at a boundary of their own timeframe.
    """
    def __init__(self,store,market,clock=None):
        self.store=store;self.market=market;self.status={'state':'starting','current':None};self.running=True
        self.clock=clock or (lambda:pd.Timestamp.now(tz='UTC'))

    def tick(self):
        latest=self.market.latest();now=self.clock()
        if latest is None:self.status={'state':'no_data','current':None};return
        latest=pd.Timestamp(latest)
        state=self.store.load_live()
        if state is None:
            state={'last_minute':latest.isoformat(),'current_config':None,'config_applied_at':None,'active_until':None}
            self.store.save_live(state)
        stale=now-latest-pd.Timedelta(minutes=1)>pd.Timedelta(minutes=3)
        self.resolve_pending(now)
        if stale:self.status={'state':'stale_database','latest_candle':latest.isoformat(),'current':state.get('latest_prediction'),'message':'No recent source candle. This service does not collect broker data.'};return
        desired=self.store.get_config(active=True);config=Rules.model_validate(desired['parameters'])
        t=latest+pd.Timedelta(minutes=1);local=t.tz_convert('Asia/Kolkata');minute=local.hour*60+local.minute-555
        desired_id=(desired['id'],desired['version'])
        current=state.get('current_config')
        if not current or (current['id'],current['version'])!=desired_id:
            # Apply a new snapshot at a complete selected-timeframe boundary.
            if minute>0 and minute<=375 and t.second==0 and t.microsecond==0 and minute%int(config.candle_timeframe[:-1])==0:
                from .schemas import ConfigView
                current=ConfigView.model_validate(desired).model_dump(mode='json');state['current_config']=current;state['config_applied_at']=t.isoformat()
                # Never carry a pending level across different rule snapshots.
                state.pop('rule_state',None)
                self.store.save_live(state)
            elif current:config=Rules.model_validate(current['parameters'])
        if not current:
            self.status={'state':'waiting_config_boundary','latest_candle':latest.isoformat(),'current':None};return
        if latest<=pd.Timestamp(state['last_minute']):self.status={**self.status,'state':'waiting_candle'};return
        config=Rules.model_validate(current['parameters'])
        start=local.normalize();end=start+pd.Timedelta(days=1)
        raw=self.market.load(start,min(now,end),config)
        decision_start=max(pd.Timestamp(state['last_minute'])+pd.Timedelta(minutes=1,microseconds=1),pd.Timestamp(state['config_applied_at']))
        cooldown=RuleState.restore(state.get('rule_state') or {'active_until':state.get('active_until')})
        records,_=generate(raw,config,decision_start,t+pd.Timedelta(microseconds=1),observed_at=t,state=cooldown)
        self.store.save_predictions('live',current,STRATEGY_VERSION,records)
        if records:state['latest_prediction']={**records[-1],'config_id':current['id'],'config_version':current['version']}
        state['last_minute']=latest.isoformat();state['active_until']=cooldown.active_until.isoformat() if cooldown.active_until else None
        state['rule_state']=cooldown.snapshot()
        self.store.save_live(state);self.status={'state':'monitoring','latest_candle':latest.isoformat(),'current':state.get('latest_prediction'),'applied_config':current['id'],'applied_version':current['version']}

    def resolve_pending(self,now):
        pending=self.store.pending_live(now.to_pydatetime())
        if not pending:return
        first=min(pd.Timestamp(x['as_of']) for _,x in pending)
        last=max(pd.Timestamp(x['target_timestamp']) for _,x in pending)
        raw=self.market.load(first,last)
        for (key,old),r in zip(pending,score([x for _,x in pending],raw,now)):
            if r['outcome']=='unavailable' and now-pd.Timestamp(old['target_timestamp'])<pd.Timedelta(minutes=3):continue
            self.store.resolve_live(key,r)

    async def loop(self):
        while self.running:
            try:await asyncio.to_thread(self.tick)
            except Exception:
                log.exception('Live polling failed');self.status={'state':'error','message':'Live polling failed; check backend logs.'}
            await asyncio.sleep(2)
