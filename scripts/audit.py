"""Stage 0A: inspect source bytes; never execute third-party Python or fit models."""
import argparse
import collections as C
import csv
import datetime as dt
import hashlib
import io
import json
import math
import os
from pathlib import Path, PurePosixPath
import platform
import re
import shutil
import statistics
import stat
import sys
import time
import zipfile

ROOT = Path(__file__).resolve().parents[1]
SOURCE = 'https://supchains.com/vn2-inventory-competition/'
REQUIRED = {'sales0','flags0','master','initial','vn2_play.py','vn2_simulate.py','vn2_benchmark.py','readme.md'} | {f'eval{i}' for i in range(1,9)}


def role(name):
    name = PurePosixPath(name.replace('\\','/')).name.lower()
    normalized = re.sub(r'[^a-z0-9]+',' ',name).strip()
    m = re.fullmatch(r'week (\d+) sales csv',normalized)
    if m:
        n = int(m[1]); return 'sales0' if n == 0 else f'eval{n}'
    return {'week 0 in stock csv':'flags0','week 0 master csv':'master','week 0 initial state csv':'initial'}.get(normalized,name)


def sha(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''): h.update(b)
    return h.hexdigest()


def choose_archive(explicit):
    if explicit: return Path(explicit).expanduser().resolve(strict=True)
    candidates = set()
    for folder in [Path.home()/'Downloads', ROOT, Path.cwd()]:
        for p in folder.glob('*.zip'):
            try:
                with zipfile.ZipFile(p) as z:
                    roles = {role(x.filename) for x in z.infolist() if not x.is_dir()}
                    if {'sales0','flags0','initial'} <= roles: candidates.add(p.resolve())
            except (OSError,zipfile.BadZipFile): pass
    if len(candidates) != 1:
        raise ValueError(f'Expected one VN2 ZIP in Downloads or project folder; found {len(candidates)}. Supply -Archive with its full path.')
    return candidates.pop()


def safe_members(z):
    seen=set(); members=[]; total=0
    for m in z.infolist():
        raw=m.filename.replace('\\','/'); p=PurePosixPath(raw)
        if not raw or p.is_absolute() or '..' in p.parts or any(':' in x or x.rstrip(' .') != x or re.search(r'[<>"|?*\x00-\x1f]',x) or re.fullmatch(r'(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\..*)?',x,re.I) for x in p.parts):
            raise ValueError(f'Unsafe archive path: {raw!r}')
        if stat.S_ISLNK(m.external_attr >> 16) or m.flag_bits & 1:
            raise ValueError('Symlink or encrypted archive entry refused')
        key=str(p).casefold()
        if key in seen: raise ValueError(f'Duplicate archive path: {raw}')
        seen.add(key)
        if m.is_dir(): continue
        total += m.file_size
        if m.file_size > 100_000_000 or total > 300_000_000: raise ValueError('Unexpected archive expansion size')
        members.append((m,p))
    return members


def date(s):
    for fmt in ('%Y-%m-%d','%Y/%m/%d','%Y-%m-%d %H:%M:%S','%Y-%m-%dT%H:%M:%S'):
        try: return dt.datetime.strptime(s.strip(),fmt).date()
        except ValueError: pass
    return None


def norm(s): return re.sub(r'[^a-z0-9]','',s.lower())


def keys_for(header):
    groups=[{'store','storeid','storecode','idstore','shop','shopid','location','locationid'}, {'product','productid','productcode','idproduct','sku','skuid','item','itemid'}]
    out=[]
    for group in groups:
        hits=[i for i,h in enumerate(header) if norm(h) in group]
        if len(hits)!=1: return None
        out.append(hits[0])
    return out


def missing(s): return s.strip().lower() in {'','na','nan','null','none','n/a'}


def numeric(v):
    try:
        f=float(v); return f if math.isfinite(f) else None
    except (ValueError,TypeError): return None


def quantiles(values):
    if not values: return None
    a=sorted(values)
    def q(p):
        i=(len(a)-1)*p; lo=int(i); hi=min(lo+1,len(a)-1); return a[lo]+(i-lo)*(a[hi]-a[lo])
    return {'min':a[0],'p25':q(.25),'median':q(.5),'p75':q(.75),'p90':q(.9),'p99':q(.99),'max':a[-1],'mean':statistics.fmean(a)}


