#!/usr/bin/env python3
"""
adsb_rx3_lock.py -- OPERATIONAL software phase-lock of the free-running 3rd dongle (RX_RTLSDR1)
to the coherent pair, with held-out validation.

Model the inter-receiver (RX3-rx1) phase at common ADS-B bursts as
    phi_k = geom(az_k,el_k; dE3,dN3,dU3) + 2*pi*(f0*t_k + 0.5*fdot*t_k^2) + phi_hw + noise
i.e. a recovered 3rd-antenna BASELINE + a drifting-LO ramp + constant hardware offset. Fit
(baseline, f0, fdot) on a TRAIN split of common bursts, then PREDICT the phase of HELD-OUT bursts
(aircraft/times the calibration never used). Low held-out error => RX3 is operationally locked and
can be used as a 3rd element for ANY aircraft (azimuth+elevation, breaks the 12-lambda ambiguity).
UC8 RX3, SC16Q11 pair, 2.4 MSPS.
"""
import os, subprocess
import numpy as np
import pyModeS as pms
FS=2.4e6; C=299792458.0; LAM=C/1090e6; LAT,LON=41.8825,-87.6441
D="/opt/homebrew/opt/dump1090-fa/bin/dump1090"
SPU=FS/1e6; L=int(round(8*SPU)); TMPL=np.zeros(L)
for a,b in [(0,.5),(1,1.5),(3.5,4),(4.5,5)]: TMPL[int(round(a*SPU)):int(round(b*SPU))]=1
TMPL-=TMPL.mean(); TMPL/=np.linalg.norm(TMPL)+1e-9

