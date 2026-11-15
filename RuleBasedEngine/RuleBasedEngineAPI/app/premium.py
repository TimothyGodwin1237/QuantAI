"""Strategy Monitor's deterministic premium what-if assumptions, independent of signals.

One cash-funded ATM lot, next minute open, no overlapping positions. These
calculations never change rules, configuration, direction metrics or market data.
"""
from hashlib import sha256
import json
import math
from pathlib import Path
from typing import Literal

import pandas as pd
from pydantic import BaseModel,ConfigDict,Field,model_validator

from .market import TZ

LOT=65
CAPITAL=50000


class Risk(BaseModel):
    model_config=ConfigDict(extra='forbid',allow_inf_nan=False)
    mode:Literal['amount','percent']='amount'
    target:float=Field(default=10,gt=0)
    stop:float=Field(default=5,gt=0)

    @model_validator(mode='after')
    def valid(self):
        if self.mode=='percent' and self.stop>=100:raise ValueError('Percentage SL must be below 100%')
        return self


class TradeRequest(BaseModel):
    model_config=ConfigDict(extra='forbid')
    run_id:str
    as_of:str
    settings:Risk=Field(default_factory=Risk)
    option_type:Literal['CALL','PUT']|None=None
    strike:int|None=Field(default=None,gt=0)
    expiry_date:str|None=None

    @model_validator(mode='after')
    def selected_contract(self):
        values=(self.option_type,self.strike,self.expiry_date)
        if any(v is not None for v in values):
            if not all(v is not None for v in values):
                raise ValueError('Selected contract requires option_type, strike and expiry_date')
            if self.strike%50:raise ValueError('Select a valid NIFTY strike')
            from datetime import date
            date.fromisoformat(self.expiry_date)
        return self


def rounded(n):return math.floor(n*100+.5)/100
def local_day(at):return str(pd.Timestamp(at).tz_convert(TZ).date())


def replay_signals(records):
    # A rule decision can close a 5/15/30m bar. Anchor expiry to its LAST
    # completed 1m candle, not the aggregate opening time. Entry stays as_of.
    return [{'timestamp':(pd.Timestamp(r['as_of'])-pd.Timedelta(minutes=1)).isoformat(),
             'as_of':r['as_of'],'close':r['price'],'ai_signal':r['signal']}
            for r in sorted(records,key=lambda x:x['as_of']) if r['signal'] in ('CALL','PUT')]


def charges(price,side,date):
    turnover=price*LOT;brokerage=20
    exchange=turnover*.000495;sebi=turnover*.000001
    gst=.18*(brokerage+exchange+sebi)
    stamp=turnover*.00003 if side=='buy' else 0
    stt=turnover*(.001 if date<'2026-04-01' else .0015) if side=='sell' else 0
    return dict(brokerage=brokerage,exchange=exchange,sebi=sebi,gst=gst,stamp=stamp,stt=stt,
                total=brokerage+exchange+sebi+gst+stamp+stt)


def valid_bar(b):
    return bool(b and all(isinstance(b.get(k),(int,float)) and math.isfinite(b[k]) for k in ('open','high','low','close','volume'))
                and b['low']>0 and b['high']>=max(b['open'],b['close']) and b['low']<=min(b['open'],b['close']) and b['volume']>0)


def exit_trade(rows,entry_time,ambiguity='stop_first',settings=None):
    risk=Risk.model_validate(settings or {})
    start=pd.Timestamp(entry_time);deadline=pd.Timestamp(local_day(start)+'T15:20:00+05:30')
    if not rows or not valid_bar(rows[0]) or pd.Timestamp(rows[0]['timestamp'])!=start:return {'missing_entry':True}
    entry=rows[0]['open'];target_amount=entry*risk.target/100 if risk.mode=='percent' else risk.target
    stop_amount=entry*risk.stop/100 if risk.mode=='percent' else risk.stop
    target=entry+target_amount;stop=max(0,entry-stop_amount)
    for i,b in enumerate(rows):
        at=pd.Timestamp(b['timestamp'])
        if at!=start+pd.Timedelta(minutes=i) or not valid_bar(b) or (i+1<len(rows) and pd.Timestamp(rows[i+1]['timestamp'])==at):
            return {'unresolved':True,'entry':entry,'at':(start+pd.Timedelta(minutes=i)).isoformat(),'reason':'MISSING_DUPLICATE_OR_INVALID_CONTRACT_BAR'}
        price=None;reason=None;ambiguous=False
        if b['open']<=stop:price=b['open'];reason='SL_GAP'
        elif b['open']>=target:price=target;reason='TP'
        elif at>=deadline:price=b['open'];reason='TIME_EXIT'
        elif b['low']<=stop and b['high']>=target:
            ambiguous=True;price=stop if ambiguity=='stop_first' else target;reason='SL' if ambiguity=='stop_first' else 'TP'
        elif b['low']<=stop:price=stop;reason='SL'
        elif b['high']>=target:price=target;reason='TP'
        if price is not None:return {'entry':entry,'exit':price,'reason':reason,'ambiguous':ambiguous,'exit_time':at.isoformat(),
            'available_after':(at+pd.Timedelta(minutes=1)).isoformat(),'target_price':target,'stop_price':stop,
            'target_amount':target_amount,'stop_amount':entry-stop}
    return {'unresolved':True,'entry':entry,'reason':'CONTRACT_ENDS_BEFORE_EXIT','at':rows[-1]['timestamp']}


