"""Historical-only baseline experiment. No official replay files imported or read."""
import hashlib, json, time, sys, traceback
from pathlib import Path
from dataclasses import dataclass, asdict
import numpy as np
import pandas as pd

ROOT=Path(__file__).resolve().parents[1]
CONFIG=ROOT/'config/stage1_protocol.json'
OUT=ROOT/'outputs/private/stage1'
KEY=['Store','Product']

def check(ok,msg):
    if not ok: raise ValueError(msg)

def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def dump(p,obj):
    p.parent.mkdir(parents=True,exist_ok=True)
    p.write_text(json.dumps(obj,indent=2,allow_nan=False)+'\n',encoding='utf-8')

def lock(p,obj):
    if p.exists(): check(json.loads(p.read_text(encoding='utf-8'))==obj,f'Existing lock differs: {p.name}; do not overwrite')
    else: dump(p,obj)

@dataclass(frozen=True)
class Policy:
    method:str
    window:int
    coverage:float
    @property
    def name(self): return f'{self.method}_w{self.window}_c{self.coverage:g}'

# State at end of previous week: on hand, arrival next week, arrival in two weeks.
def step(state,demand,q):
    on,p1,p2=state
    start=on+p1
    served=np.minimum(start,demand); lost=demand-served; end=start-served
    return (end,p2,q), served,lost

def masked_mean(x,mask,fallback):
    count=mask.sum(axis=1)
    return np.divide(np.where(mask,x,0).sum(axis=1),count,out=fallback.astype(float).copy(),where=count>0)

def forecasts(x,f,dates,p):
    # Receives only prefix through previous week. Always produces five future weeks.
    check(x.shape==f.shape and x.shape[1]==len(dates),'Invalid prefix')
    recent=x[:,-p.window:]; flags=f[:,-p.window:]; fallback=recent.mean(axis=1)
    if p.method=='raw_mean': base=fallback
    elif p.method=='masked_mean': base=masked_mean(recent,flags,fallback)
    elif p.method=='seasonal_masked':
        # Independently implemented analogue of official pooled calendar seasonality.
        iso=dates.isocalendar().week.to_numpy(dtype=int)
        counts=f.sum(axis=0); means=np.divide(np.where(f,x,0).sum(axis=0),counts,out=np.full(len(dates),np.nan),where=counts>0)
        factors=np.ones(54); present=[]
        for w in np.unique(iso):
            vals=means[iso==w]; vals=vals[np.isfinite(vals)]
            if len(vals): factors[w]=vals.mean(); present.append(w)
        norm=np.mean(factors[present]) if present else 0
        if norm>0:
            factors[present]/=norm
            # Zero or unavailable factor: neutral fallback; documented difference from official implementation.
            factors[factors<=0]=1
        else: factors[:]=1
        ds=x/factors[iso]; base=masked_mean(ds[:,-p.window:],flags,ds[:,-p.window:].mean(axis=1))
        future=pd.date_range(dates[-1]+pd.Timedelta(weeks=1),periods=5,freq='W-MON').isocalendar().week.to_numpy(dtype=int)
        return base[:,None]*factors[future][None,:]
    elif p.method=='seasonal_naive':
        # 52-week lag, not exact ISO matching; valid with >=52 weeks.
        return x[:,-52:-47].astype(float)
    else: raise ValueError(p.method)
    return np.repeat(base[:,None],5,axis=1)

def order(x,f,dates,state,p):
    fc=forecasts(x,f,dates,p)
    whole=int(p.coverage); frac=p.coverage-whole
    target=fc[:,:whole].sum(axis=1)
    if frac: target+=frac*fc[:,whole]
    q=np.rint(np.maximum(target-sum(state),0)).astype(np.int64)
    check((q>=0).all(),'Negative order'); return q