def number_summary(values):
    v=[numeric(x) for x in values if not missing(x)]; good=[x for x in v if x is not None]
    return {'nonmissing':len(v),'nonnumeric_or_nonfinite':len(v)-len(good),'negative':sum(x<0 for x in good),'fractional':sum(not x.is_integer() for x in good),'zero':sum(x==0 for x in good),'sum':sum(good),'distribution':quantiles(good)}


def read_table(path, kind):
    with path.open(encoding='utf-8-sig',newline='') as f:
        reader=csv.reader(f); header=next(reader); rows=list(reader)
    width=len(header); bad=sum(len(r)!=width for r in rows)
    if bad: raise ValueError(f'{kind}: {bad} ragged CSV rows')
    idx=keys_for(header); ds=[(i,date(h)) for i,h in enumerate(header) if date(h) is not None]
    dates=[d for i,d in ds]; di=[i for i,d in ds]
    keylist=[tuple(r[i] for i in idx) for r in rows] if idx is not None else None
    p={'rows':len(rows),'columns':width,'header':header,'duplicate_headers':width-len(set(header)),
       'missing_cells':sum(missing(v) for r in rows for v in r),'duplicate_full_rows':len(rows)-len(set(map(tuple,rows))),
       'key_columns':[header[i] for i in idx] if idx is not None else None,
       'duplicate_keys':len(keylist)-len(set(keylist)) if keylist is not None else None,
       'missing_key_rows':sum(any(missing(v) for v in k) for k in keylist) if keylist is not None else None,
       'unique_stores':len({k[0] for k in keylist}) if keylist is not None else None,
       'unique_products':len({k[1] for k in keylist}) if keylist is not None else None,
       'date_count':len(dates),'first_date':min(dates).isoformat() if dates else None,'last_date':max(dates).isoformat() if dates else None,
       'date_order_strict':all(b>a for a,b in zip(dates,dates[1:])) if dates else None,
       'date_gap_days':dict(C.Counter((b-a).days for a,b in zip(dates,dates[1:]))) if dates else {},
       'non_date_non_key_columns':[h for i,h in enumerate(header) if i not in (idx or []) and i not in di]}
    if kind=='sales0':
        vals=[r[i] for r in rows for i in di]; p['sales_cells']=number_summary(vals)
        p['zero_share_observed_numeric']=p['sales_cells']['zero']/max(1,p['sales_cells']['nonmissing']-p['sales_cells']['nonnumeric_or_nonfinite'])
        counts=[sum(numeric(r[i]) is not None and numeric(r[i])>0 for i in di) for r in rows]
        p['positive_weeks_per_series']=quantiles(counts); p['all_zero_complete_series']=sum(all(numeric(r[i])==0 for i in di) for r in rows) if di else None
        p['adi_weeks_per_nonzero_occurrence']=quantiles([len(di)/n for n,r in zip(counts,rows) if n and all(numeric(r[i]) is not None for i in di)])
    elif kind=='flags0':
        p['flag_values']=dict(C.Counter(r[i] for r in rows for i in di))
    elif kind=='initial':
        p['state_columns']={h:number_summary([r[i] for r in rows]) for i,h in enumerate(header) if i not in (idx or [])}
    elif kind=='master':
        p['hierarchy_columns']={}
        for i,h in enumerate(header):
            if i in (idx or []): continue
            entry={'distinct':len({r[i] for r in rows}),'missing':sum(missing(r[i]) for r in rows)}
            if keylist is not None:
                for j,label in enumerate(('store','product')):
                    grouped=C.defaultdict(set)
                    for k,r in zip(keylist,rows): grouped[k[j]].add(r[i])
                    entry[f'{label}_with_multiple_values']=sum(len(v)>1 for v in grouped.values())
            p['hierarchy_columns'][h]=entry
    elif kind.startswith('eval'):
        # Structural audit only: do not export quantities, distributions, or any future demand-derived feature.
        pass
    return p,keylist,header,rows,di


