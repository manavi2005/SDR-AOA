#!/usr/bin/env python3
"""
adsb_kinematic.py -- ADS-B-free bearing via a KINEMATIC constant-velocity trajectory fit
the strong version of Experiment B.

Per-message amplitude+Viterbi failed (6% vs 2.8% random) because it treats each message
independently -> 48 dense candidates. But the true geometric phase changes <180 deg between
consecutive messages (verified: ~0% hard unwrap violations), so a whole track has essentially
ONE global cycle offset, not 48 per message. Instead of fragile cumulative unwrapping, we fit a
constant-velocity trajectory (4 params E0,N0,vE,vN at known baro-height) directly to the WRAPPED
phase via a circular score |sum e^{j(dphi - p_model)}| (robust to per-message noise, no unwrap),
and use the learned amplitude pattern to break ties among phase-consistent trajectories.
Positions hidden until scoring; baro-altitude assumed available (DF0/DF4, not ADS-B position).
Elevation handled via the trajectory + height. SC16Q11, 2.4 MSPS.
"""
import os, sys
import numpy as np
sys.path.insert(0, os.path.dirname(__file__))
import pyModeS as pms
from adsb_fingerprint import FS, LAM, LAT, LON, load, align, decode
from collections import defaultdict

dEb,dNb,dUb=1.2,-3.0,0.18; RXH=180.0
def geom(az,el):
    az,el=np.radians(az),np.radians(el)
    return np.degrees((2*np.pi/LAM)*(dEb*np.sin(az)*np.cos(el)+dNb*np.cos(az)*np.cos(el)+dUb*np.sin(el)))
def wrap(x): return (x+180)%360-180
def meas2(rx1,rx2,p):
    a,b=rx1[p-2:p+290],rx2[p-2:p+290]; e=np.abs(a); m=e>0.35*e.max()
    if m.sum()<12: return None
    cr=np.sum(b[m]*np.conj(a[m])); coh=abs(cr)/np.sqrt((np.abs(a[m])**2).sum()*(np.abs(b[m])**2).sum()+1e-30)
    ratio=20*np.log10((np.abs(b[m]).mean()+1e-9)/(np.abs(a[m]).mean()+1e-9))
    return np.degrees(np.angle(cr)),coh,ratio

def collect(rx1f,rx2f,total,scr):
    allm=defaultdict(list); pos=defaultdict(list)
    for ci in range(int(np.ceil(total/60))):
        cs=ci*60; off=int(cs*FS); n=int(min(60,total-cs)*FS)
        if n<=0: break
        Dd=decode(rx1f,off,n,scr); rx1=load(rx1f,n,off); rx2=load(rx2f,n,off); ea=np.abs(rx1)
        for si,h in Dd:
            try:
                if pms.df(h)!=17 or pms.crc(h)!=0: continue
                ic=pms.adsb.icao(h).lower(); tc=pms.adsb.typecode(h); t=cs+si/FS
            except Exception: continue
            p=align(ea,si)
            if p is None or p+290>len(rx1): continue
            r=meas2(rx1,rx2,p)
            if r is None or r[1]<0.9: continue
            allm[ic].append((t,r[0],r[2]))
            if 9<=tc<=18:
                try:
                    ll=pms.adsb.position_with_ref(h,LAT,LON); alt=pms.adsb.altitude(h) or 0
                    if ll and ll[0] is not None:
                        dE=(ll[1]-LON)*np.cos(np.radians(LAT))*111320; dN=(ll[0]-LAT)*111320
                        pos[ic].append((t,np.degrees(np.arctan2(dE,dN))%360,alt,dE,dN))
                except Exception: pass
        del rx1,rx2,ea
    return allm,pos

# trajectory hypothesis grid
AZ0=np.arange(0,360,10); R0=np.array([8,16,30,55,100,180.])*1e3; SPD=np.array([120,190,260.]); HDG=np.arange(0,360,30)

def fit_track(t,dphi,ratio,alt,patt):
    t=t-t[0]; N=len(t); best=[]
    for az0 in AZ0:
        for r0 in R0:
            E0=r0*np.sin(np.radians(az0)); N0=r0*np.cos(np.radians(az0))
            for sp in SPD:
                for hd in HDG:
                    vE=sp*np.sin(np.radians(hd)); vN=sp*np.cos(np.radians(hd))
                    E=E0+vE*t; Nn=N0+vN*t; rng=np.hypot(E,Nn)
                    az=np.degrees(np.arctan2(E,Nn)); el=np.degrees(np.arctan2(alt*0.3048-RXH,np.maximum(rng,1)))
                    pm=geom(az,el)
                    sc=np.abs(np.sum(np.exp(1j*np.radians(dphi-pm))))/N        # circular phase score [0,1]
                    best.append((sc,az0,r0,sp,hd,az))
    best.sort(key=lambda x:-x[0]); top=best[:30]                               # phase-consistent trajectories
    # break ties with amplitude pattern
    def ampres(az): return np.mean((ratio-patt(az))**2)
    top.sort(key=lambda x: ampres(x[5]))
    return top[0][5]                                                           # estimated az(t) of winner

