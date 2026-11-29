"""Build a private offline decision explorer from frozen Stage 4 outputs; no fitting."""
import csv, hashlib, io, json, math, sys, traceback
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
PRIVATE=ROOT/'outputs/private'; SRC=PRIVATE/'stage4'; DEST=PRIVATE/'planner'
PRIMARY='point_arrival_selected'; LOCK='6b2aadf785d2173cfae64715fbd418f065661ef671c5019c99c66f28024be6ba'
NAMES=['official_benchmark',PRIMARY,'official_style_fixed','stage1_selected','net_quantile_selected','expected_arrival_selected']
DATES=['2024-04-15','2024-04-22','2024-04-29','2024-05-06','2024-05-13','2024-05-20']
ARRIVALS=['2024-04-29','2024-05-06','2024-05-13','2024-05-20','2024-05-27','2024-06-03']
BASE=['End Inventory','In Transit W+1','In Transit W+2','Forecast W+1','Forecast W+2','Forecast W+3','Projected Before Arrival','Target Arrival Stock','Orders','Arrival Demand P10','Arrival Demand P50','Arrival Demand P90','Recent False Flags']
ALT=[f'{label} {metric}' for label in ['Recommended','Zero','Coverage3','Coverage4'] for metric in ['Orders','Arrival Cost','Arrival Stockout Probability']]
COLS=BASE+ALT

def check(ok,msg):
    if not ok: raise ValueError(msg)
def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def num(s):
    x=float(s);check(math.isfinite(x) and x>=0,'Invalid numeric value');return int(x) if x.is_integer() else x
def near(a,b): return math.isclose(a,b,rel_tol=1e-9,abs_tol=1e-8)
def load_csv(text): return list(csv.DictReader(io.StringIO(text)))
def load_rounds(decisions,orders,expected=599):
    check(len(decisions)==6*expected,'Wrong decision row count')
    result=[]; prior_keys=None
    for k,raw in enumerate(orders,1):
        order=load_csv(raw); d=[r for r in decisions if int(r['Round'])==k]
        check(len(d)==len(order)==expected,'Wrong round row count')
        keys=[(r['Store'],r['Product']) for r in order]
        check(len(set(keys))==expected and (prior_keys is None or prior_keys==keys),'Duplicate or reordered keys')
        prior_keys=keys
        check([(r['Store'],r['Product']) for r in d]==keys,'Decision and export keys differ')
        rows=[]
        for r,o in zip(d,order):
            check(r['Decision Date']==DATES[k-1] and r['Arrival Date']==ARRIVALS[k-1],'Decision date mismatch')
            vals=[num(r[c]) for c in COLS]; v=dict(zip(COLS,vals)); q=v['Orders']
            check(isinstance(q,int) and q==num(o['Orders'])==v['Recommended Orders'],'Order mismatch')
            inv=max(0,max(0,v['End Inventory']+v['In Transit W+1']-v['Forecast W+1'])+v['In Transit W+2']-v['Forecast W+2'])
            target=1.5*v['Forecast W+3']
            check(near(inv,v['Projected Before Arrival']) and near(target,v['Target Arrival Stock']) and abs(q-max(0,target-inv))<=.50000001,'Decision arithmetic mismatch')
            check(v['Arrival Demand P10']<=v['Arrival Demand P50']<=v['Arrival Demand P90'],'Crossed quantiles')
            check(v['Recent False Flags']<=13 and all(0<=v[c]<=1 for c in ALT if c.endswith('Probability')),'Invalid risk')
            rows.append([r['Store'],r['Product'],*vals])
        result.append(dict(round=k,date=DATES[k-1],arrival=ARRIVALS[k-1],rows=rows,csv=raw,filename=f'Week {k} - {DATES[k-1]} - Order.csv'))
    return result

def render(payload,template):
    # Escape HTML script end markers even if input text contains them.
    safe=json.dumps(payload,ensure_ascii=True,allow_nan=False,separators=(',',':')).replace('<','\\u003c')
    check(template.count('/*__PAYLOAD__*/')==1,'Template marker missing')
    return template.replace('/*__PAYLOAD__*/',safe)

def main():
    report=dict(stage='5A',status='FAIL')
    try:
        r=json.loads((PRIVATE/'stage4_report.json').read_text(encoding='utf-8'));check(r['status']=='PASS_FINAL_REPLAY' and r['freeze_sha256']==LOCK and r['primary']==PRIMARY,'Stage 4 status/freeze mismatch')
        check(r['future_invariance_checks']==60,'Stage 4 invariance mismatch')
        check(len(r['private_output_hashes'])==43,'Unexpected output manifest size')
        for name,h in r['private_output_hashes'].items():
            p=SRC/name;check(p.resolve().is_relative_to(SRC.resolve()) and sha(p)==h,'Output hash mismatch: '+name)
        ps=r['policies'];check([p['policy'] for p in ps]==NAMES,'Unexpected comparison set')
        for p in ps:
            check(p['all_state_cells_reconciled'] and p['second_replay_equal'] and p['csv_replay_equal'],'Replay not verified')
            w=p['weekly'][2:];check(near(sum(x['cost_eur'] for x in w),p['score_eur']) and sum(x['lost'] for x in w)==p['lost'],'Cost reconciliation failed')
        check(ps[0]['score_eur']==4334 and ps[1]['score_eur']==3793.6,'Unexpected reviewed score')
        d=SRC/PRIMARY
        rounds=load_rounds(load_csv((d/'decisions.csv').read_text(encoding='utf-8-sig')),[(d/f'Week {k} - {dt} - Order.csv').read_bytes().decode('utf-8-sig') for k,dt in enumerate(DATES,1)])
        for rnd,w in zip(rounds,ps[1]['weekly']): check(sum(row[2+COLS.index('Orders')] for row in rnd['rows'])==w['orders'],'Round total mismatch')
        payload=dict(columns=['Store','Product']+COLS,rounds=rounds,policies=ps,comparison=r['comparison'])
        DEST.mkdir(parents=True,exist_ok=True); page=DEST/'index.html';page.write_text(render(payload,(ROOT/'app/planner_template.html').read_text(encoding='utf-8')),encoding='utf-8')
        report.update(status='PASS_PLANNER_BUILD',freeze_sha256=LOCK,verified_csv_hashes=len(r['private_output_hashes']),rounds=len(rounds),decision_rows=sum(len(x['rows']) for x in rounds),export_rows_each=[len(x['rows']) for x in rounds],round_order_totals=[w['orders'] for w in ps[1]['weekly'][:6]],score_eur=ps[1]['score_eur'],planner_sha256=sha(page),limitations=['Private offline retrospective explorer, not a live replenishment system.','Arrival-week scenario costs and stockout probabilities are model estimates, not measured outcomes or full-episode savings.','Browser interaction requires local smoke test; HTML embeds private row-level data; do not publish.'])
    except Exception as e: report.update(error=str(e),traceback=traceback.format_exc());print(report['traceback'],file=sys.stderr)
    PRIVATE.mkdir(parents=True,exist_ok=True);(PRIVATE/'stage5a_report.json').write_text(json.dumps(report,indent=2)+'\n',encoding='utf-8');print(report['status']);return int(report['status']=='FAIL')
if __name__=='__main__':sys.exit(main())
