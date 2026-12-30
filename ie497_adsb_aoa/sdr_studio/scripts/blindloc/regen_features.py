import sys, json, math
sys.path.insert(0, 'scripts')
import numpy as np, pyModeS as pms
from adsb_beam_response import extract_at, FS

TRUTH=(41.88279,-87.64671)   # CPR reference only (aircraft positions are legit inputs)
RECS={
 'dec8': ('dec8_beast_allDF.txt',
   '../../ie497_adsb_aoa/data/20261208T211731.461248969_rx1.dat',
   '../../ie497_adsb_aoa/data/20261208T211731.461248969_rx2.dat'),
 'dec14':('dec14_beast_allDF.txt',
   '../../ie497_adsb_aoa/data/20261214T192114.916818175_rx1.dat',
   '../../ie497_adsb_aoa/data/20261214T192114.916818175_rx2.dat'),
}
def parse_beast(line):
    line=line.strip()
    if not line or line[0] not in '@': return None
    body=line[1:].rstrip(';')
    if len(body)<12+28: return None
    ts=int(body[:12],16)/12e6
    msg=body[12:12+28]
    return ts,msg
out=[]
for rec,(beast,rx1,rx2) in RECS.items():
    n_df17=0; n_pos=0; n_iq=0
    for line in open(beast):
        pm=parse_beast(line)
        if pm is None: continue
        ts,msg=pm
        if len(msg)!=28: continue
        try:
            if pms.df(msg)!=17 or pms.crc(msg)!=0: continue
        except Exception: continue
        n_df17+=1
        try:
            tc=pms.adsb.typecode(msg)
            if not ((9<=tc<=18) or (20<=tc<=22)): continue   # airborne position
            pos=pms.adsb.position_with_ref(msg, TRUTH[0], TRUTH[1])
            alt=pms.adsb.altitude(msg)
            if pos is None or alt is None: continue
            lat,lon=pos
        except Exception: continue
        n_pos+=1
        m=extract_at(rx1,rx2,ts)
        if m is None: continue
        n_iq+=1
        out.append(dict(rec=rec, ic=pms.adsb.icao(msg).lower(), t=ts,
                        lat=float(lat), lon=float(lon), alt=float(alt),
                        dphi=float(m['dphi']), coh=float(m['coh'])))
    print(f"{rec}: DF17={n_df17}  positioned={n_pos}  with-IQ-phase={n_iq}", flush=True)
json.dump(out, open('features.json','w'))
print(f"TOTAL rows={len(out)} -> features.json", flush=True)
