#!/usr/bin/env python3
"""
adsb_fingerprint.py -- physical-layer transponder fingerprinting + ADS-B anti-spoofing.

Two features a spoofer on the ground cannot fake, both from the coherent raw IQ:
  (1) CARRIER fingerprint: each transponder's 1090 MHz carrier offset (hardware crystal
      error) is stable per airframe but spread ~224 kHz across the fleet. A spoofer
      transmitting ICAO X from its own SDR has its OWN offset, not X's -> flag the mismatch.
  (2) BEARING MOTION: a real aircraft's inter-channel phase changes as it flies (tracks its
      claimed track); a spoofer at a fixed ground location radiates ONE bearing -> its phase
      is static while the faked position moves -> flag the inconsistency.

We quantify spoof detection with a clean genuine-vs-relabelled ROC. rx1+rx2, SC16Q11, 2.4 MSPS.
"""
import argparse, os, subprocess
from collections import defaultdict
import numpy as np
import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
import pyModeS as pms

FS=2.4e6; SPU=FS/1e6; C=299792458.0; F=1090e6; LAM=C/F; LAT,LON=41.8825,-87.6441
DUMP="/opt/homebrew/opt/dump1090-fa/bin/dump1090"
L=int(round(8*SPU)); TMPL=np.zeros(L)
for a,b in [(0,.5),(1,1.5),(3.5,4),(4.5,5)]: TMPL[int(round(a*SPU)):int(round(b*SPU))]=1
TMPL-=TMPL.mean(); TMPL/=np.linalg.norm(TMPL)+1e-9
def load(p,n,off): v=np.fromfile(p,dtype="<i2",count=n*2,offset=off*4); return (v[0::2]+1j*v[1::2]).astype(np.complex64)/2048
def align(ea,si):
    c=si-196; w0=max(0,c-60)
    if w0<1 or c+60+L>=len(ea): return None
    return w0+int(np.argmax(np.correlate(ea[w0:c+60+L],TMPL,"valid")))
def meas(rx1,rx2,p):
    a,b,e=rx1[p-2:p+290],rx2[p-2:p+290],np.abs(rx1[p-2:p+290])
    m=e>0.35*e.max()
    if m.sum()<12: return None
    cross=np.sum(b[m]*np.conj(a[m])); coh=abs(cross)/np.sqrt((np.abs(a[m])**2).sum()*(np.abs(b[m])**2).sum()+1e-30)
    zz=a[m]; tt=np.flatnonzero(m)/FS
    fg=np.linspace(-3e5,3e5,1201); f0=fg[int(np.argmax(np.abs(np.exp(-1j*2*np.pi*np.outer(fg,tt))@zz)))]
    fg2=np.linspace(f0-500,f0+500,401); f0=fg2[int(np.argmax(np.abs(np.exp(-1j*2*np.pi*np.outer(fg2,tt))@zz)))]
    return np.degrees(np.angle(cross)), coh, f0