def fixture():
    # Costs in integer fifths of EUR. Orders at start of week t arrive at start t+2.
    def transition(end,arrival,demand):
        assert all(type(x) is int and x>=0 for x in (end,arrival,demand))
        start=end+arrival; sold=min(start,demand); lost=demand-sold; ending=start-sold
        assert ending+sold==start and sold+lost==demand
        return ending,lost,ending+5*lost
    orders=[23,4,5,1,6,15]; demand=[5,8,4,10,11,10,7,5]; end=7; costs=[]; endings=[]; losts=[]
    for i,d in enumerate(demand):
        arrival=[0,5][i] if i<2 else orders[i-2]
        end,lost,cost=transition(end,arrival,d); costs.append(cost); endings.append(end); losts.append(lost)
    assert costs==[2,5,19,13,7,10,5,10] and endings==[2,0,19,13,7,0,0,10] and losts==[0,1,0,0,0,2,1,0]
    assert transition(4,0,0)==(4,0,4) and transition(0,0,9)==(0,9,45) and transition(0,0,0)==(0,0,0)
    return {'status':'PASS','basis':'organiser public worked example, independent arithmetic; NOT official code reconciliation','week_cost_eur':[x/5 for x in costs],'scored_cost_eur':sum(costs[2:])/5,'unscored_cost_eur':sum(costs[:2])/5}


