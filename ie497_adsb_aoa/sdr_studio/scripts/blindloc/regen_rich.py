import sys, json, math
sys.path.insert(0, 'scripts')
import numpy as np, pyModeS as pms
from adsb_beam_response import load_win, measure, FS, _burst_region

TRUTH=(41.88279,-87.64671,276.0); FT2M=0.3048
LAM=299792458/1090e6
RECS={
 'dec8': ('scripts/blindloc/../../..','dec8'),
}
BEAST_DIR='scratch'
DATA='../../ie497_adsb_aoa/data'
FILES={
 'dec8': ('dec8_beast_allDF.txt', f'{DATA}/20261208T211731.461248969_rx1.dat', f'{DATA}/20261208T211731.461248969_rx2.dat'),
 'dec14':('dec14_beast_allDF.txt',f'{DATA}/20261214T192114.916818175_rx1.dat',f'{DATA}/20261214T192114.916818175_rx2.dat'),
}
def parse_beast(line):
    line=line.strip()
    if not line or line[0]!='@': return None
    body=line[1:].rstrip(';')
    if len(body)<40: return None
    return int(body[:12],16)/12e6, body[12:40]

def carrier_offset(x1,x2):
    """Residual LO/carrier offset (Hz) from the phase slope over the strongest-channel pulse samples."""
    p=np.abs(x1)**2+np.abs(x2)**2
    reg=_burst_region(p)
    if reg is None: return None
    lo,hi,_=reg; s1=x1[lo:hi]; 
    pulse=np.abs(s1)**2>0.4*np.max(np.abs(s1)**2)
    s=s1[pulse]
    if s.size<16: return None
    d=s[1:]*np.conj(s[:-1])
    return float(np.angle(np.sum(d))*FS/(2*math.pi))

def azel(lat,lon,alt_ft):
    la0=math.radians(TRUTH[0]); COSL=math.cos(la0)
    e=(lon-TRUTH[1])*111320*COSL; n=(lat-TRUTH[0])*110540; u=alt_ft*FT2M-TRUTH[2]
    horiz=math.hypot(e,n); return (math.degrees(math.atan2(e,n)))%360, math.degrees(math.atan2(u,horiz)), math.hypot(horiz,u)

def run(limit=None):
    out=[]
    for rec,(beast,rx1,rx2) in FILES.items():
        n=0
        for line in open(f'{BEAST_DIR}/{beast}'):
            pm=parse_beast(line)
            if pm is None: continue
            ts,msg=pm
            if len(msg)!=28: continue
            try:
                if pms.df(msg)!=17 or pms.crc(msg)!=0: continue
                tc=pms.adsb.typecode(msg)
                if not ((9<=tc<=18) or (20<=tc<=22)): continue
                pos=pms.adsb.position_with_ref(msg,TRUTH[0],TRUTH[1]); alt=pms.adsb.altitude(msg)
                if pos is None or alt is None: continue
                lat,lon=pos
            except Exception: continue
            s0=int(ts*FS)-700
            x1=load_win(rx1,s0,1400); x2=load_win(rx2,s0,1400)
            if len(x1)<1400 or len(x2)<1400: continue
            m=measure(x1,x2)
            if m is None: continue
            cf=carrier_offset(x1,x2)
            az,el,rng=azel(lat,lon,float(alt))
            out.append(dict(rec=rec, ic=pms.adsb.icao(msg).lower(), t=ts, tc=int(tc),
                            lat=float(lat), lon=float(lon), alt=float(alt), az=az, el=el, rng_km=rng/1000,
                            cf=cf, **{k:(None if v is None else float(v)) for k,v in m.items()}))
            n+=1
            if limit and n>=limit: break
        print(f"{rec}: {n} rows", flush=True)
        if limit: break
    return out

if __name__=='__main__':
    lim=int(sys.argv[1]) if len(sys.argv)>1 else None
    out=run(lim)
    if lim:
        import pprint; pprint.pprint(out[:3]); print(f"... {len(out)} rows (smoke)")
    else:
        json.dump(out, open('features_rich.json','w')); print(f"TOTAL {len(out)} -> features_rich.json", flush=True)
