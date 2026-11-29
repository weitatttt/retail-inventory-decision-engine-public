"""Historical robustness audit and freeze. No official replay inputs read."""
import json, sys, time, traceback
from pathlib import Path
from dataclasses import asdict
import numpy as np
import pandas as pd
import historical_baselines as b
import arrival_policies as a
ROOT=b.ROOT; CONFIG=ROOT/'config/stage3_protocol.json'; OUT=ROOT/'outputs/private/stage3'
KEYS=('holding_ticks','shortage_ticks','lost','demand','served','ending_units_sum','ordered','cost_ticks')

def metrics(raw):
    end,lost,dem,served,ordered=(int(z) for z in raw)
    b.check(dem==lost+served,'Demand reconciliation')
    return dict(holding_ticks=end,shortage_ticks=5*lost,lost=lost,demand=dem,served=served,ending_units_sum=end,ordered=ordered,cost_ticks=end+5*lost,cost_eur=(end+5*lost)/5,fill_rate=served/dem if dem else None)

def episode(bank,proxy,s,c,warm,*,warm_weeks=8,lead=2):
    """Generalized queue; at lead 2 must exactly match Stage 2. Outputs per-series sums."""
    n=bank.x.shape[0]; on=np.zeros(n,dtype=np.int64); queue=[on.copy() for _ in range(lead)]
    raw=np.zeros((n,5),dtype=np.int64); orders=[]
    for t in range(s-warm_weeks,s+8):
        state=(on,*queue)
        if t<s or t<s+8-lead:
            if lead==2:
                q=b.order(bank.x[:,:t],bank.f[:,:t],bank.dates[:t],state,warm) if t<s else a.decide(bank,t,state,c)
            else:
                p=a.Candidate('coverage',warm.method,warm.window,warm.coverage) if t<s else c
                fc=bank.point(t,p.method,p.window)
                if p.family=='coverage':
                    # Maintain coverage beyond lead time. Here all selected coverage targets are integers.
                    k=int(p.parameter)+lead-2
                    b.check(0<k<=fc.shape[1] and p.parameter==int(p.parameter),'Unsupported coverage')
                    target=fc[:,:k].sum(axis=1)-sum(state)
                elif p.family=='point_arrival':
                    projected=on.astype(float)
                    for j in range(lead): projected=np.maximum(projected+queue[j]-fc[:,j],0)
                    target=p.parameter*fc[:,lead]-projected
                else: raise ValueError('Lead stress supports point and coverage only')
                q=np.rint(np.maximum(target,0)).astype(np.int64)
            if t>=s: orders.append(q.copy());raw[:,4]+=q
        else: q=np.zeros(n,dtype=np.int64)
        available=on+queue[0]; d=proxy[:,t]; served=np.minimum(available,d);lost=d-served;on=available-served
        queue=queue[1:]+[q]
        b.check((on>=0).all() and (q>=0).all() and (lost>=0).all(),'Invalid state')
        if t>=s+2: raw[:,:4]+=np.column_stack((on,lost,d,served))
    return raw,np.stack(orders)

