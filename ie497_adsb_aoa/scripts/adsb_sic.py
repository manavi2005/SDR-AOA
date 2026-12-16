#!/usr/bin/env python3
"""
adsb_sic.py -- iterative successive-interference-cancellation on the raw 1090 IQ,
plus "what's left under the ADS-B" residual analysis.

For every dump1090-decoded message we KNOW the exact 112 transmitted bits, so we can
reconstruct its ideal PPM waveform, fit (carrier, sub-sample delay, complex gain) and
SUBTRACT it from the IQ. Do that for all decoded aircraft, re-decode the residual to
surface collision-masked messages, and repeat. Then look at the residual spectrum /
message census = everything the ADS-B layer was sitting on top of (TCAS, Mode A/C, the
coherent spur comb).

SC16Q11, 2.4 MSPS, rx1 (temporal SIC is per-channel). Read-only on the data files.
"""
import argparse, os, subprocess
from collections import Counter
import numpy as np
import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
import pyModeS as pms

FS = 2.4e6; SPU = FS/1e6
DUMP = "/opt/homebrew/opt/dump1090-fa/bin/dump1090"

# preamble pulse intervals (us) + builder for data PPM intervals from the 112 bits
PRE = [(0,.5),(1,1.5),(3.5,4),(4.5,5)]
def msg_intervals(hex28):
    bits = bin(int(hex28,16))[2:].zfill(112)
    iv = list(PRE)
    for i,b in enumerate(bits):
        s = 8.0 + i
        iv.append((s, s+0.5) if b=="1" else (s+0.5, s+1.0))
    return np.array(iv)  # (116,2) in us

L = int(round(8*SPU)); TMPL = np.zeros(L)
for a,b in PRE: TMPL[int(round(a*SPU)):int(round(b*SPU))] = 1
TMPL -= TMPL.mean(); TMPL /= np.linalg.norm(TMPL)+1e-9

def align_frac(ea, si):
    c = si-196; w0 = max(0, c-60)
    if w0 < 1 or c+60+L >= len(ea): return None
    corr = np.correlate(ea[w0:c+60+L], TMPL, "valid"); pk = int(np.argmax(corr))
    if pk < 1 or pk+1 >= len(corr): return float(w0+pk)
    y0,y1,y2 = corr[pk-1],corr[pk],corr[pk+1]; den = y0-2*y1+y2
    return w0+pk+(0.5*(y0-y2)/den if den else 0.0)

def carrier(z):
    e = np.abs(z); m = e > 0.35*e.max()
    if m.sum() < 12: return 0.0
    zz = z[m]; tt = np.flatnonzero(m)/FS
    fg = np.linspace(-3e5,3e5,1201); f0 = fg[int(np.argmax(np.abs(np.exp(-1j*2*np.pi*np.outer(fg,tt))@zz)))]
    fg2 = np.linspace(f0-500,f0+500,401); return fg2[int(np.argmax(np.abs(np.exp(-1j*2*np.pi*np.outer(fg2,tt))@zz)))]

def coverage(p0f, hex28, K):
    """fractional pulse-coverage envelope (0..1) over K samples starting near p0f."""
    iv = msg_intervals(hex28)
    k0 = int(np.floor(p0f)) - 1
    kk = np.arange(k0, k0+K)
    lo = (kk - p0f)/FS*1e6; hi = lo + (1.0/FS*1e6)        # each sample's time window (us) rel pulse start
    ov = np.maximum(0.0, np.minimum(hi[:,None], iv[:,1][None,:]) - np.maximum(lo[:,None], iv[:,0][None,:]))
    cov = ov.sum(1)/(1.0/FS*1e6)
    return k0, kk, np.clip(cov, 0, 1)

def subtract(iq, si, hex28):
    """reconstruct msg waveform, LS-fit complex gain, subtract in place. return cancelled energy."""
    ea = np.abs(iq); p0f = align_frac(ea, si)
    if p0f is None: return 0.0, 0.0
    K = int(round(120*SPU))+4
    k0, kk, cov = coverage(p0f, hex28, K)
    if k0 < 0 or k0+K > len(iq) or cov.sum() < 5: return 0.0, 0.0
    seg = iq[k0:k0+K]
    f0 = carrier(seg if (np.abs(seg)>0.5*np.abs(seg).max()).sum()>=12 else seg)
    s = cov*np.exp(1j*2*np.pi*f0*(kk/FS))
    on = cov > 0.05
    if on.sum() < 8: return 0.0, 0.0
    g = np.sum(seg[on]*np.conj(s[on]))/ (np.sum(np.abs(s[on])**2)+1e-12)
    e_before = np.sum(np.abs(seg[on])**2)
    iq[k0:k0+K] = seg - g*s
    e_after = np.sum(np.abs(iq[k0:k0+K][on])**2)
    return e_before, e_after

def decode(iq, scr):
    ch = os.path.join(scr,"sic.sc16")
    xr = np.empty(iq.size*2, dtype=np.float32); xr[0::2]=iq.real*2048; xr[1::2]=iq.imag*2048
    np.clip(xr,-32767,32767).astype("<i2").tofile(ch)
    out = subprocess.run([DUMP,"--ifile",ch,"--iformat","SC16Q11","--raw","--mlat"],
                         capture_output=True,text=True).stdout
    os.remove(ch)
    msgs=[]
    for l in out.splitlines():
        if l.startswith("@") and l.endswith(";"):
            h=l[13:-1]; si=int(l[1:13],16)//5
            msgs.append((si,h))
    return msgs