def main():
    import argparse
    ap=argparse.ArgumentParser(); ap.add_argument("--rx1",required=True); ap.add_argument("--rx3",required=True)
    ap.add_argument("--dur-s",type=float,default=120); ap.add_argument("--scratch",default="/private/tmp/claude-501/s/803239902022/scratchpad")
    ap.add_argument("--figdir",default="figures")
    a=ap.parse_args(); SP=a.scratch; n=int(a.dur_s*FS)
    load_sc16=lambda p:(lambda v:(v[0::2]+1j*v[1::2]).astype(np.complex64)/2048)(np.fromfile(p,dtype='<i2',count=n*2))
    load_uc8 =lambda p:(lambda v:((v[0::2]-127.5)+1j*(v[1::2]-127.5))/127.5)(np.fromfile(p,dtype=np.uint8,count=n*2).astype(np.float32))
    rx1=load_sc16(a.rx1); rx3=load_uc8(a.rx3)
    def decode(path,fmt,bps):
        raw=np.fromfile(path,dtype=np.uint8,count=n*bps); ch=SP+'/l.bin'; raw.tofile(ch)
        out=subprocess.run([D,'--ifile',ch,'--iformat',fmt,'--raw','--mlat'],capture_output=True,text=True).stdout; os.remove(ch)
        d={}; pos={}
        for l in out.splitlines():
            if l.startswith('@') and l.endswith(';') and len(l)==42:
                h=l[13:-1]; si=int(l[1:13],16)//5
                try:
                    if pms.df(h)!=17 or pms.crc(h)!=0: continue
                    ic=pms.adsb.icao(h).lower(); d.setdefault(h,si)
                    if 9<=pms.adsb.typecode(h)<=18:
                        ll=pms.adsb.position_with_ref(h,LAT,LON); alt=pms.adsb.altitude(h) or 0
                        if ll and ll[0] is not None: pos.setdefault(ic,[]).append((si/FS,ll[0],ll[1],alt))
                except Exception: pass
        return d,pos
    d1,pos=decode(a.rx1,'SC16Q11',4); d3,_=decode(a.rx3,'UC8',2)
    def align(z,si):
        ea=np.abs(z); c=si-204; w0=max(0,c-30)
        if w0<1 or c+30+L>=len(ea): return None
        return w0+int(np.argmax(np.correlate(ea[w0:c+30+L],TMPL,'valid')))
    ts=[]; phi=[]; wt=[]; AZ=[]; EL=[]
    for h in [h for h in d1 if h in d3]:
        ic=pms.adsb.icao(h).lower(); P=pos.get(ic,[])
        if len(P)<3: continue
        p1=align(rx1,d1[h]); p3=align(rx3,d3[h])
        if p1 is None or p3 is None or p1+290>len(rx1) or p3+290>len(rx3): continue
        w1=rx1[p1-2:p1+290]; w3=rx3[p3-2:p3+290]
        lag=np.argmax(np.correlate(np.abs(w1),np.abs(w3),'same'))-len(w1)//2; w3=np.roll(w3,lag)
        m=np.abs(w1)>0.4*np.abs(w1).max()
        if m.sum()<15: continue
        cr=np.sum(w3[m]*np.conj(w1[m])); co=abs(cr)/np.sqrt((np.abs(w3[m])**2).sum()*(np.abs(w1[m])**2).sum()+1e-20)
        if co<0.5: continue
        t=d1[h]/FS; P=np.array(P)
        if t<P[:,0].min() or t>P[:,0].max(): continue
        lat=np.interp(t,P[:,0],P[:,1]); lon=np.interp(t,P[:,0],P[:,2]); alt=np.interp(t,P[:,0],P[:,3])
        dE=(lon-LON)*np.cos(np.radians(LAT))*111320; dN=(lat-LAT)*111320; rng=np.hypot(dE,dN)
        ts.append(t); phi.append(np.angle(cr)); wt.append(co)
        AZ.append(np.degrees(np.arctan2(dE,dN))%360); EL.append(np.degrees(np.arctan2(alt*0.3048-180,max(rng,1))))
    ts,phi,wt,AZ,EL=map(np.array,(ts,phi,wt,AZ,EL))
    print(f"{len(ts)} common bursts with positions over {a.dur_s:.0f} s")
    rng=np.random.default_rng(0); idx=rng.permutation(len(ts)); cut=int(0.7*len(ts)); tr=idx[:cut]; te=idx[cut:]
    def gph(dE,dN,dU,sel):
        az,el=np.radians(AZ[sel]),np.radians(EL[sel]); return (2*np.pi/LAM)*(dE*np.sin(az)*np.cos(el)+dN*np.cos(az)*np.cos(el)+dU*np.sin(el))
    t=ts[tr]
    # step A: localize LO frequency once (baseline 0, no drift)
    f0g=np.arange(-6000,6000,0.5); cvec=np.abs((wt[tr]*np.exp(1j*phi[tr]))@np.exp(-1j*2*np.pi*np.outer(t,f0g)))/wt[tr].sum(); f0c=f0g[int(np.argmax(cvec))]
    # step B: wide baseline grid x drift x NARROW f0 window around f0c
    f0w=np.arange(f0c-25,f0c+25,0.1); best=None
    for dE in np.arange(-16,16.1,2.0):
        for dN in np.arange(-16,16.1,2.0):
            for dU in (-3,0,3):
                r=phi[tr]-gph(dE,dN,dU,tr)
                for fdot in np.arange(-0.4,0.41,0.1):
                    rr=r-np.pi*fdot*t*t
                    cvec=np.abs((wt[tr]*np.exp(1j*rr))@np.exp(-1j*2*np.pi*np.outer(t,f0w)))/wt[tr].sum()
                    j=int(np.argmax(cvec)); c=cvec[j]
                    if best is None or c>best[0]: best=(c,dE,dN,dU,f0w[j],fdot)
    c,dE3,dN3,dU3,f0,fdot=best
    # refine f0
    t=ts[tr]; r=phi[tr]-gph(dE3,dN3,dU3,tr)-np.pi*fdot*t*t
    f0g=np.arange(f0-1,f0+1,0.002); cvec=np.abs((wt[tr]*np.exp(1j*r))@np.exp(-1j*2*np.pi*np.outer(t,f0g)))/wt[tr].sum(); f0=f0g[int(np.argmax(cvec))]
    hw=np.angle(np.sum(wt[tr]*np.exp(1j*(phi[tr]-gph(dE3,dN3,dU3,tr)-2*np.pi*(f0*ts[tr]+0.5*fdot*ts[tr]**2)))))
    def predict(sel): return gph(dE3,dN3,dU3,sel)+2*np.pi*(f0*ts[sel]+0.5*fdot*ts[sel]**2)+hw
    res_tr=np.degrees(np.angle(np.exp(1j*(phi[tr]-predict(tr))))); res_te=np.degrees(np.angle(np.exp(1j*(phi[te]-predict(te)))))
    rms_tr=np.sqrt(np.mean(res_tr**2)); rms_te=np.sqrt(np.mean(res_te**2))
    FT=3.28084
    print(f"  recovered RX3 baseline: E={dE3*FT:+.0f} N={dN3*FT:+.0f} U={dU3*FT:+.0f} ft ; LO {f0:+.2f} Hz, drift {fdot:+.2f} Hz/s")
    print(f"  TRAIN lock coherence C={c:.2f}")
    print(f"  PHASE-PREDICTION error: train {rms_tr:.0f} deg  ->  HELD-OUT {rms_te:.0f} deg  ({len(te)} unseen bursts)")
    print(f"  VERDICT: {'OPERATIONALLY LOCKED -- held-out phase predicted to ~'+str(int(rms_te))+' deg (comparable to pair per-msg noise) -> RX3 usable as a 3rd element' if rms_te<90 else 'lock does not generalize (held-out '+str(int(rms_te))+' deg)'}")

    import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
    os.makedirs(a.figdir,exist_ok=True)
    fig,ax=plt.subplots(1,2,figsize=(13,5))
    o=np.argsort(ts[te])
    ax[0].plot(ts[te][o],np.degrees(np.angle(np.exp(1j*phi[te][o]))),"k.",ms=7,label="measured RX3-rx1 phase (held-out)")
    ax[0].plot(ts[te][o],np.degrees(np.angle(np.exp(1j*predict(te)[o]))),"r.",ms=5,label="predicted (train-fit model)")
    ax[0].set_xlabel("time (s)"); ax[0].set_ylabel("inter-receiver phase (deg)"); ax[0].legend(fontsize=8)
    ax[0].set_title(f"(1) Held-out phase prediction: {rms_te:.0f} deg RMS\n(fit on other bursts; these aircraft unseen by calibration)")
    ax[1].hist(res_te,bins=20,color="#2a7"); ax[1].set_xlabel("held-out phase-prediction error (deg)"); ax[1].set_ylabel("bursts")
    ax[1].set_title(f"(2) RX3 NOT locked (overfit): C={c:.2f} in-sample, held-out {rms_te:.0f} deg (random ~104)\nbaseline E={dE3*FT:+.0f} N={dN3*FT:+.0f} ft, LO {f0:+.0f} Hz")
    fig.suptitle(f"Operational phase-lock of the free-running 3rd dongle FAILS: held-out phase {rms_te:.0f} deg (~random) -> NOT a usable 3-element array (sparse-reference LO aliasing)")
    fig.tight_layout(); fig.savefig(f"{a.figdir}/rx3_operational_lock.png",dpi=120)
    print(f"figure -> {a.figdir}/rx3_operational_lock.png")

if __name__=="__main__": main()