def episode(x,f,dates,proxy,start,p,warmup):
    # start is first week of eight-week episode. Warmup starts empty, independent of candidate.
    state=tuple(np.zeros(x.shape[0],dtype=np.int64) for _ in range(3))
    qs=[]; metrics=dict(holding_ticks=0,shortage_ticks=0,lost=0,demand=0,served=0,ending_units_sum=0,ordered=0)
    for t in range(start-8,start+8):
        chosen=warmup if t<start else p
        q=order(x[:,:t].copy(),f[:,:t].copy(),dates[:t],tuple(a.copy() for a in state),chosen) if t<start+6 else np.zeros(x.shape[0],dtype=np.int64)
        if start<=t<start+6: qs.append(q.copy()); metrics['ordered']+=int(q.sum())
        state,served,lost=step(state,proxy[:,t],q)
        if t>=start+2:
            metrics['holding_ticks']+=int(state[0].sum()); metrics['shortage_ticks']+=5*int(lost.sum()); metrics['lost']+=int(lost.sum());metrics['demand']+=int(proxy[:,t].sum());metrics['served']+=int(served.sum());metrics['ending_units_sum']+=int(state[0].sum())
    check(metrics['served']+metrics['lost']==metrics['demand'],'Demand balance')
    metrics['cost_ticks']=metrics['holding_ticks']+metrics['shortage_ticks']; metrics['cost_eur']=metrics['cost_ticks']/5
    metrics['fill_rate']=metrics['served']/metrics['demand'] if metrics['demand'] else None
    metrics['mean_weekly_ending_stock']=metrics['ending_units_sum']/6
    return metrics,np.stack(qs)

def reconstruct(x,f):
    # Deterministic stress scenario only: use preceding observed in-stock weeks, no future values.
    y=x.copy()
    for t in range(1,x.shape[1]):
        a=max(0,t-13); est=masked_mean(x[:,a:t],f[:,a:t],np.zeros(x.shape[0]))
        y[:,t]=np.where(f[:,t],x[:,t],np.maximum(x[:,t],np.rint(est))).astype(np.int64)
    return y

def invariance(x,f,dates,start,p,warmup):
    original=episode(x,f,dates,x,start,p,warmup)[1]
    # At each decision, change every future observation, flag and simulator demand including current week.
    for k in range(6):
        t=start+k; xx=x.copy(); ff=f.copy(); xx[:,t:]+=17; ff[:,t:]=~ff[:,t:]
        actual=episode(xx,ff,dates,xx,start,p,warmup)[1]
        np.testing.assert_array_equal(actual[:k+1],original[:k+1])
        # Explicit prefix invariance: truncate to same information and compare forecast/order.
        st=tuple(np.zeros(x.shape[0],dtype=np.int64) for _ in range(3))
        np.testing.assert_array_equal(order(x[:,:t],f[:,:t],dates[:t],st,p),order(xx[:,:t],ff[:,:t],dates[:t],st,p))
    return 6

def load(cfg):
    base=ROOT/'data/development'
    for name,h in cfg['history_hashes'].items(): check(sha(base/name)==h,'Historical data hash mismatch: '+name)
    sales=pd.read_csv(base/'sales.csv',index_col=KEY); flags=pd.read_csv(base/'in_stock.csv',index_col=KEY); master=pd.read_csv(base/'master.csv',index_col=KEY)
    expected=pd.date_range('2021-04-12','2024-04-08',freq='W-MON')
    check(sales.shape==(599,157) and sales.index.is_unique and sales.index.equals(flags.index) and sales.index.equals(master.index),'Historical shape/key mismatch')
    check(sales.columns.equals(flags.columns) and list(sales.columns)==list(expected.strftime('%Y-%m-%d')),'Historical dates mismatch or future data present')
    check(all(pd.api.types.is_bool_dtype(d) for d in flags.dtypes) and not flags.isna().any().any(),'Flags invalid')
    a=sales.to_numpy(dtype=float); check(np.isfinite(a).all() and (a>=0).all() and (a==np.floor(a)).all(),'Sales invalid')
    return a.astype(np.int64),flags.to_numpy(dtype=bool),expected

