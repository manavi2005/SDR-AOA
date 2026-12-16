#!/usr/bin/env python3
"""
adsb_rx3_dense.py -- dense-reference RX3 phase-lock attempt + held-out validation (Experiment C,
the dense-reference fix). CONFIRMED NEGATIVE (see docs/LOG.md 2026-12-16).

Idea: detect ALL Mode-S preambles (not just decoded DF17) in rx1 and the free-running RX3 dongle,
time-match them across receivers (~15x denser than common DF17), and measure the per-burst LO
offset from the cross-signal frequency carrier_rx3 - carrier_rx1 -- which is GEOMETRY-FREE (the
aircraft's own carrier and Doppler cancel between the two receivers). Integrate that dense f_LO
track to a cumulative LO phase, then predict the phase of HELD-OUT DF17 anchors (known geometry).

RESULT: dense f_LO median +2085 Hz (correct; the sparse-fit -5307 Hz was an alias), but held-out
phase prediction stays 94-105 deg (random) across seeds. Root cause: per-burst f_LO scatter ~2500
Hz -> mean LO only ~100 Hz; integrating a 2 kHz LO over 30 s needs ~0.01 Hz. The free-running
~2 kHz LO is too fast to track at 120-us-burst precision. A software-synced 3-element array is NOT
feasible with this hardware; it needs a 3rd channel sharing a clock/LO or a hardware reference tone.
SC16Q11 pair + UC8 RX3, 2.4 MSPS.
"""
import os, subprocess, argparse
import numpy as np
import pyModeS as pms
from scipy.signal import find_peaks
from scipy.ndimage import median_filter
FS=2.4e6; C=299792458.0; LAM=C/1090e6; LAT,LON=41.8825,-87.6441
D="/opt/homebrew/opt/dump1090-fa/bin/dump1090"
SPU=FS/1e6; Lp=int(round(8*SPU)); TMPL=np.zeros(Lp)
for a,b in [(0,.5),(1,1.5),(3.5,4),(4.5,5)]: TMPL[int(round(a*SPU)):int(round(b*SPU))]=1
TMPL-=TMPL.mean(); TMPL/=np.linalg.norm(TMPL)+1e-9

