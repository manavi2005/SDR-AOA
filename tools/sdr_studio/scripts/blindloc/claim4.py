# Identifiability: does the nuisance ABSORB receiver-position info or SHARPEN it?
import math, numpy as np
import vlib as V, split_exp as S

def coh_at(d, rlat, rlon, tr, te, use_nuis):
    az,el=V.az_el_from(rlat,rlon,V.TRUTH_ALT,d['lat'],d['lon'],d['alt'])
    azt,elt=az[tr],el[tr]; pg=np.radians(np.arange(0,360,1.0))
    gt=V.build_g(azt,elt,pg); _,k,_=V.resultant_over_psi(d['dphi'][tr],d['coh'][tr],gt); psi=pg[k]
    # train coherence
    gtr=V.K*np.cos(elt)*np.cos(azt-psi)
    table=None
    if use_nuis:
        resid=np.angle(np.exp(1j*(d['dphi'][tr]-gtr)))
        table=V.learn_nuisance(azt,elt,resid,d['coh'][tr])
        gtr=gtr+V.apply_nuisance(azt,elt,table)
    wt=d['coh'][tr]; ztr=(wt*np.exp(1j*(d['dphi'][tr]-gtr))).sum(); ctr=abs(ztr)/wt.sum()
    # test coherence
    azs,els=az[te],el[te]; gte=V.K*np.cos(els)*np.cos(azs-psi)
    if use_nuis: gte=gte+V.apply_nuisance(azs,els,table)
    wte=d['coh'][te]; zte=(wte*np.exp(1j*(d['dphi'][te]-gte))).sum(); cte=abs(zte)/wte.sum()
    return ctr,cte

for session in ['dec8','dec14']:
    d=V.load(session, cap_per_ic=60, seed=7)
    splits=S.make_splits(d,4,seed=303)
    print(f"=== {session}: train/test coherence at TRUTH vs WRONG R (truth+0.3deg lon ~25km) ===",flush=True)
    # wrong R: shift east by 0.35 deg lon (~29 km) and north 0.1 deg
    wlat=V.TRUTH_LAT+0.0; wlon=V.TRUTH_LON+0.35
    wdist=V.haversine_m(wlat,wlon,V.TRUTH_LAT,V.TRUTH_LON)/1000.0
    for si,(tr,te) in enumerate(splits):
        t_no=coh_at(d,V.TRUTH_LAT,V.TRUTH_LON,tr,te,False)
        t_nu=coh_at(d,V.TRUTH_LAT,V.TRUTH_LON,tr,te,True)
        w_no=coh_at(d,wlat,wlon,tr,te,False)
        w_nu=coh_at(d,wlat,wlon,tr,te,True)
        print(f" split{si}: TRUTH train/test no-nuis={t_no[0]:.3f}/{t_no[1]:.3f} nuis={t_nu[0]:.3f}/{t_nu[1]:.3f} | "
              f"WRONG(+{wdist:.0f}km) no-nuis={w_no[0]:.3f}/{w_no[1]:.3f} nuis={w_nu[0]:.3f}/{w_nu[1]:.3f}",flush=True)
    # 1-D profile along lon through truth, test coherence (split0) no-nuis vs nuis
    tr,te=splits[0]
    print(" --- test-coherence 1D profile vs lon offset (km east), split0 ---",flush=True)
    for dkm in [-40,-30,-20,-10,-5,0,5,10,20,30,40]:
        dlon=dkm*1000.0/(111320.0*math.cos(math.radians(V.TRUTH_LAT)))
        _,c_no=coh_at(d,V.TRUTH_LAT,V.TRUTH_LON+dlon,tr,te,False)
        _,c_nu=coh_at(d,V.TRUTH_LAT,V.TRUTH_LON+dlon,tr,te,True)
        print(f"   {dkm:+4d}km: no-nuis={c_no:.3f}  nuis={c_nu:.3f}",flush=True)
