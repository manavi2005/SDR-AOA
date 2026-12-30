# Fair baseline: plain parametric model, ALL aircraft, balanced per-aircraft weighting.
# Same truth-centred +-10km bounds as 3a. No nuisance. Compare to semiparam median (0.85/1.23).
import numpy as np, vlib as V, localize as L
sched=((10,1.0,5.0),(2.0,0.25,3.0),(0.5,0.1,2.0))
for session in ['dec8','dec14']:
    es=[]
    for cap in [40,50,80]:
        row=[]
        for seed in [11,12,13]:
            d=V.load(session,cap_per_ic=cap,seed=seed)
            idx=np.arange(d['n'])
            _,_,sc,err=L.localize(d,idx,(V.TRUTH_LAT,V.TRUTH_LON),schedule=sched)
            row.append(err)
        print(f"{session} cap{cap} all-aircraft no-nuis +-10km: errs={['%.2f'%x for x in row]} median={np.median(row):.2f}",flush=True)
