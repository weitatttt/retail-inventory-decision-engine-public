"""Frozen retrospective replay; no fitting choices or parameter selection here."""
import json, sys, time, tempfile, traceback, platform
from pathlib import Path
import numpy as np
import pandas as pd
import historical_baselines as b
import arrival_policies as a
import verify_benchmark as v

ROOT=b.ROOT; OUT=ROOT/'outputs/private/stage4'
LOCK_SHA='6b2aadf785d2173cfae64715fbd418f065661ef671c5019c99c66f28024be6ba'
PRIMARY='point_arrival_selected'
STATE=[v.END,v.P1,v.P2]

def verify_freeze():
    p=ROOT/'outputs/private/stage3/final_policy_lock.json'
    b.check(b.sha(p)==LOCK_SHA,'Freeze hash differs from reviewed Stage 3 report; stop')
    lock=json.loads(p.read_text(encoding='utf-8'))
    r=json.loads((ROOT/'outputs/private/stage3_report.json').read_text(encoding='utf-8'))
    b.check(r['status']=='PASS_FROZEN_FOR_FINAL' and r['freeze']==lock and r['freeze_sha256']==LOCK_SHA,'Stage 3 evidence mismatch')
    for name,h in lock['code_config_hashes'].items():
        b.check(b.sha(ROOT/name.replace('\\','/'))==h,'Frozen code/config changed: '+name)
    for name,h in lock['history_hashes'].items():
        b.check(b.sha(ROOT/'data/development'/name)==h,'Frozen history changed: '+name)
    b.check(lock['no_retuning_after_final'] is True and lock['primary']==dict(family='point_arrival',method='seasonal_masked',window=13,parameter=1.5),'Unexpected primary')
    return lock

def state_arrays(st):
    return tuple(v.ints(st[[c]],c).ravel() for c in STATE)

def prefix_bank(s,f,n):
    b.check(s.index.equals(f.index) and s.columns.equals(f.columns),'Policy inputs misaligned')
    return a.ForecastBank(v.ints(s,'sales prefix'),f.to_numpy(dtype=bool,copy=True),pd.DatetimeIndex(pd.to_datetime(s.columns)),n)

def adapter(s,f,st,c,n):
    bank=prefix_bank(s,f,n)
    return a.decide(bank,s.shape[1],state_arrays(st),c),bank

def reconcile(sim,d,orders,states):
    rescored=sim.run(orders,d)
    b.check(len(orders)==6 and len(states)==9,'Incorrect round count')
    on,p1,p2=state_arrays(states[0]); rows=[]; detail=[]
    cum_h=states[0]['Cumulative Holding Cost'].to_numpy(dtype=float).copy()
    cum_s=states[0]['Cumulative Shortage Cost'].to_numpy(dtype=float).copy()
    for k in range(1,9):
        pd.testing.assert_frame_equal(states[k],rescored[k])
        q=v.ints(orders[k-1].to_frame(),'orders').ravel() if k<=6 else np.zeros(len(on),dtype=np.int64)
        y=v.ints(d['sales'][[sim.week_date(k)]],'demand').ravel()
        z=v.step(on,p1,p2,y,q); off=states[k]
        for field,key in [('Start Inventory','start'),('Sales','served'),('Missed Sales','lost'),(v.END,'end'),(v.P1,'p1'),(v.P2,'p2')]:
            np.testing.assert_array_equal(off[field],z[key])
        cum_h+=z['holding_ticks']/5;cum_s+=z['shortage_ticks']/5
        for field,expected in [('Holding Cost',z['holding_ticks']/5),('Shortage Cost',z['shortage_ticks']/5),('Cumulative Holding Cost',cum_h),('Cumulative Shortage Cost',cum_s)]:
            np.testing.assert_allclose(off[field],expected,rtol=0,atol=1e-8)
        b.check(np.array_equal(z['served']+z['lost'],y) and np.array_equal(z['end']+z['served'],z['start']),'Balance failure')
        h=int(z['holding_ticks'].sum());l=int(z['lost'].sum());dem=int(y.sum());served=int(z['served'].sum())
        rows.append(dict(week=k,date=sim.week_date(k),scored=k>=3,holding_eur=h/5,shortage_eur=l,cost_eur=(h+5*l)/5,cost_ticks=h+5*l,demand=dem,served=served,lost=l,ending_stock=h,orders=int(q.sum()),fill_rate=served/dem if dem else None))
        frame=off.copy();frame['Demand Proxy']=y;frame['Orders Placed']=q;frame['Week']=k;detail.append(frame.reset_index())
        on,p1,p2=z['end'],z['p1'],z['p2']
    w=rows[2:]; score=sum(i['cost_ticks'] for i in w)/5;setup=sum(i['cost_ticks'] for i in rows[:2])/5
    official=sim.summarize(states)
    np.testing.assert_allclose(official['Cost'],[r['cost_eur'] for r in rows],rtol=0,atol=1e-8)
    b.check(score==sim.score(official) and setup==sim.setup(official),'Official score mismatch')
    dem=sum(i['demand'] for i in w);served=sum(i['served'] for i in w)
    metrics=dict(score_eur=score,setup_eur=setup,total_eur=(sum(i['cost_ticks'] for i in rows))/5,holding_eur=sum(i['ending_stock'] for i in w)/5,shortage_eur=sum(i['lost'] for i in w),demand=dem,served=served,lost=dem-served,fill_rate=served/dem if dem else None,mean_weekly_ending_stock=sum(i['ending_stock'] for i in w)/6,ordered=sum(i['orders'] for i in rows),weekly=rows,all_state_cells_reconciled=True,second_replay_equal=True)
    return metrics,pd.concat(detail,ignore_index=True)

