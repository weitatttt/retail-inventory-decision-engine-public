"""Stage 0B: pinned-source audit and unchanged benchmark replay. No policy tuning."""
import argparse, csv, hashlib, json, platform, shutil, sys, tempfile, time, traceback, zipfile
from pathlib import Path
from datetime import date, timedelta
import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
SHA = '582fb9a3849ae3a9250c2108a65562ef9d45abd653cc3e79d28f8b8f9cfdba81'
PREFIX = 'vn2-inventory-competition/'
KEY = ['Store','Product']
END = 'End Inventory'; P1 = 'In Transit W+1'; P2 = 'In Transit W+2'
DATES = [(date(2021,4,12)+timedelta(weeks=i)).isoformat() for i in range(165)]
FILES = ['README.md','vn2_simulate.py','vn2_play.py','vn2_benchmark.py', 'Data/Week 0 - In Stock.csv','Data/Week 0 - Master.csv','Data/Week 0 - Submission Template.csv','Data/Week 0 - 2024-04-08 - Initial State.csv'] + [f'Data/Week {k} - {DATES[156+k]} - Sales.csv' for k in range(9)]

def require(ok, msg):
    if not ok: raise ValueError(msg)

def digest(path): return hashlib.sha256(path.read_bytes()).hexdigest()

def extract(archive, dest):
    require(digest(archive)==SHA, 'Archive differs from reviewed Stage 0A version; stop for review')
    with zipfile.ZipFile(archive) as z:
        names = [x.filename for x in z.infolist() if not x.is_dir()]
        require(sorted(names)==sorted(PREFIX+x for x in FILES), 'Unexpected archive members')
        for name in FILES:
            # Exact reviewed allowlist; no untrusted path extraction.
            p = dest/name; p.parent.mkdir(parents=True,exist_ok=True); p.write_bytes(z.read(PREFIX+name))

def table(path):
    with path.open(encoding='utf-8-sig',newline='') as f:
        rows=csv.reader(f); header=next(rows)
        require(len(header)==len(set(header)), f'Duplicate headers: {path.name}')
        require(all(len(row)==len(header) for row in rows), f'Ragged rows: {path.name}')
    a=pd.read_csv(path)
    require(list(a.columns[:2])==KEY, f'Invalid keys: {path.name}')
    require(len(a)==599 and not a[KEY].duplicated().any() and not a[KEY].isna().any().any(), f'Invalid row grain: {path.name}')
    require(not a.isna().any().any(), f'Missing cells: {path.name}')
    return a.set_index(KEY)

def ints(a, name):
    x=a.to_numpy(dtype=float)
    require(np.isfinite(x).all() and (x>=0).all() and (x==np.floor(x)).all(), f'Invalid nonnegative integer values: {name}')
    return x.astype(np.int64)

def step(on, p1, p2, demand, order):
    start=on+p1; served=np.minimum(start,demand); lost=demand-served; end=start-served
    return dict(start=start,served=served,lost=lost,end=end,p1=p2,p2=order,holding_ticks=end,shortage_ticks=5*lost)

def check_fixture(sim):
    # two weeks of lead time, shortages, excess, pipeline not charged, no backorders
    idx=pd.MultiIndex.from_tuples([(1,1)],names=KEY)
    def series(x): return pd.Series([x],index=idx)
    prev=pd.DataFrame({END:[2],P1:[1],P2:[0],'Cumulative Holding Cost':[0.0],'Cumulative Shortage Cost':[0.0]},index=idx)
    expected=[(3,3,1,0,0,5),(0,0,2,0,5,0),(5,2,0,3,0,0)]
    for d,q,e in zip([4,2,2],[5,0,0],expected):
        r=step(prev[END].to_numpy(),prev[P1].to_numpy(),prev[P2].to_numpy(),np.array([d]),np.array([q]))
        off=sim.play_week(prev,series(d),series(q))
        fields=['Start Inventory','Sales','Missed Sales',END,P1,P2]
        require(tuple(int(off[f].iloc[0]) for f in fields)==e,'Official fixture mismatch')
        require(tuple(int(r[f][0]) for f in ['start','served','lost','end','p1','p2'])==e,'Independent fixture mismatch')
        require(abs(float(off['Holding Cost'].iloc[0])-e[3]/5)<1e-9 and float(off['Shortage Cost'].iloc[0])==e[2],'Fixture cost mismatch')
        prev=off
    return 'PASS: three hand-calculated transitions, costs and two-week arrival'