def main():
    import argparse, matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
    ap=argparse.ArgumentParser()
    ap.add_argument("--train-rx1",required=True); ap.add_argument("--train-rx2",required=True)
    ap.add_argument("--test-rx1",required=True); ap.add_argument("--test-rx2",required=True)
    ap.add_argument("--scratch",default="/private/tmp/claude-501/s/803239902022/scratchpad"); ap.add_argument("--figdir",default="figures")
    a=ap.parse_args()
    print("learning amplitude pattern on Dec-8..."); trm,trp=collect(a.train_rx1,a.train_rx2,240,a.scratch)
    # build pattern from train: match ratio to az via nearest message time per aircraft
    AZp=[]; RTp=[]
    for ic,v in trm.items():
        P=trp.get(ic,[])
        if len(P)<4: continue
        Pt=np.array([p[0] for p in P]); Pa=np.array([p[1] for p in P])
        for (t,dp,rt) in v:
            if Pt.min()<=t<=Pt.max(): AZp.append(np.interp(t,Pt,np.unwrap(np.radians(Pa)))*180/np.pi%360); RTp.append(rt)
    AZp=np.array(AZp); RTp=np.array(RTp)
    pb=np.arange(0,361,10); pbc=pb[:-1]+5
    Pm=np.array([np.median(RTp[(AZp>=pb[i])&(AZp<pb[i+1])]) if ((AZp>=pb[i])&(AZp<pb[i+1])).sum()>8 else np.nan for i in range(len(pb)-1)])
    ok=~np.isnan(Pm)
    def patt(az): return np.interp(az%360,pbc[ok],Pm[ok],period=360)
    print(f"  pattern learned ({ok.sum()} bins)")
    print("evaluating kinematic fit on Dec-14 (positions hidden)...")
    tem,tep=collect(a.test_rx1,a.test_rx2,288,a.scratch)
    rng=np.random.default_rng(0); errs=[]; acc=[]; accr=[]; nac=0; details=[]
    for ic,v in tem.items():
        P=tep.get(ic,[])
        if len(P)<6 or len(v)<15: continue
        v=np.array(sorted(v)); t=v[:,0]; dphi=v[:,1]; ratio=v[:,2]
        Pt=np.array([p[0] for p in P]); Pa=np.array([p[1] for p in P]); Pal=np.array([p[2] for p in P])
        keep=(t>=Pt.min())&(t<=Pt.max())
        if keep.sum()<15: continue
        t,dphi,ratio=t[keep],dphi[keep],ratio[keep]
        taz=np.degrees(np.interp(t,Pt,np.unwrap(np.radians(Pa))))%360; alt=np.interp(t,Pt,Pal)
        est=fit_track(t,dphi,ratio,alt,patt)
        e=np.abs(wrap(est-taz)); errs.extend(e); acc.extend(e<10)
        accr.extend([abs(wrap(rng.uniform(0,360)-ta))<10 for ta in taz]); nac+=1
        details.append((ic,np.median(e),taz,est,t))
    errs=np.array(errs)
    print(f"\n{nac} aircraft, {len(errs)} messages (positions hidden):")
    print(f"  bearing accuracy within 10 deg:  random {100*np.mean(accr):.1f}%  ->  KINEMATIC {100*np.mean(acc):.1f}%")
    print(f"  bearing error: median {np.median(errs):.1f} deg, 95th {np.percentile(errs,95):.0f} deg")
    good=sum(1 for d in details if d[1]<15); print(f"  aircraft solved well (<15 deg median): {good}/{nac} = {100*good/max(nac,1):.0f}%")

    os.makedirs(a.figdir,exist_ok=True)
    fig,ax=plt.subplots(1,2,figsize=(13,5))
    ax[0].hist(np.clip(errs,0,180),bins=40,color="#2a7"); ax[0].axvline(10,color="k",ls=":")
    ax[0].set_xlabel("bearing error vs hidden truth (deg)"); ax[0].set_ylabel("messages")
    ax[0].set_title(f"(1) Kinematic ADS-B-free bearing error\nmedian {np.median(errs):.0f} deg; {100*np.mean(acc):.0f}% within 10 deg (random {100*np.mean(accr):.0f}%)")
    details.sort(key=lambda d:d[1])
    for ic,md,taz,est,tt in details[:1]:
        ax[1].plot(tt-tt[0],taz,"b.-",label=f"TRUE bearing ({ic})")
        ax[1].plot(tt-tt[0],est%360,"r.",label="kinematic estimate (no positions)")
    ax[1].set_xlabel("time (s)"); ax[1].set_ylabel("azimuth (deg)"); ax[1].legend(fontsize=8)
    ax[1].set_title("(2) Best-fit aircraft: recovered bearing track\nvs hidden ADS-B truth")
    fig.suptitle(f"ADS-B-free bearing via kinematic constant-velocity fit: {100*np.mean(acc):.0f}% within 10 deg vs {100*np.mean(accr):.0f}% random (median err {np.median(errs):.0f} deg) -- positions hidden")
    fig.tight_layout(); fig.savefig(f"{a.figdir}/kinematic_bearing.png",dpi=120)
    print(f"figure -> {a.figdir}/kinematic_bearing.png")

if __name__=="__main__": main()
