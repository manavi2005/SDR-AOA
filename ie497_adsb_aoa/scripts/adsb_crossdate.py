#!/usr/bin/env python3
"""
adsb_crossdate.py -- validate the self-calibrated antenna baseline ACROSS recording sessions.
Fit the geometry (dE,dN,dU) on Dec-8, FREEZE it, apply to Dec-14 without refitting, and measure
bearing accuracy. If a Dec-8-fit baseline predicts Dec-14 bearings as well as Dec-14's own fit,
the self-cal is recovering real hardware geometry (not per-recording overfit). (a suggested
check.) SC16Q11, 2.4 MSPS.
"""
import os, sys
import numpy as np
sys.path.insert(0, os.path.dirname(__file__))
import pyModeS as pms
from adsb_fingerprint import FS, LAM, LAT, LON, load, align, decode
from collections import defaultdict

def wrap(x): return (x+180)%360-180
def meas(rx1,rx2,p):
    a,b=rx1[p-2:p+290],rx2[p-2:p+290]; e=np.abs(a); m=e>0.35*e.max()
    if m.sum()<12: return None
    cr=np.sum(b[m]*np.conj(a[m])); coh=abs(cr)/np.sqrt((np.abs(a[m])**2).sum()*(np.abs(b[m])**2).sum()+1e-30)
    return np.degrees(np.angle(cr)),coh
def geom(az,el,dE,dN,dU):
    az,el=np.radians(az),np.radians(el)
    return np.degrees((2*np.pi/LAM)*(dE*np.sin(az)*np.cos(el)+dN*np.cos(az)*np.cos(el)+dU*np.sin(el)))

def collect(rx1f,rx2f,total,scr):
    rows=[]
    for ci in range(int(np.ceil(total/60))):
        cs=ci*60; off=int(cs*FS); n=int(min(60,total-cs)*FS)
        if n<=0: break
        Dd=decode(rx1f,off,n,scr); rx1=load(rx1f,n,off); rx2=load(rx2f,n,off); ea=np.abs(rx1)
        for si,h in Dd:
            try:
                if pms.df(h)!=17 or pms.crc(h)!=0 or not(9<=pms.adsb.typecode(h)<=18): continue
                ll=pms.adsb.position_with_ref(h,LAT,LON); alt=pms.adsb.altitude(h) or 0; ic=pms.adsb.icao(h).lower()
                if not ll or ll[0] is None: continue
            except Exception: continue
            p=align(ea,si)
            if p is None or p+290>len(rx1): continue
            r=meas(rx1,rx2,p)
            if r is None or r[1]<0.9: continue
            dE=(ll[1]-LON)*np.cos(np.radians(LAT))*111320; dN=(ll[0]-LAT)*111320; rng=np.hypot(dE,dN)
            az=np.degrees(np.arctan2(dE,dN))%360; el=np.degrees(np.arctan2(alt*0.3048-180,max(rng,1)))
            rows.append((ic,az,el,r[0]))
        del rx1,rx2,ea
    return rows

def selfcal(rows, fixed=None):
    ic=np.array([r[0] for r in rows]); az=np.array([r[1] for r in rows]); el=np.array([r[2] for r in rows]); meas=np.array([r[3] for r in rows])
    uniq,inv=np.unique(ic,return_inverse=True); M=len(uniq)
    oneh=np.zeros((len(az),M)); oneh[np.arange(len(az)),inv]=1.0
    k=2*np.pi/LAM
    if fixed is None: dE,dN,dU=1.0,-3.0,0.0
    else: dE,dN,dU=fixed
    offs=np.zeros(M)
    for _ in range(8):
        pred=geom(az,el,dE,dN,dU)+offs[inv]; un=pred+wrap(meas-pred)
        cc,ss=np.cos(np.radians(el)),np.sin(np.radians(el))
        G=np.column_stack([k*cc*np.sin(np.radians(az)),k*cc*np.cos(np.radians(az)),k*ss])
        if fixed is None:
            sol,*_=np.linalg.lstsq(np.hstack([G,oneh]),np.radians(un),rcond=None); dE,dN,dU=sol[:3]; offs=np.degrees(sol[3:])
        else:
            sol,*_=np.linalg.lstsq(oneh,np.radians(un)-np.radians(geom(az,el,dE,dN,dU)),rcond=None); offs=np.degrees(sol)
    resid=wrap(meas-(geom(az,el,dE,dN,dU)+offs[inv]))
    dphi_daz=(360/LAM)*np.cos(np.radians(el))*(dE*np.cos(np.radians(az))-dN*np.sin(np.radians(az)))*(np.pi/180)
    good=np.abs(dphi_daz)>10; be=resid[good]/dphi_daz[good]
    M2FT=3.28084
    return (dE*M2FT,dN*M2FT,dU*M2FT), np.sqrt(np.mean(resid**2)), np.sqrt(np.nanmean(be**2))

def main():
    import argparse
    ap=argparse.ArgumentParser()
    ap.add_argument("--d8-rx1",required=True); ap.add_argument("--d8-rx2",required=True)
    ap.add_argument("--d14-rx1",required=True); ap.add_argument("--d14-rx2",required=True)
    ap.add_argument("--scratch",default="/private/tmp/claude-501/s/803239902022/scratchpad")
    a=ap.parse_args()
    print("fitting self-cal on Dec-8..."); r8=collect(a.d8_rx1,a.d8_rx2,240,a.scratch)
    bl8,ph8,be8=selfcal(r8)
    print(f"  Dec-8 self-cal baseline: E={bl8[0]:+.1f} N={bl8[1]:+.1f} U={bl8[2]:+.1f} ft ; phase-resid {ph8:.0f} deg, AoA {be8:.2f} deg")
    print("collecting Dec-14..."); r14=collect(a.d14_rx1,a.d14_rx2,288,a.scratch)
    bl14,ph14,be14=selfcal(r14)
    print(f"  Dec-14 OWN self-cal:     E={bl14[0]:+.1f} N={bl14[1]:+.1f} U={bl14[2]:+.1f} ft ; phase-resid {ph14:.0f} deg, AoA {be14:.2f} deg")
    # FROZEN Dec-8 baseline applied to Dec-14 (no refit of geometry; per-aircraft offset only)
    M2M=1/3.28084; fixed=(bl8[0]*M2M,bl8[1]*M2M,bl8[2]*M2M)
    _,phf,bef=selfcal(r14, fixed=fixed)
    print(f"\n  CROSS-DATE: Dec-8 baseline FROZEN, applied to Dec-14 (no geometry refit):")
    print(f"    phase-resid {phf:.0f} deg (vs {ph14:.0f} own), AoA accuracy {bef:.2f} deg (vs {be14:.2f} own)")
    print(f"    baseline agreement Dec-8 vs Dec-14: dE {abs(bl8[0]-bl14[0]):.1f} ft, dN {abs(bl8[1]-bl14[1]):.1f} ft, dU {abs(bl8[2]-bl14[2]):.1f} ft")
    ok = bef < be14*1.5
    print(f"  VERDICT: {'VALIDATED -- frozen Dec-8 baseline predicts Dec-14 bearings nearly as well as Dec-14 own fit -> real hardware geometry, not overfit' if ok else 'baselines differ -- hardware may have moved between sessions'}")

if __name__=="__main__": main()
