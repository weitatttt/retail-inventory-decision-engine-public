"""Historical-only arrival-aware policies and chronological empirical forecast errors."""
import hashlib, json, time, sys, traceback
from pathlib import Path
from dataclasses import dataclass, asdict
import numpy as np
import pandas as pd
import historical_baselines as b

ROOT=b.ROOT; CONFIG=ROOT/'config/stage2_protocol.json'; OUT=ROOT/'outputs/private/stage2'
@dataclass(frozen=True)
class Candidate:
    family:str
    method:str
    window:int
    parameter:float
    @property
    def name(self): return f'{self.family}_{self.method}_w{self.window}_p{self.parameter:.8g}'

class ForecastBank:
    """Only chronological slices reach forecasts. All outcomes in error paths precede the decision."""
    def __init__(self,x,f,dates,n=52):
        self.x=x; self.f=f; self.dates=dates; self.n=n; self.cache={}; self.path_cache={}
    def point(self,t,method,window):
        key=t,method,window
        if key not in self.cache:
            self.cache[key]=b.forecasts(self.x[:,:t].copy(),self.f[:,:t].copy(),self.dates[:t],b.Policy(method,window,3))
        return self.cache[key]
    def paths(self,t,method,window):
        key=t,method,window
        if key not in self.path_cache:
            # Origin r predicts r,r+1,r+2. Latest fully realized origin is t-3.
            origins=range(max(26,t-2-self.n),t-2)
            errors=np.stack([self.x[:,r:r+3]-self.point(r,method,window)[:,:3] for r in origins],axis=1)
            paths=np.rint(np.maximum(0,self.point(t,method,window)[:,None,:3]+errors)).astype(np.int64)
            b.check(paths.shape[1]>0 and (paths>=0).all(),'Invalid empirical paths')
            self.path_cache[key]=paths
        return self.path_cache[key]

def projected_stock(state,d1,d2):
    """Stock before new order arrives, after two lost-sales transitions."""
    on,p1,p2=state
    return np.maximum(np.maximum(on+p1-d1,0)+p2-d2,0)

def discrete_quantile(a,tau):
    # Inverse empirical CDF, not interpolated quantile; supports integer exact minimizers.
    k=max(0,min(a.shape[1]-1,int(np.ceil(tau*a.shape[1]))-1))
    return np.partition(a,k,axis=1)[:,k]

def decide(bank,t,state,c):
    fc=bank.point(t,c.method,c.window)
    if c.family=='coverage':
        whole=int(c.parameter); frac=c.parameter-whole
        target=fc[:,:whole].sum(axis=1)
        if frac: target+=frac*fc[:,whole]
        q=target-sum(state)
    elif c.family=='point_arrival':
        q=c.parameter*fc[:,2]-projected_stock(state,fc[:,0],fc[:,1])
    else:
        paths=bank.paths(t,c.method,c.window)
        inv=projected_stock(tuple(a[:,None] for a in state),paths[:,:,0],paths[:,:,1])
        if c.family=='expected_arrival': q=c.parameter*fc[:,2]-inv.mean(axis=1)
        elif c.family=='net_quantile': q=discrete_quantile(paths[:,:,2]-inv,c.parameter)
        else: raise ValueError(c.family)
    b.check(np.isfinite(q).all(),'Nonfinite order')
    return np.rint(np.maximum(q,0)).astype(np.int64)

def run_episode(bank,proxy,start,c,warm,hold=1,shortage=5):
    x,f,dates=bank.x,bank.f,bank.dates
    state=tuple(np.zeros(x.shape[0],dtype=np.int64) for _ in range(3)); qs=[]
    m=dict(holding_ticks=0,shortage_ticks=0,lost=0,demand=0,served=0,ending_units_sum=0,ordered=0)
    for t in range(start-8,start+8):
        if t<start: q=b.order(x[:,:t],f[:,:t],dates[:t],state,warm)
        elif t<start+6:
            q=decide(bank,t,state,c);qs.append(q.copy());m['ordered']+=int(q.sum())
        else: q=np.zeros(x.shape[0],dtype=np.int64)
        state,served,lost=b.step(state,proxy[:,t],q)
        if t>=start+2:
            m['holding_ticks']+=hold*int(state[0].sum());m['shortage_ticks']+=shortage*int(lost.sum());m['lost']+=int(lost.sum());m['served']+=int(served.sum());m['demand']+=int(proxy[:,t].sum());m['ending_units_sum']+=int(state[0].sum())
    b.check(m['served']+m['lost']==m['demand'],'Demand balance')
    m['cost_ticks']=m['holding_ticks']+m['shortage_ticks'];m['cost_eur']=m['cost_ticks']/5;m['fill_rate']=m['served']/m['demand'] if m['demand'] else None;m['mean_weekly_ending_stock']=m['ending_units_sum']/6
    return m,np.stack(qs)

