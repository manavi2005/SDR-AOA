#!/usr/bin/env python3
"""
adsb_blind_bearing.py -- resolve the 12-lambda bearing ambiguity WITHOUT reading ADS-B
positions, by fusing wrapped interferometric phase + the learned amplitude pattern + temporal
continuity (Viterbi). Cross-session: learn the amplitude pattern on Dec-8, evaluate on Dec-14
with positions HIDDEN until the final scoring step.

At 12 lambda each measured phase dphi maps to ~23 candidate azimuths (grating lobes). ADS-B
normally picks the right one. Here:
  emission  = how well each candidate's azimuth matches the measured rx2/rx1 amplitude (learned pattern)
  transition= bearing-smoothness between consecutive messages (aircraft move continuously)
Viterbi over the per-message candidate sets selects a bearing track. We report branch-selection
accuracy and bearing error vs the hidden ADS-B truth, against random- and amplitude-only baselines.
Elevation is approximated as 0 (projection ambiguity noted). SC16Q11, 2.4 MSPS.
"""
import os, sys, subprocess
import numpy as np
sys.path.insert(0, os.path.dirname(__file__))
import pyModeS as pms
from adsb_fingerprint import FS, LAM, LAT, LON, TMPL, L, load, align, decode

dEb,dNb=1.2,-3.0                                  # established self-cal baseline (m); hardware, validated
A=(360/LAM)*np.hypot(dEb,dNb); PSI=np.degrees(np.arctan2(dEb,dNb))
def wrap(x): return (x+180)%360-180
def meas2(rx1,rx2,p):
    a,b=rx1[p-2:p+290],rx2[p-2:p+290]; e=np.abs(a); m=e>0.35*e.max()
    if m.sum()<12: return None
    cr=np.sum(b[m]*np.conj(a[m])); coh=abs(cr)/np.sqrt((np.abs(a[m])**2).sum()*(np.abs(b[m])**2).sum()+1e-30)
    ratio=20*np.log10((np.abs(b[m]).mean()+1e-9)/(np.abs(a[m]).mean()+1e-9))
    return np.degrees(np.angle(cr)),coh,ratio

def collect(rx1f,rx2f,total=288,chunk=60,scr="/private/tmp/claude-501/s/803239902022/scratchpad"):
    from collections import defaultdict
    by=defaultdict(list); nch=int(np.ceil(total/chunk))
    for ci in range(nch):
        cs=ci*chunk; cl=min(chunk,total-cs)
        if cl<=1: break
        off=int(cs*FS); n=int(cl*FS)
        D=decode(rx1f,off,n,scr); rx1=load(rx1f,n,off); rx2=load(rx2f,n,off); ea=np.abs(rx1)
        for si,h in D:
            try:
                if pms.df(h)!=17 or pms.crc(h)!=0 or not(9<=pms.adsb.typecode(h)<=18): continue
                ll=pms.adsb.position_with_ref(h,LAT,LON); ic=pms.adsb.icao(h).lower()
                if not ll or ll[0] is None: continue
            except Exception: continue
            p=align(ea,si)
            if p is None or p+290>len(rx1): continue
            r=meas2(rx1,rx2,p)
            if r is None or r[1]<0.9: continue
            dE=(ll[1]-LON)*np.cos(np.radians(LAT))*111320; dN=(ll[0]-LAT)*111320
            az=np.degrees(np.arctan2(dE,dN))%360
            by[ic].append((cs+si/FS, r[0], r[2], az))        # t, dphi, ratio(dB), TRUE az (hidden until eval)
        del rx1,rx2,ea
    return by

def candidates(dphi):
    out=[]
    for k in range(-14,15):
        v=(dphi+360*k)/A
        if abs(v)<=1:
            b=np.degrees(np.arcsin(v))
            out+=[(b-PSI)%360,(180-b-PSI)%360]
    return np.array(sorted(set(np.round(out,1))))