def replay_one(sim,play,bench,d,name,c,n,out):
    calls=[]; checks=0; explanations=[]; audit_inputs=[]; runtime=time.perf_counter()
    def policy(s,f,m,st):
        k=len(calls)+1;t=s.shape[1]; expected=sim.week_date(k-1)
        b.check(t==156+k and s.columns[-1]==expected and s.equals(d['sales'].iloc[:,:t]) and f.equals(d['in_stock'].iloc[:,:t]) and m.equals(d['master']),'Incorrect policy information boundary')
        calls.append(expected)
        if c is None: return bench.policy(s,f,m,st)
        q,bank=adapter(s,f,st,c,n)
        state=state_arrays(st)
        audit_inputs.append((t,state,q.copy()))
        if name==PRIMARY:
            fc=bank.point(t,c.method,c.window);paths=bank.paths(t,c.method,c.window)
            inv=a.projected_stock(state,fc[:,0],fc[:,1]); invpaths=a.projected_stock(tuple(z[:,None] for z in state),paths[:,:,0],paths[:,:,1]);net=paths[:,:,2]-invpaths
            frame=pd.DataFrame(index=s.index);frame['Round']=k;frame['Decision Date']=sim.week_date(k);frame['Arrival Date']=sim.week_date(k+2)
            for col,z in zip(STATE,state):frame[col]=z
            for h in range(3): frame[f'Forecast W+{h+1}']=fc[:,h]
            frame['Projected Before Arrival']=inv;frame['Target Arrival Stock']=c.parameter*fc[:,2];frame['Orders']=q
            for label,tau in [('P10',.1),('P50',.5),('P90',.9)]:frame['Arrival Demand '+label]=a.discrete_quantile(paths[:,:,2],tau)
            frame['Recent False Flags']= (~bank.f[:,-13:]).sum(axis=1)
            # Same-state alternatives; only arrival-week expected cost (not full episode or causal savings).
            for label,qty in [('Recommended',q),('Zero',np.zeros_like(q)),('Coverage3',a.decide(bank,t,state,a.Candidate('coverage','seasonal_masked',13,3))),('Coverage4',a.decide(bank,t,state,a.Candidate('coverage','seasonal_masked',13,4)))]:
                diff=net-qty[:,None];frame[label+' Orders']=qty;frame[label+' Arrival Cost']=np.mean(np.maximum(diff,0)+.2*np.maximum(-diff,0),axis=1);frame[label+' Arrival Stockout Probability']=np.mean(diff>0,axis=1)
            explanations.append(frame.reset_index())
        return pd.Series(q,index=s.index,name='Orders')
    orders,states=play.play(policy,d)
    # Audit outside policy execution: altered future arrays never reach the actual policy adapter.
    if c is not None:
        for t,state,q in audit_inputs:
            x=v.ints(d['sales'],'all sales');flags=d['in_stock'].to_numpy(dtype=bool,copy=True);dates=pd.DatetimeIndex(pd.to_datetime(d['sales'].columns))
            np.testing.assert_array_equal(q,a.decide(a.ForecastBank(x,flags,dates,n),t,state,c));checks+=1
            x[:,t:]+=17;flags[:,t:]=~flags[:,t:]
            np.testing.assert_array_equal(q,a.decide(a.ForecastBank(x,flags,dates,n),t,state,c));checks+=1
    m,detail=reconcile(sim,d,orders,states);m.update(policy=name,config=None if c is None else dict(family=c.family,method=c.method,window=c.window,parameter=c.parameter),policy_last_visible_dates=calls,order_rows_each=[len(q) for q in orders],future_invariance_checks=checks,runtime_seconds=time.perf_counter()-runtime)
    dest=out/name;dest.mkdir(parents=True,exist_ok=True)
    for k,q in enumerate(orders,1):
        b.check(q.index.equals(d['template'].index),'Order template key mismatch');q.to_frame().to_csv(dest/f'Week {k} - {sim.week_date(k)} - Order.csv')
    # Verify actual on-disk CSVs accepted by official scorer.
    disk=sim.read_orders(dest); w,score=sim.simulate(disk,d);b.check(score==m['score_eur'],'CSV score mismatch');m['csv_replay_equal']=True
    detail.to_csv(dest/'states.csv',index=False)
    if explanations: pd.concat(explanations,ignore_index=True).to_csv(dest/'decisions.csv',index=False)
    # Group summaries by department and store format; each partition must reconcile.
    groups=[]; scored=detail[detail.Week>=3].merge(d['master'].reset_index(),on=b.KEY,validate='many_to_one')
    for dim in ['DepartmentGroup','StoreFormat']:
        for group,g in scored.groupby(dim):
            h=int(g[v.END].sum());l=int(g['Missed Sales'].sum());demand=int(g['Demand Proxy'].sum()); served=int(g['Sales'].sum())
            groups.append(dict(dimension=dim,group=str(group),score_eur=(h+5*l)/5,cost_ticks=h+5*l,demand=demand,lost=l,fill_rate=served/demand if demand else None))
        b.check(sum(g['cost_ticks'] for g in groups if g['dimension']==dim)==sum(r['cost_ticks'] for r in m['weekly'][2:]),'Group cost mismatch')
    m['groups']=groups
    return m

