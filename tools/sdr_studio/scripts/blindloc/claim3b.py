# Blind: global multi-scale search centred on AIRCRAFT CENTROID (not truth), +-60 km.
import sys, math, numpy as np
import vlib as V, split_exp as S
NS=int(sys.argv[1]) if len(sys.argv)>1 else 4
CAP=int(sys.argv[2]) if len(sys.argv)>2 else 50
sched=((60,5.0,8.0),(12,1.5,4.0),(3.0,0.4,2.0),(0.7,0.1,2.0))
for session in ['dec8','dec14']:
    d=V.load(session, cap_per_ic=CAP, seed=7)
    clat=float(d['lat'].mean()); clon=float(d['lon'].mean())
    cdist=V.haversine_m(clat,clon,V.TRUTH_LAT,V.TRUTH_LON)/1000.0
    print(f"=== {session}: blind, centroid-centred ({clat:.3f},{clon:.3f}) {cdist:.1f}km from truth, +-60km, cap{CAP} ===",flush=True)
    splits=S.make_splits(d, NS, seed=202)
    no=[]; nu=[]
    for si,(tr,te) in enumerate(splits):
        a=S.localize_split(d,tr,te,(clat,clon),False,sched)
        b=S.localize_split(d,tr,te,(clat,clon),True, sched)
        no.append(a[3]); nu.append(b[3])
        print(f"  split{si}: no-nuis err={a[3]:.2f}km (@{a[0]:.3f},{a[1]:.3f}) | semiparam err={b[3]:.2f}km (@{b[0]:.3f},{b[1]:.3f})",flush=True)
    print(f"  NO-NUIS median={np.median(no):.2f} range=[{min(no):.2f},{max(no):.2f}]",flush=True)
    print(f"  SEMIPARAM median={np.median(nu):.2f} range=[{min(nu):.2f},{max(nu):.2f}]",flush=True)