def audit(src, r):
    data=src/'Data'; sales=[]; profiles={}
    def read(name):
        a=table(data/name); profiles[name]={'rows':len(a),'columns_including_keys':len(a.columns)+2,'duplicate_keys':0,'missing_cells':0}; return a
    for k in range(9):
        a=read(f'Week {k} - {DATES[156+k]} - Sales.csv'); require(list(a.columns)==DATES[:157+k],f'Unexpected date axis week {k}'); ints(a,f'sales{k}'); sales.append(a)
    hist=sales[0]; idx=hist.index
    require(idx.get_level_values(0).nunique()==67 and idx.get_level_values(1).nunique()==297,'Unexpected store/product counts')
    flags=read('Week 0 - In Stock.csv'); master=read('Week 0 - Master.csv'); initial=read('Week 0 - 2024-04-08 - Initial State.csv'); template=read('Week 0 - Submission Template.csv')
    for a in sales+[flags,master,initial,template]: require(a.index.equals(idx),'Row ordering or key mismatch')
    for k in range(1,9): require(sales[k].iloc[:,:-1].equals(sales[k-1]),f'Sales prefix revised at week {k}')
    require(list(flags.columns)==DATES and all(pd.api.types.is_bool_dtype(t) for t in flags.dtypes),'Unexpected flag axis or coding')
    require(list(master.columns)==['ProductGroup','Division','Department','DepartmentGroup','StoreFormat','Format'],'Master columns differ')
    for col in master.columns:
        by='Store' if col in ['StoreFormat','Format'] else 'Product'
        require(master.groupby(level=by)[col].nunique().max()==1,f'Hierarchy conflict: {col}')
    for col in [END,P1,P2]: require(col in initial,'Missing state column '+col)
    state=ints(initial[[END,P1,P2]],'initial state')
    for col in ['Cumulative Holding Cost','Cumulative Shortage Cost']:
        require(col in initial and np.isfinite(initial[col].to_numpy(dtype=float)).all(),f'Invalid initial {col}')
    require(len(template.columns)==1,'Unexpected order template width')
    x=ints(hist,'history'); f=flags[hist.columns].to_numpy(); positives=(x>0).sum(axis=1)
    r['data_contract']={'table_profiles':profiles,'grain':'Store x Product x Monday week (sales/flags stored wide)','series':len(idx),'stores':67,'products':297,'historical_weeks':157,'history_first':DATES[0],'history_last':DATES[156],'evaluation_first':DATES[157],'evaluation_last':DATES[-1],'sales_prefix_checks':8,'all_keys_and_row_order_match':True,'hierarchy_product_store_consistent':True,'historical_cells':int(x.size),'sales_total':int(x.sum()),'sales_mean':float(x.mean()),'sales_quantiles_0_25_50_75_95_99_100':np.quantile(x,[0,.25,.5,.75,.95,.99,1]).tolist(),'zero_cells':int((x==0).sum()),'zero_fraction':float((x==0).mean()),'all_zero_series':int((positives==0).sum()),'series_with_at_least_half_zero_weeks':int((positives<=78).sum()),'adi_quantiles_positive_series':np.quantile(157/positives[positives>0],[0,.25,.5,.75,1]).tolist() if (positives>0).any() else [],'historical_false_flags':int((~f).sum()),'historical_false_flag_fraction':float((~f).mean()),'historical_zero_with_false_flag':int(((x==0)&(~f)).sum()),'initial_totals':dict(zip([END,P1,P2],map(int,state.sum(axis=0)))),'initial_columns':list(initial.columns),'submission_columns':KEY+list(template.columns),'flag_semantics':'End-of-week stock positive, not full-week availability; false implies potentially censored sales, not measured lost demand.'}
    # Write only historical inputs to development. Entire original archive remains private.
    dev=ROOT/'data'/'development'; dev.mkdir(parents=True,exist_ok=True)
    for name,a in [('sales.csv',hist),('in_stock.csv',flags[hist.columns]),('master.csv',master)]: a.to_csv(dev/name)
    r['development_files']={p.name:digest(p) for p in [dev/'sales.csv',dev/'in_stock.csv',dev/'master.csv']}
    return sales,flags,master,initial,template