def main():
    ap=argparse.ArgumentParser(); ap.add_argument("--rx1",required=True); ap.add_argument("--rx3",required=True)
    ap.add_argument("--dur-s",type=float,default=30); ap.add_argument("--scratch",default="/private/tmp/claude-501/s/803239902022/scratchpad")
    a=ap.parse_args(); SP=a.scratch; n=int(a.dur_s*FS)
    rx1=(lambda v:(v[0::2]+1j*v[1::2]).astype(np.complex64)/2048)(np.fromfile(a.rx1,dtype='<i2',count=n*2))
    rx3=(lambda v:((v[0::2]-127.5)+1j*(v[1::2]-127.5))/127.5)(np.fromfile(a.rx3,dtype=np.uint8,count=n*2).astype(np.float32))
    def dec(path,fmt,bps):
        raw=np.fromfile(path,dtype=np.uint8,count=n*bps); raw.tofile(SP+'/c.bin')
        out=subprocess.run([D,'--ifile',SP+'/c.bin','--iformat',fmt,'--raw','--mlat'],capture_output=True,text=True).stdout; os.remove(SP+'/c.bin')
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
    d1,pos=dec(a.rx1,'SC16Q11',4); d3,_=dec(a.rx3,'UC8',2)
    off=int(np.median([d3[h]-d1[h] for h in d1 if h in d3]))
    def pre(z):
        c=np.correlate(np.abs(z),TMPL,'valid'); thr=np.median(c)+6*np.median(np.abs(c-np.median(c)))
        pk,_=find_peaks(c,height=thr,distance=100); return pk
    p1=pre(rx1); p3=np.sort(pre(rx3))
    print(f"dense preambles: rx1 {len(p1)} ({len(p1)/a.dur_s:.0f}/s), rx3 {len(p3)} ({len(p3)/a.dur_s:.0f}/s); clock offset {off}")
    def flo_of(q):
        c3=q+off; j=np.searchsorted(p3,c3); cand=None
        for cc in p3[max(0,j-1):j+2]:
            if abs(cc-c3)<=4: cand=cc; break
        if cand is None or q-2<0 or q+120>len(rx1) or cand+120>len(rx3): return None
        w1=rx1[q-2:q+120]; w3=rx3[cand-2:cand+120]; e=np.abs(w1); m=e>0.5*e.max()
        if m.sum()<10: return None
        cr=w3[m]*np.conj(w1[m]); co=abs(cr.sum())/np.sqrt((np.abs(w3[m])**2).sum()*(np.abs(w1[m])**2).sum()+1e-20)
        if co<0.55: return None
        tt=np.flatnonzero(m)/FS; fg=np.linspace(-8000,8000,1601); return fg[np.argmax(np.abs(np.exp(-1j*2*np.pi*np.outer(fg,tt))@cr))]
    TS=[]; FL=[]
    for q in p1:
        r=flo_of(q)
        if r is not None: TS.append(q/FS); FL.append(r)
    TS=np.array(TS); FL=np.array(FL); o=np.argsort(TS); TS,FL=TS[o],FL[o]
    print(f"matched dense bursts with f_LO: {len(TS)} ({len(TS)/a.dur_s:.0f}/s); f_LO median {np.median(FL):.0f} Hz, per-burst scatter(MAD) {1.4826*np.median(np.abs(FL-np.median(FL))):.0f} Hz")
    FLs=median_filter(FL,size=9); Phi=np.concatenate([[0],2*np.pi*np.cumsum(0.5*(FLs[1:]+FLs[:-1])*np.diff(TS))]); PhiAt=lambda t:np.interp(t,TS,Phi)
    def al(z,si):
        ea=np.abs(z); c=si-204; w0=max(0,c-30)
        return None if (w0<1 or c+30+Lp>=len(ea)) else w0+int(np.argmax(np.correlate(ea[w0:c+30+Lp],TMPL,'valid')))
    AN=[]
    for h in [h for h in d1 if h in d3]:
        q1=al(rx1,d1[h]); q3=al(rx3,d3[h])
        if q1 is None or q3 is None or q1+290>len(rx1) or q3+290>len(rx3): continue
        w1=rx1[q1-2:q1+290]; w3=rx3[q3-2:q3+290]; lag=np.argmax(np.correlate(np.abs(w1),np.abs(w3),'same'))-len(w1)//2; w3=np.roll(w3,lag)
        m=np.abs(w1)>0.4*np.abs(w1).max()
        if m.sum()<15: continue
        cr=np.sum(w3[m]*np.conj(w1[m])); co=abs(cr)/np.sqrt((np.abs(w3[m])**2).sum()*(np.abs(w1[m])**2).sum()+1e-20)
        if co<0.5: continue
        ic=pms.adsb.icao(h).lower(); P=np.array(pos.get(ic,[])); t=d1[h]/FS
        if len(P)<3 or t<P[:,0].min() or t>P[:,0].max(): continue
        lat=np.interp(t,P[:,0],P[:,1]); lon=np.interp(t,P[:,0],P[:,2]); alt=np.interp(t,P[:,0],P[:,3])
        dE=(lon-LON)*np.cos(np.radians(LAT))*111320; dN=(lat-LAT)*111320; rng=np.hypot(dE,dN)
        AN.append((t,np.angle(cr),np.degrees(np.arctan2(dE,dN))%360,np.degrees(np.arctan2(alt*0.3048-180,max(rng,1)))))
    at=np.array([x[0] for x in AN]); aphi=np.array([x[1] for x in AN]); aaz=np.array([x[2] for x in AN]); ael=np.array([x[3] for x in AN])
    keep=(at>=TS.min())&(at<=TS.max()); at,aphi,aaz,ael=at[keep],aphi[keep],aaz[keep],ael[keep]
    resid=aphi-PhiAt(at)
    def gph(dE,dN,dU,sel): az,el=np.radians(aaz[sel]),np.radians(ael[sel]); return (2*np.pi/LAM)*(dE*np.sin(az)*np.cos(el)+dN*np.cos(az)*np.cos(el)+dU*np.sin(el))
    errs=[]
    for s in (0,2,3,7):
        rr=np.random.default_rng(s).permutation(len(at)); cut=int(0.7*len(at)); tr,te=rr[:cut],rr[cut:]
        best=None
        for dE in np.arange(-16,16.1,4):
            for dN in np.arange(-16,16.1,4):
                for dU in (-3,0,3):
                    cc=abs(np.mean(np.exp(1j*(resid[tr]-gph(dE,dN,dU,tr)))))
                    if best is None or cc>best[0]: best=(cc,dE,dN,dU)
        _,dE,dN,dU=best; hw=np.angle(np.mean(np.exp(1j*(resid[tr]-gph(dE,dN,dU,tr)))))
        et=np.degrees(np.angle(np.exp(1j*(resid[te]-gph(dE,dN,dU,te)-hw)))); errs.append(np.sqrt(np.mean(et**2)))
    print(f"{len(at)} DF17 anchors. HELD-OUT phase-prediction error across seeds: {[f'{e:.0f}' for e in errs]} deg (random ~104)")
    print("VERDICT: NOT lockable -- held-out ~= random. 2 kHz free-running LO too fast to track at dongle-burst precision.")

if __name__=="__main__": main()