def main():
    r=dict(stage='4',status='FAIL');started=time.perf_counter();OUT.mkdir(parents=True,exist_ok=True)
    try:
        lock=verify_freeze();r['freeze_sha256']=LOCK_SHA
        b.lock(OUT/'execution_lock.json',dict(freeze_sha256=LOCK_SHA,replay_code_sha256=b.sha(Path(__file__)),checker_sha256=b.sha(Path(v.__file__)),numpy=np.__version__,pandas=pd.__version__,archive_sha256=v.SHA))
        with tempfile.TemporaryDirectory(prefix='vn2_final_') as temp:
            src=Path(temp);v.extract(ROOT/'data/private'/v.SHA/'original.zip',src);sys.path.insert(0,str(src))
            import vn2_simulate as sim
            import vn2_play as play
            import vn2_benchmark as bench
            d=sim.load(src/'Data');r['fixture']=v.check_fixture(sim)
            configs={'official_benchmark':None,PRIMARY:lock['primary'],**lock['comparators']}
            metrics=[]
            for name,cfg in configs.items():
                m=replay_one(sim,play,bench,d,name,a.Candidate(**cfg) if cfg else None,lock['residual_origins'],OUT);metrics.append(m)
                b.check(m['setup_eur']==913.8,'Setup mismatch')
                if name=='official_benchmark':b.check(m['score_eur']==4334.0,'Official benchmark mismatch')
            primary=next(m for m in metrics if m['policy']==PRIMARY);official=metrics[0];simple=next(m for m in metrics if m['policy']=='stage1_selected')
            r.update(primary=PRIMARY,policies=metrics,comparison=dict(vs_official_eur=round(official['score_eur']-primary['score_eur'],1),vs_official_pct=100*(official['score_eur']-primary['score_eur'])/official['score_eur'],vs_stage1_eur=round(simple['score_eur']-primary['score_eur'],1),vs_stage1_pct=100*(simple['score_eur']-primary['score_eur'])/simple['score_eur'],vs_official_fill_rate_pp=100*(primary['fill_rate']-official['fill_rate'])),future_invariance_checks=sum(m['future_invariance_checks'] for m in metrics))
        r['status']='PASS_FINAL_REPLAY';r['limitations']=['Retrospective held-out episode under a declared protocol, not a blind test or competition entry. Stage 0 benchmark replay was protocol verification only.','Evaluation sales are the official demand proxy, not true unconstrained demand.','All comparators reported; primary remains frozen irrespective of score.','Decision diagnostics use empirical observed-sales paths; same-state alternative costs cover arrival week only.','Original data, third-party code and row-level outputs remain private.']
        r['private_output_hashes']={str(p.relative_to(OUT)).replace('\\','/'):b.sha(p) for p in sorted(OUT.rglob('*.csv'))}
    except Exception as exc:r.update(error=str(exc),traceback=traceback.format_exc());print(r['traceback'],file=sys.stderr)
    r['runtime_seconds']=time.perf_counter()-started;r['environment']=dict(python=sys.version,platform=platform.platform(),numpy=np.__version__,pandas=pd.__version__);b.dump(OUT.parent/'stage4_report.json',r);print(r['status']);return int(r['status']=='FAIL')
if __name__=='__main__':sys.exit(main())