def replay(src, tables, r):
    sys.path.insert(0,str(src))
    import vn2_simulate as sim
    import vn2_play as play
    import vn2_benchmark as bench
    sales,flags,master,initial,template=tables
    r['fixture']=check_fixture(sim)
    d=sim.load(src/'Data'); calls=[]
    def wrapped(s,f,m,st):
        k=len(calls); require(s.equals(sales[k]) and f.equals(flags[s.columns]) and m.equals(master),'Policy received incorrect information prefix')
        require(s.columns[-1]==DATES[156+k],'Future data reached policy')
        calls.append(s.columns[-1]); return bench.policy(s,f,m,st)
    t=time.perf_counter(); orders,states=play.play(wrapped,d); elapsed=time.perf_counter()-t
    require(len(calls)==6 and len(orders)==6 and len(states)==9,'Wrong number of rounds')
    rescored=sim.run(orders,d); weekly=sim.summarize(states); replay_weekly=sim.summarize(rescored)
    pd.testing.assert_frame_equal(weekly,replay_weekly)
    on,p1,p2=(initial[c].to_numpy(dtype=np.int64) for c in [END,P1,P2]); week_rows=[]; cum_h=initial['Cumulative Holding Cost'].to_numpy(dtype=float); cum_s=initial['Cumulative Shortage Cost'].to_numpy(dtype=float)
    for k in range(1,9):
        q=ints(orders[k-1].to_frame(),f'order{k}').ravel() if k<=6 else np.zeros(len(on),dtype=np.int64)
        if k<=6: require(orders[k-1].index.equals(initial.index),'Order key mismatch')
        demand=sales[k][DATES[156+k]].to_numpy(dtype=np.int64); s=step(on,p1,p2,demand,q); off=states[k]
        pd.testing.assert_frame_equal(off,rescored[k])
        for field,local in [('Start Inventory','start'),('Sales','served'),('Missed Sales','lost'),(END,'end'),(P1,'p1'),(P2,'p2')]: np.testing.assert_array_equal(off[field].to_numpy(),s[local])
        np.testing.assert_allclose(off['Holding Cost'].to_numpy(),s['holding_ticks']/5,rtol=0,atol=1e-9); np.testing.assert_allclose(off['Shortage Cost'].to_numpy(),s['shortage_ticks']/5,rtol=0,atol=1e-9)
        cum_h=cum_h+s['holding_ticks']/5; cum_s=cum_s+s['shortage_ticks']/5
        np.testing.assert_allclose(off['Cumulative Holding Cost'],cum_h,rtol=0,atol=1e-8); np.testing.assert_allclose(off['Cumulative Shortage Cost'],cum_s,rtol=0,atol=1e-8)
        ticks=int(s['holding_ticks'].sum()+s['shortage_ticks'].sum()); require(abs(weekly.loc[k,'Cost']-ticks/5)<1e-8,'Weekly cost discrepancy')
        week_rows.append({'week':k,'scored':k>=3,'holding_eur':int(s['holding_ticks'].sum())/5,'shortage_eur':int(s['shortage_ticks'].sum())/5,'cost_eur':ticks/5,'cost_ticks':ticks})
        on,p1,p2=s['end'],s['p1'],s['p2']
    setup=sum(w['cost_ticks'] for w in week_rows[:2])/5; score=sum(w['cost_ticks'] for w in week_rows[2:])/5
    r['benchmark_private_protocol_check']={'setup_eur':setup,'score_eur':score,'official_setup_eur':sim.setup(weekly),'official_score_eur':sim.score(weekly),'expected_setup_eur':913.8,'expected_score_eur':4334.0,'weekly':week_rows,'rounds':len(calls),'policy_last_visible_dates':calls,'order_rows_each':[len(o) for o in orders],'all_state_cells_reconciled':True,'official_second_replay_equal':True,'runtime_seconds':elapsed,'score_precision_eur':0.2}
    require(setup==sim.setup(weekly)==913.8 and score==sim.score(weekly)==4334.0,'Published benchmark mismatch; stop without tuning')

def main():
    p=argparse.ArgumentParser(); p.add_argument('--archive',type=Path,default=ROOT/'data'/'private'/SHA/'original.zip'); a=p.parse_args()
    out=ROOT/'outputs'/'private'/'benchmark_report.json'; out.parent.mkdir(parents=True,exist_ok=True)
    r={'stage':'0B','status':'FAIL','archive_sha256':SHA,'environment':{'python':sys.version,'platform':platform.platform(),'numpy':np.__version__,'pandas':pd.__version__},'licence':'Bundled README permits use with citation; no explicit redistribution licence found in Stage 0A. Publish own code and acquisition instructions only.','source_url':'https://supchains.com/downloads/vn2-inventory-competition.zip'}
    try:
        with tempfile.TemporaryDirectory(prefix='vn2_private_') as t:
            src=Path(t); extract(a.archive,src); tables=audit(src,r); replay(src,tables,r)
        r['status']='PASS_REPLAY_PENDING_PROTOCOL_FREEZE'; r['remaining_gate']='Review historical validation schedule and future-invariance tests before fitting; public redistribution excluded.'
    except Exception as e:
        r['error']=str(e); r['traceback']=traceback.format_exc(); print(r['traceback'],file=sys.stderr)
    out.write_text(json.dumps(r,indent=2,allow_nan=False),encoding='utf-8'); print(f'{r["status"]}: {out}'); return int(r['status']=='FAIL')

if __name__=='__main__': sys.exit(main())