def diagnostics(bank,eps,methods):
    rows=[]
    for method,window in methods:
        for split in ('development','validation'):
            for h in range(3):
                samples=[]
                for e,s in eps:
                    if e['split']!=split: continue
                    for t in range(s,s+6):
                        p=bank.paths(t,method,window)[:,:,h];y=bank.x[:,t+h]; flag=bank.f[:,t+h]
                        samples.append((y,flag,bank.point(t,method,window)[:,h],p.mean(axis=1),*[discrete_quantile(p,a) for a in (.1,.5,.9)]))
                y,flag,point,mean,lo,med,hi=(np.concatenate(v) for v in zip(*samples))
                b.check((lo<=med).all() and (med<=hi).all(),'Quantile crossing')
                for subset,mask in [('all',np.ones(len(y),bool)),('end_in_stock',flag)]:
                    yy=y[mask]; n=len(yy)
                    if not n: continue
                    a,z,l,m,u=[v[mask] for v in (point,mean,lo,med,hi)]
                    pin=lambda q,tau:float(np.mean(np.maximum(tau*(yy-q),(tau-1)*(yy-q))))
                    rows.append(dict(method=method,window=window,split=split,horizon=h+1,subset=subset,n=n,point_mae=float(np.mean(abs(yy-a))),path_mean_mae=float(np.mean(abs(yy-z))),point_bias=float(np.mean(a-yy)),path_mean_bias=float(np.mean(z-yy)),point_wape=float(abs(yy-a).sum()/yy.sum()) if yy.sum() else None,coverage_80=float(np.mean((yy>=l)&(yy<=u))),below=float(np.mean(yy<l)),above=float(np.mean(yy>u)),interval_width=float(np.mean(u-l)),pinball_10=pin(l,.1),pinball_50=pin(m,.5),pinball_90=pin(u,.9)))
    return rows

def aggregate(rows):
    result=[]
    keys=['holding_ticks','shortage_ticks','lost','demand','served','ending_units_sum','ordered','cost_ticks']
    for scenario,split,label in sorted({(r['scenario'],r['split'],r['policy']) for r in rows}):
        rs=[r for r in rows if (r['scenario'],r['split'],r['policy'])==(scenario,split,label)]
        m={k:sum(r[k] for r in rs) for k in keys};result.append(dict(scenario=scenario,split=split,policy=label,**m,cost_eur=m['cost_ticks']/5,fill_rate=m['served']/m['demand'] if m['demand'] else None,mean_weekly_ending_stock=m['ending_units_sum']/(6*len(rs))))
    return result