def audit(x,f,dates,master,cfg,basecfg,prior,out):
    bank=a.ForecastBank(x,f,dates,52); warm=b.Policy(**{k:basecfg['warmup'][k] for k in ('method','window','coverage')}); eps=[(e,dates.get_loc(e['episode_start'])) for e in basecfg['episodes']]
    ps={k:a.Candidate(**v) for k,v in prior['policies'].items()}; chosen=cfg['primary']; labels=[chosen]+cfg['comparators']; reconstructed=b.reconstruct(x,f)
    scenarios={'observed_sales':x,'masked_trailing_mean_proxy':reconstructed,'double_proxy_increment':x+2*(reconstructed-x)}
    rows=[];groups=[]
    # Fixed historical segmentation from first 52 weeks; descriptive, not a feature.
    segments={'DepartmentGroup':master['DepartmentGroup'].astype(str).to_numpy(), 'StoreFormat':master['StoreFormat'].astype(str).to_numpy(), 'initial_zero_share':np.where((x[:,:52]==0).mean(axis=1)>=.5,'at_least_half_zero','less_than_half_zero')}
    for scenario,proxy in scenarios.items():
        for e,s in eps:
            for label in (list(ps) if scenario!='double_proxy_increment' else labels):
                raw,q=episode(bank,proxy,s,ps[label],warm); m=metrics(raw.sum(axis=0));m['mean_weekly_ending_stock']=m['ending_units_sum']/6
                if scenario!='double_proxy_increment':
                    ref,refq=a.run_episode(bank,proxy,s,ps[label],warm)
                    np.testing.assert_array_equal(q,refq)
                    b.check(all(m[k]==ref[k] for k in KEYS),'Stage 2 episode regression')
                rows.append(dict(scenario=scenario,split=e['split'],episode=e['id'],policy=label,**m))
                if e['split']=='validation' and scenario=='observed_sales' and label in labels:
                    for dim,vals in segments.items():
                        for v in np.unique(vals):
                            mask=vals==v; groups.append(dict(dimension=dim,group=str(v),series=int(mask.sum()),episode=e['id'],policy=label,**metrics(raw[mask].sum(axis=0))))
    totals=a.aggregate(rows)
    old={(r['scenario'],r['split'],r['policy']):r for r in prior['totals']}
    for r in totals:
        key=(r['scenario'],r['split'],r['policy'])
        if key in old: b.check(all(r[k]==old[key][k] for k in KEYS),'Stage 2 report regression: '+str(key))
    b.check(sum((r['scenario'],r['split'],r['policy']) in old for r in totals)==len(old),'Missing report regression rows')
    # Reprice fixed decisions, NOT a reoptimized policy.
    cost_stress=[]
    for r in totals:
        if r['split']=='validation' and r['policy'] in labels:
            for shortage in cfg['shortage_cost_eur']:
                cost_stress.append(dict(scenario=r['scenario'],policy=r['policy'],shortage_eur=shortage,holding_eur=.2,cost_eur=round(.2*r['ending_units_sum']+shortage*r['lost'],2),fill_rate=r['fill_rate']))
    extra=[]
    for e,s in eps:
        if e['split']!='validation': continue
        for label in labels:
            for w in cfg['warmup_weeks']:
                raw,_=episode(bank,x,s,ps[label],warm,warm_weeks=w)
                extra.append(dict(scenario=f'warmup_{w}',split='validation',episode=e['id'],policy=label,**metrics(raw.sum(axis=0))))
            if ps[label].family in ('coverage','point_arrival'):
                for lead in cfg['lead_time_weeks']:
                    raw,_=episode(bank,x,s,ps[label],warm,lead=lead)
                    extra.append(dict(scenario=f'lead_{lead}',split='validation',episode=e['id'],policy=label,**metrics(raw.sum(axis=0))))
    grouped=[]
    for dim,g,label in sorted({(r['dimension'],r['group'],r['policy']) for r in groups}):
        rr=[r for r in groups if (r['dimension'],r['group'],r['policy'])==(dim,g,label)]
        grouped.append(dict(dimension=dim,group=g,policy=label,series=rr[0]['series'],**metrics([sum(r[k] for r in rr) for k in ('ending_units_sum','lost','demand','served','ordered')])))
    for label in labels:
        ref=next(r for r in totals if (r['scenario'],r['split'],r['policy'])==('observed_sales','validation',label))
        for dim in segments:
            rr=[r for r in grouped if r['dimension']==dim and r['policy']==label]
            b.check(all(sum(r[k] for r in rr)==ref[k] for k in KEYS),'Group reconciliation')
    # Explicit future invariance at each decision in every historical episode for frozen primary.
    checks=0
    for e,s in eps:
        original=a.run_episode(bank,x,s,ps[chosen],warm)[1]
        for k in range(6):
            t=s+k;xx=x.copy();ff=f.copy();xx[:,t:]+=17;ff[:,t:]=~ff[:,t:]
            altered=a.ForecastBank(xx,ff,dates,52)
            np.testing.assert_array_equal(a.run_episode(altered,xx,s,ps[chosen],warm)[1][:k+1],original[:k+1]);checks+=1
    b.dump(out/'group_metrics.json',grouped);b.dump(out/'episode_metrics.json',rows);b.dump(out/'sensitivity_episodes.json',extra)
    return dict(stage2_regression='PASS',group_reconciliation='PASS',future_invariance_checks=checks,totals=totals,validation_episodes=[r for r in rows if r['split']=='validation' and r['policy'] in labels],group_metrics=grouped,cost_repricing=cost_stress,operational_sensitivity=a.aggregate(extra),primary=asdict(ps[chosen]),comparators={k:asdict(ps[k]) for k in cfg['comparators']})

