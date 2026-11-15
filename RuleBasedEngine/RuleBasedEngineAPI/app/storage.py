from copy import deepcopy
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from threading import RLock
from uuid import uuid4

from sqlalchemy import (Boolean, Column, DateTime, Integer, JSON, MetaData,
    String, Table, func, select, update)

from .db import ROOT
from .schemas import ConfigView, Rules

metadata = MetaData()
configs = Table('rule_based_engine_config', metadata,
    Column('id', String(36), primary_key=True), Column('name', String(80)), Column('version', Integer),
    Column('active', Boolean), Column('active_version',Integer), Column('parameters', JSON), Column('created_at', DateTime(timezone=True)), Column('updated_at', DateTime(timezone=True)))
revisions = Table('rule_based_engine_config_revision', metadata, Column('config_id',String(36),primary_key=True),
    Column('version',Integer,primary_key=True), Column('parameters',JSON), Column('name',String(80)), Column('created_at',DateTime(timezone=True)))


def now():return datetime.now(timezone.utc)


def atomic_json(path, data):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    temp=path.with_name(path.name+'.'+uuid4().hex+'.tmp')
    try:
        with temp.open('x',encoding='utf-8') as stream:
            json.dump(data,stream,allow_nan=False,indent=2);stream.flush();os.fsync(stream.fileno())
        os.replace(temp,path)
    finally:
        temp.unlink(missing_ok=True)