def main():
    import argparse
    ap=argparse.ArgumentParser()
    ap.add_argument("--train-rx1",required=True); ap.add_argument("--train-rx2",required=True)
    ap.add_argument("--test-rx1",required=True); ap.add_argument("--test-rx2",required=True)
    ap.add_argument("--train-s",type=float,default=240); ap.add_argument("--test-s",type=float,default=288)
    ap.add_argument("--figdir",default="figures")
    a=ap.parse_args()
    print("learning amplitude pattern on TRAIN (Dec-8)...")
    tr=collect(a.train_rx1,a.train_rx2,total=a.train_s)
    AZ=np.array([m[3] for v in tr.values() for m in v]); RT=np.array([m[2] for v in tr.values() for m in v])
    pb=np.arange(0,361,10); pbc=pb[:-1]+5
    P=np.array([np.median(RT[(AZ>=pb[i])&(AZ<pb[i+1])]) if ((AZ>=pb[i])&(AZ<pb[i+1])).sum()>8 else np.nan for i in range(len(pb)-1)])
    ok=~np.isnan(P);
    def patt(az): return np.interp(az%360,pbc[ok],P[ok],period=360)
    sig_amp=np.nanstd(RT-patt(AZ)); print(f"  pattern learned ({ok.sum()} az bins), residual sigma {sig_amp:.1f} dB")

    print("evaluating on TEST (Dec-14), positions hidden...")
    te=collect(a.test_rx1,a.test_rx2,total=a.test_s)
    rng=np.random.default_rng(0)
    acc_rand=[]; acc_amp=[]; acc_vit=[]; err_vit=[]; ncand=[]; nmsg=0
    TOL=8.0
    for ic,v in te.items():
        if len(v)<10: continue
        v=sorted(v); t=np.array([m[0] for m in v]); dphi=np.array([m[1] for m in v]); ratio=np.array([m[2] for m in v]); taz=np.array([m[3] for m in v])
        C=[candidates(d) for d in dphi]
        if any(len(c)==0 for c in C): continue
        # emission log-likelihood per candidate (amplitude only)
        E=[-(wrap(ratio[i]-patt(C[i]))**2)/(2*sig_amp**2) for i in range(len(C))]  # wrap unused for dB but cheap
        E=[-( (ratio[i]-patt(C[i]))**2)/(2*sig_amp**2) for i in range(len(C))]
        # Viterbi with continuity
        sig_t=10.0                                    # deg bearing change allowed per message gap
        score=[E[0].copy()]; back=[None]
        for i in range(1,len(C)):
            dt=max(t[i]-t[i-1],0.1); st=sig_t*max(1,dt/0.5)
            prev=score[-1]; cur=np.full(len(C[i]),-1e18); bk=np.zeros(len(C[i]),int)
            for a2 in range(len(C[i])):
                trans=prev - (wrap(C[i][a2]-C[i-1])**2)/(2*st**2)
                j=np.argmax(trans); cur[a2]=trans[j]+E[i][a2]; bk[a2]=j
            score.append(cur); back.append(bk)
        path=[int(np.argmax(score[-1]))]
        for i in range(len(C)-1,0,-1): path.append(int(back[i][path[-1]]))
        path=path[::-1]
        for i in range(len(C)):
            sel=C[i][path[i]]; ampbest=C[i][int(np.argmax(E[i]))]; randc=C[i][rng.integers(len(C[i]))]
            acc_vit.append(abs(wrap(sel-taz[i]))<TOL); err_vit.append(abs(wrap(sel-taz[i])))
            acc_amp.append(abs(wrap(ampbest-taz[i]))<TOL); acc_rand.append(abs(wrap(randc-taz[i]))<TOL)
            ncand.append(len(C[i])); nmsg+=1
    acc_rand=np.mean(acc_rand); acc_amp=np.mean(acc_amp); acc_vit=np.mean(acc_vit); err=np.array(err_vit)
    print(f"\n{nmsg} test messages, median {np.median(ncand):.0f} candidate bearings each (12-lambda ambiguity)")
    print(f"  branch-selection accuracy (within {TOL:.0f} deg of true):")
    print(f"    random candidate:        {100*acc_rand:.1f}%   (chance ~ 1/{np.median(ncand):.0f})")
    print(f"    amplitude-only:          {100*acc_amp:.1f}%")
    print(f"    amplitude + continuity:  {100*acc_vit:.1f}%")
    print(f"  bearing error (amp+continuity): median {np.median(err):.1f} deg, 95th {np.percentile(err,95):.0f} deg")
    print(f"  (cross-session: pattern+baseline from Dec-8, evaluated on Dec-14 with positions hidden; elevation~0 approx)")

    import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
    os.makedirs(a.figdir,exist_ok=True)
    fig,ax=plt.subplots(1,2,figsize=(13,5))
    ax[0].plot(pbc[ok],P[ok],"o-"); ax[0].set_xlabel("azimuth (deg)"); ax[0].set_ylabel("rx2/rx1 (dB)")
    ax[0].set_title(f"(1) Amplitude pattern learned on Dec-8\n(residual {sig_amp:.1f} dB) = the coarse unambiguous bearing cue")
    ax[1].bar(["random\ncandidate","amplitude\nonly","amplitude +\ncontinuity"],[100*acc_rand,100*acc_amp,100*acc_vit],color=["gray","#37a","#2a7"])
    for i,v in enumerate([100*acc_rand,100*acc_amp,100*acc_vit]): ax[1].text(i,v+1,f"{v:.0f}%",ha="center")
    ax[1].set_ylabel(f"branch correct (within {TOL:.0f} deg) %")
    ax[1].set_title(f"(2) 12-lambda de-aliasing WITHOUT ADS-B positions\n{nmsg} msgs, median {np.median(ncand):.0f} candidates: {100*acc_vit:.0f}% vs {100*acc_rand:.0f}% random -- WEAK, not solved")
    fig.suptitle("ADS-B-free bearing (NEGATIVE/weak): amplitude+continuity barely beats random against 48 dense 12-lambda candidates; needs the kinematic constant-velocity integer search, not per-message amplitude")
    fig.tight_layout(); fig.savefig(f"{a.figdir}/blind_bearing.png",dpi=120)
    print(f"figure -> {a.figdir}/blind_bearing.png")

if __name__=="__main__": main()
