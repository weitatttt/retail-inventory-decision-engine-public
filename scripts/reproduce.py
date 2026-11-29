"""Run the exact Windows replay in a fresh clone; raw data stays local."""
import argparse, hashlib, json, os, shutil, subprocess, sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
SHA='582fb9a3849ae3a9250c2108a65562ef9d45abd653cc3e79d28f8b8f9cfdba81'
LOCK='6b2aadf785d2173cfae64715fbd418f065661ef671c5019c99c66f28024be6ba'
STAGES=[('verify_benchmark','benchmark_report','PASS_REPLAY_PENDING_PROTOCOL_FREEZE'),('historical_baselines','stage1_report','PASS_HISTORICAL_BASELINES'),('arrival_policies','stage2_report','PASS_ARRIVAL_EXPERIMENT'),('robustness_freeze','stage3_report','PASS_FROZEN_FOR_FINAL'),('final_replay','stage4_report','PASS_FINAL_REPLAY'),('build_planner','stage5a_report','PASS_PLANNER_BUILD')]
def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def require(x,msg):
    if not x: raise RuntimeError(msg)
def run(*args): subprocess.run([str(a) for a in args],cwd=ROOT,check=True)
def main():
    ap=argparse.ArgumentParser();ap.add_argument('--archive',required=True,type=Path);a=ap.parse_args()
    require(os.name=='nt' and sys.version_info[:2]==(3,13),'Exact full replay is Windows CPython 3.13 only; run synthetic tests separately on other platforms.')
    src=a.archive.resolve(strict=True);require(sha(src)==SHA,'Official archive hash differs; stop rather than retune.')
    venv=ROOT/'.venv'; py=venv/'Scripts/python.exe'
    if not py.exists(): run(sys.executable,'-m','venv',venv)
    run(py,'-m','pip','install','--only-binary=:all:','-r','requirements-replay.txt');run(py,'-m','pip','check')
    run(py,'-c',"import numpy,pandas; assert numpy.__version__=='2.3.5' and pandas.__version__=='2.2.3'")
    run(py,'-m','unittest','discover','-s','tests','-v')
    target=ROOT/'data/private'/SHA/'original.zip';target.parent.mkdir(parents=True,exist_ok=True)
    if not target.exists(): shutil.copyfile(src,target)
    require(sha(target)==SHA,'Existing archive differs')
    for script,report,status in STAGES:
        run(py,'scripts/'+script+'.py');r=json.loads((ROOT/'outputs/private'/(report+'.json')).read_text(encoding='utf-8'));require(r['status']==status,'Stage failed: '+script)
    f=json.loads((ROOT/'outputs/private/stage4_report.json').read_text());p=json.loads((ROOT/'outputs/private/stage5a_report.json').read_text())
    require(f['freeze_sha256']==LOCK and f['primary']=='point_arrival_selected','Freeze mismatch')
    require({x['policy']:x['score_eur'] for x in f['policies']}=={'official_benchmark':4334.,'point_arrival_selected':3793.6,'official_style_fixed':4334.,'stage1_selected':3901.,'net_quantile_selected':3865.8,'expected_arrival_selected':3750.2},'Published scores differ')
    require(f['future_invariance_checks']==60 and p['verified_csv_hashes']==43 and p['decision_rows']==3594 and p['export_rows_each']==[599]*6,'Final checks differ')
    print('PASS: frozen scores, 43 private output hashes, 3,594 decisions and six valid order files.')
if __name__=='__main__':main()
