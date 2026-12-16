#!/usr/bin/env python3
"""
adsb_separation.py -- complex-weight (amplitude+phase) spatial separation beats phase-only
nulling for overlapping ADS-B, on real data.

Mechanism: the two antennas see each aircraft at a DIFFERENT amplitude (ratio
rho=|x2/x1|, median ~0.38 here, from the 17 dB azimuth pattern). A unit-modulus phase-only
weight e^{j phi} cannot null an interferer with rho != 1 -> that, not just multipath, is why the
Finding-11b phase-scan beamformer capped at ~8 dB. A complex weight w=h (matching amplitude+phase)
nulls it. We show both (a) the per-message null depth, and (b) that a complex-weight recovery scan
decodes far more collision-masked messages than a phase-only scan -- in place on the real capture.
SC16Q11, 2.4 MSPS. Read-only on data.
"""
import os, subprocess
import numpy as np
import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
import pyModeS as pms

FS=2.4e6; SPU=FS/1e6; DUMP="/opt/homebrew/opt/dump1090-fa/bin/dump1090"
L=int(round(8*SPU)); TMPL=np.zeros(L)
for a,b in [(0,.5),(1,1.5),(3.5,4),(4.5,5)]: TMPL[int(round(a*SPU)):int(round(b*SPU))]=1
TMPL-=TMPL.mean(); TMPL/=np.linalg.norm(TMPL)+1e-9