def simulate(signals,period,load_contract,settings=None,progress=None,cancelled=None):
    risk=Risk.model_validate(settings or {})
    if not ('2026-01-01'<=period['from_date']<=period['to_date']<='2026-12-31'):
        raise ValueError('Premium calculation supports 2026 only, matching Strategy Monitor\'s verified 65-unit lot assumption. Candle replay supports other years.')
    cache={};scenarios=[]
    for ambiguity in ('stop_first','target_first'):
        balance=CAPITAL;busy_until=None;halted=None;trades=[];skipped=[]
        for i,s in enumerate(signals):
            if cancelled and cancelled():raise ValueError('Calculation cancelled')
            at=pd.Timestamp(s['as_of']);date=local_day(at)
            if not(period['from_date']<=date<=period['to_date']) or at!=pd.Timestamp(s['timestamp'])+pd.Timedelta(minutes=1) or s['ai_signal'] not in ('CALL','PUT'):
                raise ValueError('Invalid replay signal timing')
            if progress:progress({'scenario':ambiguity,'processed':i+1,'total':len(signals)})
            if busy_until is not None and at<busy_until:skipped.append({'timestamp':s['timestamp'],'reason':'POSITION_OPEN'});continue
            if at>=pd.Timestamp(date+'T15:20:00+05:30'):skipped.append({'timestamp':s['timestamp'],'reason':'ENTRY_AFTER_CUTOFF'});continue
            key=(s['timestamp'],s['ai_signal'])
            if key not in cache:cache[key]=load_contract(s)
            data=cache[key];result=exit_trade(data['rows'],s['as_of'],ambiguity,risk.model_dump())
            if result.get('missing_entry'):skipped.append({'timestamp':s['timestamp'],'reason':'MISSING_ENTRY_QUOTE'});continue
            buy=charges(result['entry'],'buy',date)
            if result['entry']*LOT+buy['total']>balance:skipped.append({'timestamp':s['timestamp'],'reason':'INSUFFICIENT_CASH'});continue
            if result.get('unresolved'):halted={**result,'signal':s,'contract':{'strike':data['strike'],'expiry':data['expiry']}};break
            sell=charges(result['exit'],'sell',date);gross=rounded((result['exit']-result['entry'])*LOT);fees=rounded(buy['total']+sell['total'])
            balance=rounded(balance+gross-fees);busy_until=pd.Timestamp(result['available_after'])
            trades.append({'signal_time':s['timestamp'],'entry_time':s['as_of'],'side':s['ai_signal'],'strike':data['strike'],'expiry':data['expiry'],
                **result,'gross':gross,'fees':fees,'net':rounded(gross-fees),'balance':balance,'charges':{'buy':buy,'sell':sell}})
        monthly=[];rolling=CAPITAL
        for month in pd.period_range(period['from_date'],period['to_date'],freq='M'):
            month=str(month);selected=[t for t in trades if local_day(t['entry_time']).startswith(month)]
            gross=rounded(sum(t['gross'] for t in selected));fees=rounded(sum(t['fees'] for t in selected))
            incomplete=bool(halted and local_day(halted['signal']['timestamp'])[:7]<=month)
            opening=rolling;rolling=rounded(rolling+gross-fees)
            monthly.append(dict(month=month,trades=len(selected),tp=sum(t['reason']=='TP' for t in selected),
                sl=sum(t['reason'].startswith('SL') for t in selected),time_exits=sum(t['reason']=='TIME_EXIT' for t in selected),
                ambiguous=sum(t['ambiguous'] for t in selected),gross=gross,fees=fees,net=rounded(gross-fees),
                opening=None if incomplete else opening,closing=None if incomplete else rolling,incomplete=incomplete))
        scenarios.append(dict(ambiguity=ambiguity,status='incomplete' if halted else 'complete',ending_balance=None if halted else balance,
                              trades=trades,skipped=skipped,halted=halted,monthly=monthly))
    return {'range':period,'signals':len(signals),'signals_sha256':sha256(json.dumps(signals,sort_keys=True).encode()).hexdigest(),
        'simulator_sha256':sha256(Path(__file__).read_bytes()).hexdigest(),'initial_capital':CAPITAL,'lot_size':LOT,
        'target':risk.target,'stop':risk.stop,'settings':risk.model_dump(),'scenarios':scenarios,
        'assumptions':['Historical what-if only; direction correctness does not imply option profitability.',
            '65 units/lot; nearest weekly ATM observed at the last closed 1m signal bar; next-minute open entry.',
            'One cash-funded position at a time; fixed contract; 15:20 IST time exit. No slippage or bid/ask model.',
            'Both stop-first and target-first assumptions shown when OHLC cannot resolve intraminute ordering.',
            'Estimated fees copied from Strategy Monitor: Rs20/order, exchange0.0495%, SEBI0.0001%, GST18%, buy stamp0.003%. Historical tariff not independently verified.',
            'Sell STT0.10% Jan-Mar2026,0.15% from April; no buy STT. Ledger rounds each completed trade.',
            'Missing entries are skipped; missing/invalid held-contract quotes halt accounting with unavailable subsequent balances.'],
        'sources':['https://nsearchives.nseindia.com/content/circulars/FAOP70616.pdf',
                   'https://nsearchives.nseindia.com/content/circulars/FATAX73524.pdf','https://dhan.co/pricing/']}