def df17_key(si,h):
    try:
        if len(h)==28 and pms.df(h)==17 and pms.crc(h)==0:
            return (h, round(si/50))
    except Exception: pass
    return None

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--rx1",required=True); ap.add_argument("--offset-s",type=float,default=120)
    ap.add_argument("--dur-s",type=float,default=8.0); ap.add_argument("--rounds",type=int,default=4)
    ap.add_argument("--scratch",default="/private/tmp/claude-501/s/803239902022/scratchpad")
    ap.add_argument("--figdir",default="figures")
    args=ap.parse_args()
    off=int(args.offset_s*FS); n=int(args.dur_s*FS)
    v=np.fromfile(args.rx1,dtype="<i2",count=n*2,offset=off*4)
    iq=((v[0::2]+1j*v[1::2]).astype(np.complex64))/2048.0
    E0=np.mean(np.abs(iq)**2)

    # --- VALIDATION GATE: cancel the single strongest DF17, report dB ---
    msgs0=decode(iq,args.scratch)
    df17=[(si,h) for si,h in msgs0 if df17_key(si,h)]
    # strongest = highest local envelope
    ea=np.abs(iq)
    def strength(si):
        p=align_frac(ea,si);
        return 0 if p is None else ea[int(p):int(p)+288].max()
    df17s=sorted(df17,key=lambda m:-strength(m[0]))
    test=iq.copy()
    eb,ea_=subtract(test,df17s[0][0],df17s[0][1])
    print(f"VALIDATION: strongest DF17 {df17s[0][1][:8]} single-message cancellation = {10*np.log10(eb/(ea_+1e-20)):.1f} dB")
    if eb and 10*np.log10(eb/(ea_+1e-20))<2:
        print("  (weak cancellation -- reconstruction needs work; loop results suspect)")

    # --- ITERATIVE SIC ---
    seen=set(); cum=[]; energy=[]; per_round=[]
    res=iq.copy()
    for r in range(args.rounds):
        ms=decode(res,args.scratch)
        fresh=0
        for si,h in ms:
            k=df17_key(si,h)
            if k and k not in seen: seen.add(k); fresh+=1
        per_round.append(fresh); cum.append(len(seen))
        energy.append(10*np.log10(np.mean(np.abs(res)**2)/E0))
        # subtract every decoded 112-bit DF17 (and DF11 all-call) this round
        ncan=0
        for si,h in ms:
            try:
                if len(h)==28 and pms.df(h)==17 and pms.crc(h)==0:
                    subtract(res,si,h); ncan+=1
            except Exception: pass
        print(f"  round {r}: decoded {len(ms)} msgs, {fresh} NEW unique DF17 (cum {len(seen)}), band energy {energy[-1]:+.1f} dB, subtracted {ncan}")
        if r>0 and fresh==0: break

    # --- residual spectrum: what's left under the ADS-B ---
    fr=np.fft.fftshift(np.fft.fftfreq(min(len(iq),1<<19),1/FS))/1e3
    def psd(x):
        w=x[:1<<19]*np.hanning(min(len(x),1<<19))
        return 20*np.log10(np.abs(np.fft.fftshift(np.fft.fft(w)))+1e-9)
    os.makedirs(args.figdir,exist_ok=True)
    fig,ax=plt.subplots(1,3,figsize=(16,4.5))
    ax[0].plot(range(len(cum)),cum,"o-"); ax[0].set_xlabel("SIC round"); ax[0].set_ylabel("cumulative unique DF17")
    ax[0].set_title(f"Messages recovered by iterative SIC\n(+{cum[-1]-cum[0]} after round 0)")
    ax[1].plot(range(len(energy)),energy,"s-",color="crimson"); ax[1].set_xlabel("SIC round"); ax[1].set_ylabel("band energy vs raw (dB)")
    ax[1].set_title("Band clearing: energy removed each round")
    ax[2].plot(fr,psd(iq),lw=.4,label="raw",alpha=.7); ax[2].plot(fr,psd(res),lw=.4,label="after SIC",alpha=.7)
    ax[2].set_xlabel("baseband kHz"); ax[2].set_ylabel("dB"); ax[2].legend(); ax[2].set_title("What's left under the ADS-B")
    fig.suptitle(f"Iterative SIC on 1090 MHz: {args.dur_s:.0f}s @ {args.offset_s:.0f}s  |  {cum[-1]} unique DF17 recovered, {energy[-1]:+.1f} dB cleared")
    fig.tight_layout(); fig.savefig(f"{args.figdir}/sic_iterative.png",dpi=120)
    print(f"total unique DF17 recovered: {cum[-1]} (round-0 baseline {cum[0]}, +{cum[-1]-cum[0]} via SIC)")
    print(f"band energy after SIC: {energy[-1]:+.1f} dB vs raw")
    print(f"figure -> {args.figdir}/sic_iterative.png")

if __name__=="__main__":
    main()