def main():
    import argparse
    ap=argparse.ArgumentParser(); ap.add_argument("--rx1",required=True); ap.add_argument("--rx2",required=True)
    ap.add_argument("--offset-s",type=float,default=120); ap.add_argument("--dur-s",type=float,default=15)
    ap.add_argument("--scratch",default="/private/tmp/claude-501/s/803239902022/scratchpad"); ap.add_argument("--figdir",default="figures")
    a=ap.parse_args()
    off=int(a.offset_s*FS); n=int(a.dur_s*FS)
    def ld(p): v=np.fromfile(p,dtype="<i2",count=n*2,offset=off*4); return (v[0::2]+1j*v[1::2]).astype(np.complex64)/2048
    rx1=ld(a.rx1); rx2=ld(a.rx2); ea=np.abs(rx1)
    def dec(z):
        x=np.empty(z.size*2,dtype=np.float32); x[0::2]=z.real*2048; x[1::2]=z.imag*2048
        np.clip(x,-32767,32767).astype("<i2").tofile(a.scratch+"/cw.sc16")
        out=subprocess.run([DUMP,"--ifile",a.scratch+"/cw.sc16","--iformat","SC16Q11","--raw","--mlat"],capture_output=True,text=True).stdout
        keys=set(); poss=[]
        for l in out.splitlines():
            if l.startswith("@") and l.endswith(";") and len(l)==42:
                h=l[13:-1]; si=int(l[1:13],16)//5
                try:
                    if pms.df(h)==17 and pms.crc(h)==0: keys.add((h,round(si/60))); poss.append(si)
                except Exception: pass
        return keys,poss
    k1,pos=dec(rx1); k2,_=dec(rx2); single=k1|k2
    def align(si):
        c=si-196; w0=max(0,c-60)
        if w0<1 or c+60+L>=len(ea): return None
        return w0+int(np.argmax(np.correlate(ea[w0:c+60+L],TMPL,"valid")))
    # (A) mechanism: rho + null depth phase-only vs complex, on strong isolated messages
    sis=np.array(sorted(pos)); rho=[]; sp=[]; sc=[]
    for si in sis:
        d=np.abs(sis-si); d=d[d>0]
        if d.min()<700: continue
        p=align(si)
        if p is None or p+288>len(rx1): continue
        x1=rx1[p:p+288]; x2=rx2[p:p+288]; e=np.abs(x1); m=e>0.5*e.max()
        if m.sum()<20 or e.max()<0.3: continue
        x1,x2=x1[m],x2[m]; h=np.vdot(x1,x2)/np.vdot(x1,x1); th=np.angle(h); Pw=np.vdot(x2,x2).real
        rho.append(abs(h)); sc.append(10*np.log10(Pw/(np.vdot(x2-h*x1,x2-h*x1).real+1e-12)))
        sp.append(10*np.log10(Pw/(np.vdot(x2-np.exp(1j*th)*x1,x2-np.exp(1j*th)*x1).real+1e-12)))
        if len(rho)>=150: break
    rho=np.array(rho); sp=np.array(sp); sc=np.array(sc)
    print(f"mechanism ({len(rho)} msgs): rho median {np.median(rho):.2f}; null depth phase-only {np.median(sp):.1f} dB -> complex {np.median(sc):.1f} dB (+{np.median(sc)-np.median(sp):.0f} dB)")
    # (B) recovery scan: phase-only (|w|=1) vs complex (rho x phase), in place
    phis=np.linspace(0,2*np.pi,8,endpoint=False); rhos=[0.4,0.7,1.0,1.5,2.5]
    phase_new=set(); complex_new=set()
    for r in rhos:
        for ph in phis:
            k,_=dec(rx1-(r*np.exp(1j*ph))*rx2); k=k-single; complex_new|=k
            if abs(r-1.0)<1e-6: phase_new|=k
    if os.path.exists(a.scratch+"/cw.sc16"): os.remove(a.scratch+"/cw.sc16")
    print(f"recovery: single-union {len(single)}; phase-only +{len(phase_new)}; COMPLEX +{len(complex_new)} ({len(complex_new)/max(len(phase_new),1):.2f}x); complex-only recoveries {len(complex_new-phase_new)}")

    os.makedirs(a.figdir,exist_ok=True)
    fig,ax=plt.subplots(1,3,figsize=(17,5))
    ax[0].hist(rho,bins=25,color="#37a"); ax[0].axvline(1,color="k",ls=":")
    ax[0].set_xlabel(r"amplitude imbalance $\rho=|x_2/x_1|$"); ax[0].set_ylabel("messages")
    ax[0].set_title(f"(1) Two antennas, different amplitude per aircraft\nmedian rho={np.median(rho):.2f} -> unit-modulus weight can't null")
    ax[1].hist(sp,bins=25,alpha=.6,color="#c33",label=f"phase-only (med {np.median(sp):.0f} dB)")
    ax[1].hist(sc,bins=25,alpha=.6,color="#2a7",label=f"complex (med {np.median(sc):.0f} dB)")
    ax[1].set_xlabel("interferer null depth (dB)"); ax[1].set_ylabel("messages"); ax[1].legend(fontsize=8)
    ax[1].set_title(f"(2) Complex weight +{np.median(sc)-np.median(sp):.0f} dB null\n(explains & breaks the ~8 dB cap)")
    bars=[len(single),len(single)+len(phase_new),len(single)+len(complex_new)]
    ax[2].bar(["rx1 u rx2\nunion","+ phase-only\nscan","+ COMPLEX\nscan"],bars,color=["gray","#c33","#2a7"])
    for i,v in enumerate(bars): ax[2].text(i,v+8,str(v),ha="center",fontsize=9)
    ax[2].set_ylabel("unique DF17 decoded (15 s)")
    ax[2].set_title(f"(3) Real collision recovery: complex gets +{len(complex_new)}\nvs phase-only +{len(phase_new)} ({len(complex_new)/max(len(phase_new),1):.2f}x), {len(complex_new-phase_new)} phase-only misses")
    fig.suptitle(f"Complex-weight spatial separation of overlapping ADS-B: antennas' {np.median(rho):.2f} amplitude ratio cripples phase-only nulling; complex weight = +{np.median(sc)-np.median(sp):.0f} dB null and {len(complex_new)/max(len(phase_new),1):.2f}x more collision-masked messages recovered (real, in-place)")
    fig.tight_layout(); fig.savefig(f"{a.figdir}/collision_separation.png",dpi=120)
    print(f"figure -> {a.figdir}/collision_separation.png")

if __name__=="__main__": main()