def main():
    start=time.perf_counter();r=dict(stage='3',status='FAIL');OUT.mkdir(parents=True,exist_ok=True)
    try:
        cfg=json.loads(CONFIG.read_text());basecfg=json.loads(b.CONFIG.read_text()); prior=json.loads((OUT.parent/'stage2_report.json').read_text());s1=json.loads((OUT.parent/'stage1_report.json').read_text())
        b.check(prior['status']=='PASS_ARRIVAL_EXPERIMENT' and prior['baseline_regression']=='PASS','Stage 2 not passed')
        paths=[b.CONFIG,Path(b.__file__),a.CONFIG,Path(a.__file__),CONFIG,Path(__file__)]
        hashes={str(p.relative_to(ROOT)):b.sha(p) for p in paths}
        for p,h in [(b.CONFIG,s1['selection']['protocol_sha256']),(Path(b.__file__),s1['selection']['code_sha256']),(a.CONFIG,prior['selection']['protocol_sha256']),(Path(a.__file__),prior['selection']['code_sha256'])]: b.check(b.sha(p)==h,'Prior code/config mismatch: '+p.name)
        b.check(prior['selection']==json.loads((OUT.parent/'stage2/arrival_selection_lock.json').read_text()),'Stage 2 lock mismatch')
        x,f,dates=b.load(basecfg);master=pd.read_csv(ROOT/'data/development/master.csv',index_col=b.KEY)
        r.update(audit(x,f,dates,master,cfg,basecfg,prior,OUT))
        freeze=dict(version=1,primary=r['primary'],comparators=r['comparators'],selection_basis=cfg['primary_reason'],historical_validation_used_for_family_selection=True,history_hashes=basecfg['history_hashes'],code_config_hashes=hashes,residual_origins=52,final_episode='2024-04-15 to 2024-06-03',no_retuning_after_final=True)
        b.lock(OUT/'final_policy_lock.json',freeze);r['freeze']=freeze;r['freeze_sha256']=b.sha(OUT/'final_policy_lock.json');r['status']='PASS_FROZEN_FOR_FINAL'
        r['limitations']=['Family selection uses reused historical validation; no fresh historical holdout.','Stress demand increments are hypothetical, not estimated lost sales.','Alternative cost ratios reprice fixed actions; no optimization for changed costs.','Lead-time stress adapts point projection and coverage, changes order count to 8 minus lead, and keeps scored weeks 3–8; compare within lead scenario, not across different lead times.','Warmup lengths alter simulated initial inventory; historical initial states unknown.','Final episode not read.']
    except Exception as exc: r.update(error=str(exc),traceback=traceback.format_exc());print(r['traceback'],file=sys.stderr)
    r['runtime_seconds']=time.perf_counter()-start;b.dump(OUT.parent/'stage3_report.json',r);print(r['status']);return int(r['status']=='FAIL')
if __name__=='__main__': sys.exit(main())