def evaluate(x,f,dates,cfg,basecfg,selection,out):
    eps=[(e,dates.get_loc(e['episode_start'])) for e in basecfg['episodes']]; warm=b.Policy(**{k:basecfg['warmup'][k] for k in ('method','window','coverage')})
    methods=[(v['method'],v['window']) for v in cfg['forecast_methods']]
    grid=[Candidate(fam,m,w,p) for m,w in methods for fam,params in [('point_arrival',cfg['arrival_target_multipliers']),('expected_arrival',cfg['arrival_target_multipliers']),('net_quantile',cfg['net_demand_quantiles'])] for p in params]
    end=eps[2][1]+8; dx,df,dd=x[:,:end].copy(),f[:,:end].copy(),dates[:end]; dev=ForecastBank(dx,df,dd,cfg['residual_origins'])
    scores=[]
    for c in grid:
        costs=[run_episode(dev,dx,s,c,warm)[0]['cost_ticks'] for e,s in eps[:3]]
        scores.append(dict(candidate=asdict(c),name=c.name,episode_ticks=costs,cost_ticks=sum(costs)))
    rank=lambda r:(r['cost_ticks'],r['name'])
    winners={fam:Candidate(**min([r for r in scores if r['candidate']['family']==fam],key=rank)['candidate']) for fam in sorted({c.family for c in grid})}
    winner=Candidate(**min(scores,key=rank)['candidate'])
    freeze=dict(protocol_sha256=b.sha(CONFIG),code_sha256=b.sha(Path(__file__)),selection_data_through=str(dd[-1].date()),selected_overall=asdict(winner),selected_by_family={k:asdict(v) for k,v in winners.items()},validation_used_for_parameter_selection=False)
    b.lock(out/'arrival_selection_lock.json',freeze)
    # Check future invariance at every decision for every candidate using actual evolving state.
    s=eps[0][1]; altered=0
    originals={c:run_episode(dev,dx,s,c,warm)[1] for c in grid}
    for k in range(6):
        t=s+k; xx=dx.copy();ff=df.copy();xx[:,t:]+=17;ff[:,t:]=~ff[:,t:]; alt=ForecastBank(xx,ff,dd,cfg['residual_origins'])
        for c in grid:
            np.testing.assert_array_equal(run_episode(alt,xx,s,c,warm)[1][:k+1],originals[c][:k+1]);altered+=1
    bank=ForecastBank(x,f,dates,cfg['residual_origins']); stress=b.reconstruct(x,f)
    p=selection['selected_overall']; baseline=Candidate('coverage',p['method'],p['window'],p['coverage'])
    policies={'stage1_selected':baseline,'official_style_fixed':Candidate('coverage','seasonal_masked',13,4),**{k+'_selected':v for k,v in winners.items()}}
    # Matched forecast ablation: same policy parameters with other forecast, and same coverage policy with same forecast.
    other=next((m,w) for m,w in methods if m!=winner.method)
    policies['matched_other_forecast']=Candidate(winner.family,*other,winner.parameter)
    policies['matched_point_arrival']=Candidate('point_arrival',winner.method,winner.window,1)
    rows=[]
    for scenario,proxy in [('observed_sales',x),('masked_trailing_mean_proxy',stress)]:
        for e,s in eps:
            for label,c in policies.items():
                m,q=run_episode(bank,proxy,s,c,warm);rows.append(dict(scenario=scenario,split=e['split'],episode=e['id'],policy=label,**m))
    b.dump(out/'development_grid.json',scores);b.dump(out/'episode_metrics.json',rows)
    di=diagnostics(bank,eps,methods);b.dump(out/'forecast_diagnostics.json',di)
    return dict(selection=freeze,candidate_count=len(grid),future_invariance_checks=altered,policies={k:asdict(v) for k,v in policies.items()},totals=aggregate(rows),validation_episode_metrics=[r for r in rows if r['split']=='validation'],forecast_diagnostics=[r for r in di if r['split']=='validation'])

def main():
    t=time.perf_counter();r=dict(stage='2',status='FAIL');OUT.mkdir(parents=True,exist_ok=True)
    try:
        cfg=json.loads(CONFIG.read_text());basecfg=json.loads(b.CONFIG.read_text());prior=json.loads((OUT.parent/'stage1_report.json').read_text())
        b.check(prior['status']=='PASS_HISTORICAL_BASELINES','Stage 1 not passed')
        b.check(b.sha(b.CONFIG)==cfg['baseline_protocol_sha256'] and b.sha(Path(b.__file__))==cfg['baseline_code_sha256'],'Baseline version mismatch')
        b.check(prior['selection']==json.loads((OUT.parent/'stage1/baseline_selection_lock.json').read_text()),'Stage 1 selection lock mismatch')
        x,f,dates=b.load(basecfg)
        b.lock(OUT/'protocol_lock.json',dict(config_sha256=b.sha(CONFIG),code_sha256=b.sha(Path(__file__)),baseline_selection=prior['selection']))
        r.update(evaluate(x,f,dates,cfg,basecfg,prior['selection'],OUT))
        for row in r['totals']:
            if row['policy'] not in ('stage1_selected','official_style_fixed'): continue
            name='seasonal_masked_selected' if row['policy']=='stage1_selected' else row['policy']
            old=next(v for v in prior['totals'] if (v['scenario'],v['split'],v['policy'])==(row['scenario'],row['split'],name))
            for key in ('cost_ticks','holding_ticks','shortage_ticks','demand','served','ordered','ending_units_sum'): b.check(row[key]==old[key],f'Baseline regression {name} {key}')
        r['baseline_regression']='PASS';r['status']='PASS_ARRIVAL_EXPERIMENT'
        r['limitations']=['Residual paths use observed sales, not true demand. Clipping and rounding can shift forecast means; diagnostic bias and coverage are reported.', 'Net-demand quantile optimizes only the arrival week under empirical paths; repeated-system optimality not claimed.', 'Historical validation already viewed in Stage 1; diagnostic, not fresh holdout.', 'Final eight-week evaluation not accessed.']
    except Exception as exc: r['error']=str(exc);r['traceback']=traceback.format_exc();print(r['traceback'],file=sys.stderr)
    r['runtime_seconds']=time.perf_counter()-t;b.dump(OUT.parent/'stage2_report.json',r);print(r['status'],OUT.parent/'stage2_report.json');return int(r['status']=='FAIL')
if __name__=='__main__':sys.exit(main())