def audit(archive,root):
    t=time.perf_counter(); digest=sha(archive); private=root/'data'/'private'/digest
    private.mkdir(parents=True,exist_ok=True)
    original=private/'original.zip'
    if not original.exists(): shutil.copyfile(archive,original)
    if sha(original)!=digest: raise ValueError('Preserved archive hash mismatch')
    r={'stage':'0A','status':'BLOCKED_PENDING_OFFICIAL_REPLAY_AND_REVIEW','source_page':SOURCE,'archive_name':archive.name,'archive_sha256':digest,'archive_bytes':archive.stat().st_size,'audit_utc':dt.datetime.now(dt.timezone.utc).isoformat(),'source_download_url':None,'archive_files':[],'checks':{},'tables':{},'source_text_private_review':{},'fixture':fixture(),'environment':{'python':sys.version,'platform':platform.platform(),'machine':platform.machine(),'cpu_count':os.cpu_count(),'venv':sys.prefix!=sys.base_prefix,'dependency_strategy':'stdlib only for audit; official replay deps pending inspection'}}
    # Browser provenance, when present; redact any signed query strings from returned evidence.
    try:
        ads=Path(str(archive)+':Zone.Identifier').read_text(encoding='utf-8',errors='replace')
        from urllib.parse import urlsplit,urlunsplit
        for field in ('HostUrl','ReferrerUrl'):
            m=re.search(r'^'+field+r'=(.+)$',ads,re.M)
            if m:
                u=urlsplit(m[1].strip()); r[field]=urlunsplit((u.scheme,u.hostname or '',u.path,'',''))
                if field=='HostUrl': r['source_download_url']=r[field]
    except (OSError,ValueError): pass
    byrole={}; duplicates=[]
    with zipfile.ZipFile(original) as z:
        for member,p in safe_members(z):
            k=role(str(p)); group='sealed_evaluation' if re.fullmatch(r'eval\d+',k) else 'historical' if k in {'sales0','flags0','master','initial'} else 'official_source'
            target=private/group/Path(*p.parts); target.parent.mkdir(parents=True,exist_ok=True)
            if not target.resolve().is_relative_to(private.resolve()): raise ValueError('Extraction target outside private directory')
            payload=z.read(member)
            if target.exists() and target.read_bytes()!=payload: raise ValueError('Extracted bytes changed: '+str(p))
            if not target.exists(): target.write_bytes(payload)
            r['archive_files'].append({'path':str(p),'role':k,'group':group,'bytes':member.file_size,'sha256':sha(target)})
            if k in byrole and k in REQUIRED: duplicates.append(k)
            byrole[k]=target
            if k.endswith('.py') or k.startswith(('readme','license','licence','copying','requirements')) or k in {'pyproject.toml','environment.yml'}:
                if member.file_size<=200_000:
                    r['source_text_private_review'][str(p)]=payload.decode('utf-8-sig',errors='replace')
                else: r['source_text_private_review'][str(p)]='OMITTED: >200 KB; manual review required'
    r['checks']['missing_expected_roles']=sorted(REQUIRED-byrole.keys()); r['checks']['duplicate_expected_roles']=duplicates
    if duplicates: raise ValueError('Ambiguous required archive roles: '+str(duplicates))
    tables={}
    for k in ['sales0','flags0','master','initial']+[f'eval{i}' for i in range(1,9)]:
        if k not in byrole: continue
        try:
            obj=read_table(byrole[k],k); r['tables'][k]=obj[0]; tables[k]=obj
        except (ValueError,OSError,UnicodeError) as e: r['tables'][k]={'error':str(e)}
    base=tables.get('sales0'); checks=r['checks']
    if base and base[1] is not None:
        for k,obj in tables.items():
            if k=='sales0': continue
            kk=obj[1]; obj[0]['key_set_matches_sales0']=set(kk)==set(base[1]) if kk is not None else None
            obj[0]['key_order_matches_sales0']=kk==base[1] if kk is not None else None
        checks['published_dimensions_match']={'series':base[0]['rows']==599,'stores':base[0]['unique_stores']==67,'products':base[0]['unique_products']==297,'history_weeks':base[0]['date_count']==157}
        flags=tables.get('flags0')
        if flags:
            bd=[base[2][i] for i in base[4]]; fd=[flags[2][i] for i in flags[4]]
            checks['stock_date_headers_match_sales']=bd==fd
            if flags[1] is not None and len(set(flags[1]))==len(flags[1]) and len(set(base[1]))==len(base[1]) and bd==fd and set(flags[1])==set(base[1]):
                mapping=dict(zip(flags[1],flags[3])); agg=C.defaultdict(C.Counter)
                for k,row in zip(base[1],base[3]):
                    fr=mapping[k]
                    for si,fi in zip(base[4],flags[4]):
                        val=numeric(row[si]); agg[fr[fi]]['cells']+=1
                        agg[fr[fi]]['sales_zero' if val==0 else 'sales_positive' if val is not None and val>0 else 'sales_other_or_missing']+=1
                r['stock_flag_sales_cross_tab']={k:dict(v) for k,v in agg.items()}
    checks['critical_schema_review_items']=[]
    for k,p in r['tables'].items():
        if 'error' in p or p.get('key_columns') is None or p.get('duplicate_keys') or p.get('missing_key_rows') or p.get('duplicate_headers') or (k!='sales0' and p.get('key_set_matches_sales0') is not True): checks['critical_schema_review_items'].append(k)
    checks['license_candidates']=[x['path'] for x in r['archive_files'] if PurePosixPath(x['path']).name.lower().startswith(('license','licence','copying'))]
    r['elapsed_seconds']=round(time.perf_counter()-t,3)
    r['remaining_gate_items']=['Inspect exact README and code, confirm licensing, keys, dates, flags and state semantics','Pin compatible official replay dependencies; run unchanged official benchmark privately','Reconcile official weeks 3–8 and per-week outputs against independent transition checker','Lock historical validation dates and leakage boundaries before fitting']
    return r


def main():
    parser=argparse.ArgumentParser(); parser.add_argument('--archive'); args=parser.parse_args()
    out=ROOT/'outputs'/'private'; out.mkdir(parents=True,exist_ok=True); dest=out/'feasibility_report.json'
    try:
        r=audit(choose_archive(args.archive),ROOT)
    except Exception as e:
        r={'stage':'0A','status':'BLOCKED','error':f'{type(e).__name__}: {e}'}
    temp=dest.with_suffix('.tmp'); temp.write_text(json.dumps(r,indent=2,ensure_ascii=False,allow_nan=False),encoding='utf-8'); temp.replace(dest)
    print('Status:',r['status']); print('Report:',dest)
    if 'error' in r: print(r['error']); return 1
    print('Archive SHA-256:',r['archive_sha256']); print('Missing expected files:',r['checks']['missing_expected_roles']); print('Public arithmetic fixture:',r['fixture']['status']); print('Official benchmark: NOT RUN'); return 0

if __name__=='__main__': raise SystemExit(main())
