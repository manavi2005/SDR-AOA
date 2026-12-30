import sys, math, numpy as np
import vlib as V, split_exp as S

def iqr(x):
    x=np.sort(np.array(x)); return np.percentile(x,25), np.percentile(x,75)

NS=int(sys.argv[1]) if len(sys.argv)>1 else 8
CAP=int(sys.argv[2]) if len(sys.argv)>2 else 50
sched=((10,1.0,5.0),(2.0,0.25,3.0),(0.5,0.1,2.0))
for session in ['dec8','dec14']:
    d=V.load(session, cap_per_ic=CAP, seed=7)
    splits=S.make_splits(d, NS, seed=101)
    no=[]; nu=[]; imp=[]
    print(f"=== {session}: {NS} splits, cap{CAP}, truth-centred +-10km ===", flush=True)
    for si,(tr,te) in enumerate(splits):
        _,_,_,e_no=S.localize_split(d,tr,te,(V.TRUTH_LAT,V.TRUTH_LON),use_nuisance=False,schedule=sched)
        _,_,_,e_nu=S.localize_split(d,tr,te,(V.TRUTH_LAT,V.TRUTH_LON),use_nuisance=True, schedule=sched)
        no.append(e_no); nu.append(e_nu); imp.append(e_no-e_nu)
        print(f"  split{si}: no-nuis={e_no:.2f}km  semiparam={e_nu:.2f}km  improve={e_no-e_nu:+.2f}km", flush=True)
    q1n,q3n=iqr(no); q1u,q3u=iqr(nu)
    pos=sum(1 for x in imp if x>0)
    print(f"  NO-NUIS   median={np.median(no):.2f} IQR=[{q1n:.2f},{q3n:.2f}] worst={max(no):.2f}", flush=True)
    print(f"  SEMIPARAM median={np.median(nu):.2f} IQR=[{q1u:.2f},{q3u:.2f}] worst={max(nu):.2f}", flush=True)
    print(f"  improvement median={np.median(imp):+.2f}km, positive in {pos}/{NS} splits", flush=True)
