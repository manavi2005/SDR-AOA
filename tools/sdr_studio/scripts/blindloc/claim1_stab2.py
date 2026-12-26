import sys, math, numpy as np
import vlib as V, localize as L
def run(d, sched, tag):
    idx=np.arange(d['n'])
    blat,blon,score,err=L.localize(d, idx, (V.TRUTH_LAT,V.TRUTH_LON), schedule=sched)
    print(f"  {tag}: n={d['n']} err={err:.2f}km score={score:.3f}", flush=True)
    return err
sched=((20,2.0,5.0),(4.0,0.5,2.0),(1.0,0.2,1.0))
sched_all=((20,2.0,5.0),(4.0,0.5,3.0),(1.0,0.25,2.0))
for session in ['dec8','dec14']:
    print(f"=== {session}: no-nuisance, truth-centred +-20km ===", flush=True)
    es=[]
    for seed in [1,2,3,4,5]:
        d=V.load(session, cap_per_ic=40, seed=seed); es.append(run(d,sched,f"cap40 s{seed}"))
    print(f"   cap40 median={np.median(es):.2f} range=[{min(es):.2f},{max(es):.2f}]", flush=True)
    es2=[]
    for seed in [1,2,3]:
        d=V.load(session, cap_per_ic=120, seed=seed); es2.append(run(d,sched,f"cap120 s{seed}"))
    print(f"   cap120 median={np.median(es2):.2f} range=[{min(es2):.2f},{max(es2):.2f}]", flush=True)
    d=V.load(session); run(d, sched_all, "ALL records")