class Store:
    def __init__(self,engine,cache_path=None):
        self._runs={};self._records={};self._live=None
        self.engine=engine;self.lock=RLock();self.cache_path=Path(cache_path or ROOT/'runtime'/'active_config.json');self.runtime=None

    def _guard(self,conn):
        if self.engine.dialect.name=='postgresql':
            from sqlalchemy import text
            conn.execute(text('SELECT pg_advisory_xact_lock(764923121)'))

    @staticmethod
    def supported(parameters):
        if parameters.get('strategy_version')!='v2':return False
        try:
            Rules.model_validate(parameters)
            return True
        except ValueError:
            return False

    def ensure_default(self):
        """One-time additive transition; immutable legacy revisions remain untouched."""
        with self.lock,self.engine.begin() as c:
            self._guard(c)
            rows=list(c.execute(select(configs)).mappings())
            allowed=set(Rules.model_fields)
            for row in rows:
                parameters=row['parameters']
                if parameters.get('strategy_version')!='v2':continue
                trimmed={k:v for k,v in parameters.items() if k in allowed}
                if not self.supported(trimmed):continue
                canonical=Rules.model_validate(trimmed).model_dump()
                if canonical!=parameters:
                    values={'parameters':canonical,'version':row['version']+1,'updated_at':now()}
                    c.execute(update(configs).where(configs.c.id==row['id']).values(**values))
                    self._revision(c,{**dict(row),**values})
            active=c.execute(select(configs).where(configs.c.active.is_(True))).mappings().first()
            if active:
                pinned=c.execute(select(revisions).where(revisions.c.config_id==active['id'],revisions.c.version==active['active_version'])).mappings().first()
                if pinned and self.supported(pinned['parameters']):return
            # Selecting A5 is an explicit product change, not statistical promotion.
            c.execute(update(configs).values(active=False))
            self._insert(c,'NIFTY V2 / A5',Rules(),True)

    def _insert(self,c,name,params,active=False):
        record={'id':str(uuid4()),'name':name,'version':1,'active':active,'active_version':1 if active else None,'parameters':params.model_dump(),'created_at':now(),'updated_at':now()}
        c.execute(configs.insert().values(**record));self._revision(c,record)
        return record

    def _revision(self,c,r):
        c.execute(revisions.insert().values(config_id=r['id'],version=r['version'],parameters=r['parameters'],name=r['name'],created_at=r['updated_at']))

    def list_configs(self):
        with self.engine.connect() as c:return [dict(x) for x in c.execute(select(configs).order_by(configs.c.created_at)).mappings() if self.supported(x['parameters'])]

    def get_config(self,ident=None,active=False):
        with self.engine.connect() as c:
            row=c.execute(select(configs).where(configs.c.active.is_(True) if active else configs.c.id==ident)).mappings().first()
            if row and active and row['active_version']!=row['version']:
                old=c.execute(select(revisions).where(revisions.c.config_id==row['id'],revisions.c.version==row['active_version'])).mappings().one()
                row={**dict(row),'version':old['version'],'parameters':old['parameters'],'name':old['name'],'updated_at':old['created_at']}
        if not row:raise LookupError('Configuration not found')
        result=dict(row)
        if not self.supported(result['parameters']):raise ValueError('Legacy strategy retired. Select a V2 / A5 configuration.')
        return result

    def create_config(self,request):
        with self.lock,self.engine.begin() as c:
            self._guard(c);return self._insert(c,request.name,request.parameters)

    def update_config(self,ident,request):
        self.get_config(ident)
        with self.lock,self.engine.begin() as c:
            self._guard(c);r=c.execute(select(configs).where(configs.c.id==ident)).mappings().first()
            if not r:raise LookupError('Configuration not found')
            if request.expected_version!=r['version']:raise ValueError('Configuration changed; reselect its latest saved version before saving')
            values={'name':request.name,'parameters':request.parameters.model_dump(),'version':r['version']+1,'updated_at':now()}
            c.execute(update(configs).where(configs.c.id==ident).values(**values));record={**dict(r),**values};self._revision(c,record);return record

    def activate(self,ident):
        self.get_config(ident)
        with self.lock,self.engine.begin() as c:
            self._guard(c)
            if not c.execute(select(configs.c.id).where(configs.c.id==ident)).first():raise LookupError('Configuration not found')
            c.execute(update(configs).values(active=False));c.execute(update(configs).where(configs.c.id==ident).values(active=True,active_version=configs.c.version))
        return self.get_config(ident)

    def fetch_cache(self):
        with self.lock:
            config=ConfigView.model_validate(self.get_config(active=True)).model_dump(mode='json')
            cached={'configuration':config,'fetched_at':now().isoformat()}
            atomic_json(self.cache_path,cached) # Runtime changes only after successful cache write.
            self.runtime=cached;return cached

    def cache_status(self):
        active=self.get_config(active=True)
        cached=json.loads(self.cache_path.read_text(encoding='utf-8')) if self.cache_path.exists() else None
        if cached:
            try:ConfigView.model_validate(cached['configuration'])
            except ValueError:cached=None # Retired cache never becomes runtime configuration.
        return {'cached':cached,'synchronized':bool(cached and cached['configuration']['id']==active['id'] and cached['configuration']['version']==active['version']),
                'runtime_loaded':self.runtime is not None}

    def start_run(self,request,strategy_version):
        # Only configuration operations above persist. Results are process-local.
        with self.lock:
            existing=next((r for r in self._runs.values() if r['request_key']==request.request_key),None)
            if existing:
                if (existing['config_id'],existing['from_date'],existing['to_date'])!=(request.config_id,request.from_date,request.to_date):
                    raise ValueError('Request key was already used for a different backtest')
                return deepcopy(existing),False
            if len(self._runs)>=8:raise ValueError('Eight sessions are in memory. Clear a completed session before starting another.')
            r=self.get_config(request.config_id)
            Rules.model_validate(r['parameters'])
            snapshot=ConfigView.model_validate(r).model_dump(mode='json')
            record={'id':str(uuid4()),'request_key':request.request_key,'config_id':r['id'],'config_version':r['version'],'snapshot':snapshot,
                'strategy_version':strategy_version,'from_date':request.from_date,'to_date':request.to_date,'status':'queued','progress':0.,'metrics':None,'error':None,'created_at':now(),'completed_at':None}
            self._runs[record['id']]=record;return deepcopy(record),True

    def get_run(self,ident):
        with self.lock:
            if ident not in self._runs:raise LookupError('Replay session not found (sessions clear when the API restarts)')
            return deepcopy(self._runs[ident])

    def history(self):
        with self.lock:return deepcopy(sorted(self._runs.values(),key=lambda r:r['created_at'],reverse=True))

    def set_run(self,ident,**values):
        with self.lock:self._runs[ident].update(deepcopy(values))

    def clear_run(self,ident):
        with self.lock:
            if self.get_run(ident)['status'] in ('queued','running'):raise ValueError('Wait for the session calculation to finish before clearing it')
            self._runs.pop(ident);self._records.pop(ident,None)

    def save_predictions(self,scope,config,strategy_version,records):
        with self.lock:
            ledger=self._records.setdefault(scope,{})
            for r in records:
                key=(config['id'],config['version'],r['as_of'])
                if key not in ledger:ledger[key]=deepcopy(r)

    def rows(self,scope,offset=0,limit=500,descending=False):
        with self.lock:
            rows=sorted(self._records.get(scope,{}).values(),key=lambda r:r['as_of'],reverse=descending)
            return {'rows':deepcopy(rows[offset:offset+limit]),'total':len(rows)}

    def pending_live(self,at):
        with self.lock:
            return [(key,deepcopy(row)) for key,row in self._records.get('live',{}).items()
                    if row['outcome']=='pending' and datetime.fromisoformat(row['target_timestamp'])<=at]

    def resolve_live(self,key,payload):
        with self.lock:self._records['live'][key]=deepcopy(payload)

    def load_live(self):
        with self.lock:return deepcopy(self._live)

    def save_live(self,state):
        with self.lock:self._live=deepcopy(state)