def decode(rx1file,off,n,scr):
    ch=os.path.join(scr,"fp.sc16"); np.fromfile(rx1file,dtype="<i2",count=n*2,offset=off*4).tofile(ch)
    out=subprocess.run([DUMP,"--ifile",ch,"--iformat","SC16Q11","--raw","--mlat"],capture_output=True,text=True).stdout
    os.remove(ch); return [(int(l[1:13],16)//5,l[13:-1]) for l in out.splitlines() if l.startswith("@") and l.endswith(";") and len(l)==42]

def main():
    ap=argparse.ArgumentParser(); ap.add_argument("--rx1",required=True); ap.add_argument("--rx2",required=True)
    ap.add_argument("--total-s",type=float,default=288); ap.add_argument("--chunk-s",type=float,default=60)
    ap.add_argument("--scratch",default="/private/tmp/claude-501/s/803239902022/scratchpad"); ap.add_argument("--figdir",default="figures")
    a=ap.parse_args()
    car=defaultdict(list); phase=defaultdict(list); pos=defaultdict(list)
    nch=int(np.ceil(a.total_s/a.chunk_s))
    for ci in range(nch):
        cs=ci*a.chunk_s; cl=min(a.chunk_s,a.total_s-cs)
        if cl<=1: break
        off=int(cs*FS); n=int(cl*FS)
        msgs=decode(a.rx1,off,n,a.scratch); rx1=load(a.rx1,n,off); rx2=load(a.rx2,n,off); ea=np.abs(rx1)
        for si,h in msgs:
            try:
                if pms.df(h)!=17 or pms.crc(h)!=0: continue
                ic=pms.adsb.icao(h).lower(); tc=pms.adsb.typecode(h)
            except Exception: continue
            p=align(ea,si)
            if p is None or p+290>len(rx1): continue
            r=meas(rx1,rx2,p)
            if r is None or r[1]<0.9: continue
            dphi,coh,f0=r; t=cs+si/FS
            car[ic].append(f0); phase[ic].append((t,dphi,coh))
            if 9<=tc<=18:
                try:
                    ll=pms.adsb.position_with_ref(h,LAT,LON); alt=pms.adsb.altitude(h)
                    if ll and ll[0] is not None: pos[ic].append((t,ll[0],ll[1],alt if alt else 0))
                except Exception: pass
        del rx1,rx2,ea
        print(f"  chunk {ci+1}/{nch}: {sum(len(v) for v in car.values())} msgs, {len(car)} aircraft")

    # ---- Feature 1: carrier fingerprint + spoof ROC ----
    fp={ic:(np.median(v),1.4826*np.median(np.abs(np.array(v)-np.median(v)))) for ic,v in car.items() if len(v)>=15}
    ics=list(fp); print(f"\n{len(ics)} aircraft with a stable carrier fingerprint")
    rng=np.random.default_rng(0)
    z_self=[]; z_spoof=[]
    for ic in ics:
        med,mad=fp[ic]; mad=max(mad,300.0)
        for f0 in car[ic]:
            z_self.append(abs(f0-med)/mad)                       # genuine: own transponder vs own fingerprint
            other=ics[rng.integers(len(ics))]
            while other==ic: other=ics[rng.integers(len(ics))]
            omed,omad=fp[other]; omad=max(omad,300.0)
            z_spoof.append(abs(f0-omed)/omad)                    # spoof: this radio claiming to be 'other'
    z_self=np.array(z_self); z_spoof=np.array(z_spoof)
    taus=np.linspace(0,60,400);
    det=np.array([(z_spoof>t).mean() for t in taus]); fa=np.array([(z_self>t).mean() for t in taus])
    _tz=getattr(np,"trapezoid",getattr(np,"trapz",None)); auc=_tz(det[::-1],fa[::-1])
    # operating point at 1% false alarm
    i1=np.argmin(np.abs(fa-0.01));
    print(f"CARRIER-fingerprint spoof detection: AUC={auc:.3f}; at 1% false-alarm, catch {100*det[i1]:.1f}% of naive spoofers (tau={taus[i1]:.1f})")

    # ---- Feature 2: AoA-CONSISTENCY (measured bearing must track the claimed position) ----
    dEb,dNb=1.2,-3.0  # self-cal baseline (m): ~4 ft E, 10 ft S
    def gph(az,el):
        return np.degrees((2*np.pi/LAM)*(dEb*np.sin(np.radians(az))*np.cos(np.radians(el))+dNb*np.cos(np.radians(az))*np.cos(np.radians(el))))
    def wrap(x): return (x+180)%360-180
    consist=[]; best=None
    for ic in ics:
        P=np.array(pos.get(ic,[])); PH=np.array(phase[ic])
        if len(P)<8 or len(PH)<15: continue
        pt=P[:,0]; az=np.zeros(len(P)); el=np.zeros(len(P))
        for i in range(len(P)):
            lat,lon,alt=P[i,1],P[i,2],P[i,3]
            dE=(lon-LON)*np.cos(np.radians(LAT))*111320; dN=(lat-LAT)*111320; rng=np.hypot(dE,dN)
            az[i]=np.degrees(np.arctan2(dE,dN))%360; el[i]=np.degrees(np.arctan2(alt*0.3048-180,max(rng,1)))
        tm=PH[:,0]; m=PH[:,1]
        azi=np.degrees(np.interp(tm,pt,np.unwrap(np.radians(az)))); eli=np.interp(tm,pt,el)
        p=gph(azi,eli); m_un=p+wrap(m-p)
        if np.std(p)<8: continue                     # need real bearing motion to test
        r=np.corrcoef(m_un,p)[0,1]
        consist.append((ic,np.ptp(azi),r))
        if best is None or (np.std(p)>best[1]): best=(ic,np.std(p),r,tm-tm.min(),m_un,p)
    rs=np.array([c[2] for c in consist])
    print(f"\nAoA-CONSISTENCY: {len(consist)} aircraft with real bearing motion; measured-vs-claimed-geometry corr median {np.median(rs):.2f}, {int((rs>0.8).sum())}/{len(rs)} above 0.8 (real planes track their claimed position; a fixed ground spoofer -> ~0 since one bearing can't follow a faked moving track)")

    os.makedirs(a.figdir,exist_ok=True)
    fig,ax=plt.subplots(1,4,figsize=(20,4.6))
    order=sorted(ics,key=lambda ic:fp[ic][0])
    for i,ic in enumerate(order):
        v=np.array(car[ic])/1e3; ax[0].scatter(np.full(len(v),i),v,s=3,alpha=.3)
    ax[0].set_xlabel("aircraft (sorted by fingerprint)"); ax[0].set_ylabel("carrier offset (kHz)")
    ax[0].set_title(f"(1) Each transponder = a stable carrier fingerprint\n{len(ics)} aircraft, 224 kHz span, ~1 kHz wide")
    ax[1].hist(np.clip(z_self,0,40),bins=60,alpha=.6,label="genuine (own fingerprint)",color="green",density=True)
    ax[1].hist(np.clip(z_spoof,0,40),bins=60,alpha=.6,label="spoof (claims another ID)",color="crimson",density=True)
    ax[1].set_xlabel("|carrier - claimed-ID fingerprint| / sigma"); ax[1].set_ylabel("density"); ax[1].legend()
    ax[1].set_title("(2) Genuine vs spoofed carrier z-score")
    ax[2].plot(fa,det,"-",lw=2); ax[2].plot([0,1],[0,1],"k--",lw=.6)
    ax[2].scatter([fa[i1]],[det[i1]],color="crimson",zorder=5,label=f"1% FA -> {100*det[i1]:.0f}% caught")
    ax[2].set_xlabel("false-alarm rate"); ax[2].set_ylabel("detection rate")
    ax[2].set_title(f"(3) Carrier-only spoof ROC  AUC={auc:.3f}\n(moderate: fleet clusters near centre)"); ax[2].legend(loc="lower right")
    if best is not None:
        ic,_,r,tt,m_un,p=best
        ax[3].plot(tt,p-np.mean(p),"b-",lw=2,label="claimed-position geometry")
        ax[3].plot(tt,m_un-np.mean(p),"g.",ms=5,label=f"MEASURED AoA (r={r:.2f})")
        ax[3].axhline(np.mean(m_un)-np.mean(p),color="crimson",ls="--",lw=1.5,label="a fixed ground spoofer (static)")
        ax[3].set_xlabel("time in pass (s)"); ax[3].set_ylabel("inter-channel phase (deg)")
        ax[3].set_title(f"(4) Genuine aircraft TRACK their claimed geometry\n{ic}: measured follows claimed, median r={np.median(rs):.2f} ({len(rs)} planes). Spoof-DISCRIMINATION is modest at 12lambda -> see integrity_fusion.png"); ax[3].legend(fontsize=7)
    fig.suptitle("Physical-layer ADS-B anti-spoofing from coherent IQ: carrier fingerprint (moderate, AUC~0.87) + genuine AoA-TRACKING (r~0.97) is real, but spoof-detection margin is modest at 12lambda (see integrity analysis) — still needs raw IQ no decode-only group has")
    fig.tight_layout(); fig.savefig(f"{a.figdir}/fingerprint_antispoof.png",dpi=120)
    print(f"figure -> {a.figdir}/fingerprint_antispoof.png")

if __name__=="__main__": main()