def evaluate(x,f,dates,cfg,out):
    eps=[(e,dates.get_loc(e['episode_start'])) for e in cfg['episodes']]
    # Validate disjoint full warmups and episodes, and chronology.
    check(len(eps)==6 and [e['split'] for e,_ in eps]==['development']*3+['validation']*3,'Episode split')
    for i,(e,s) in enumerate(eps):
        check(s>=60 and s+8<=len(dates) and dates[s-8].strftime('%Y-%m-%d')==e['warmup_start'] and dates[s+7].strftime('%Y-%m-%d')==e['episode_end'],'Episode boundary')
        if i: check(s-8>=eps[i-1][1]+8,'Overlapping episodes')
    warm=Policy(cfg['warmup']['method'],cfg['warmup']['window'],cfg['warmup']['coverage']); official=Policy('seasonal_masked',13,4)
    grid=[Policy(m,w,c) for m in cfg['grid']['methods'] for w in cfg['grid']['windows'] for c in cfg['grid']['coverage']]+[Policy('seasonal_naive',cfg['grid']['seasonal_naive_lag'],c) for c in cfg['grid']['seasonal_naive_coverage']]
    # Only development arrays supplied during selection; later validation values physically absent from the slice.
    end=eps[2][1]+8; dx,df,dd=x[:,:end].copy(),f[:,:end].copy(),dates[:end]
    rows=[]
    for p in grid:
        costs=[episode(dx,df,dd,dx,s,p,warm)[0]['cost_ticks'] for e,s in eps[:3]]
        rows.append(dict(policy=asdict(p),name=p.name,development_episode_cost_ticks=costs,development_cost_ticks=sum(costs)))
    def rank(row): return row['development_cost_ticks'],row['policy']['coverage'],row['policy']['window'],row['name']
    winners={m:Policy(**min((r for r in rows if r['policy']['method']==m),key=rank)['policy']) for m in sorted({p.method for p in grid})}
    best=Policy(**min(rows,key=rank)['policy'])
    freeze={'protocol_sha256':sha(CONFIG),'code_sha256':sha(Path(__file__)),'selected_overall':asdict(best),'selected_by_family':{m:asdict(p) for m,p in winners.items()},'selection_data_through':str(dd[-1].date()),'validation_used_for_selection':False}
    lock(out/'baseline_selection_lock.json',freeze)
    policies={'official_style_fixed':official,**{f'{m}_selected':p for m,p in winners.items()}}
    # Check every candidate on early historical prefix, before validation scoring.
    tests=sum(invariance(dx,df,dd,eps[0][1],p,warm) for p in grid)
    # Frozen policies only, no validation grid search.
    stress=reconstruct(x,f); results=[]
    for scenario,proxy in [('observed_sales',x),('masked_trailing_mean_proxy',stress)]:
        for e,s in eps:
            for label,p in policies.items():
                metrics,_=episode(x,f,dates,proxy,s,p,warm)
                results.append({'scenario':scenario,'episode':e['id'],'split':e['split'],'policy':label,**metrics})
    totals=[]
    for scenario in ['observed_sales','masked_trailing_mean_proxy']:
        for split in ['development','validation']:
            for label,p in policies.items():
                rs=[r for r in results if (r['scenario'],r['split'],r['policy'])==(scenario,split,label)]
                sums={k:sum(r[k] for r in rs) for k in ['cost_ticks','holding_ticks','shortage_ticks','lost','demand','served','ordered','ending_units_sum']}
                totals.append(dict(scenario=scenario,split=split,policy=label,config=asdict(p),**sums,cost_eur=sums['cost_ticks']/5,fill_rate=sums['served']/sums['demand'] if sums['demand'] else None,mean_weekly_ending_stock=sums['ending_units_sum']/(6*len(rs))))
    dump(out/'development_grid.json',rows); dump(out/'episode_metrics.json',results)
    return dict(selection=freeze,episodes=cfg['episodes'],candidate_count=len(grid),future_invariance_checks=tests,proxy_added_units=int((stress-x).sum()),proxy_changed_cells=int((stress!=x).sum()),totals=totals,validation_episode_metrics=[r for r in results if r['split']=='validation'])

def main():
    t=time.perf_counter(); r={'stage':'1','status':'FAIL'}; OUT.mkdir(parents=True,exist_ok=True)
    try:
        cfg=json.loads(CONFIG.read_text(encoding='utf-8')); x,f,dates=load(cfg)
        lock(OUT/'protocol_lock.json',{'config_sha256':sha(CONFIG),'code_sha256':sha(Path(__file__)),'history_hashes':cfg['history_hashes']})
        r.update(evaluate(x,f,dates,cfg,OUT)); r['status']='PASS_HISTORICAL_BASELINES'; r['runtime_seconds']=time.perf_counter()-t
        r['limitations']=['Historical sales are a demand proxy, not true unconstrained demand.','Alternative proxy is hypothetical, not inferred truth.','Common eight-week warmup from zero; initial historical states unavailable.','Historical validation may be reused for diagnostics; official episode stays excluded from development.','Official-style baseline has historical fallbacks; official final score separately reproduced in Stage 0B.']
    except Exception as exc: r['error']=str(exc);r['traceback']=traceback.format_exc();print(r['traceback'],file=sys.stderr)
    dump(OUT.parent/'stage1_report.json',r); print(r['status'],OUT.parent/'stage1_report.json');return int(r['status']=='FAIL')
if __name__=='__main__': sys.exit(main())
