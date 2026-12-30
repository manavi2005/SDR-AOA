#!/usr/bin/env python3
"""Decode ADS-B navigation-integrity / accuracy fields per aircraft.

The aircraft's avionics self-certify their own position quality in the ADS-B
payload: NACp (accuracy), NIC (integrity containment radius), SIL (integrity
level), NACv (velocity accuracy), and the ADS-B version. None of it is
authenticated, so it is exactly the layer a spoofer forges for free and the
layer our independent physical checks (coherent AoA + crystal fingerprint) exist
to test.

Reads a Beast-format decode of a recording (produced by decode_capture.py /
dump1090) and writes a lab-ready summary to static/data/nav_integrity.json.

Usage: python3 scripts/decode_navint.py [beast.txt] [out.json]
"""
import sys, json, statistics
from collections import Counter, defaultdict
import pyModeS as pms

BEAST = sys.argv[1] if len(sys.argv) > 1 else \
    "scratch/mapdecode/beast.txt"
OUT = sys.argv[2] if len(sys.argv) > 2 else \
    "static/data/nav_integrity.json"


def load(path):
    msgs = []
    for l in open(path):
        l = l.strip().rstrip(";")
        if not l.startswith("@"):
            continue
        h = l[13:].upper()                      # drop '@' + 12-hex timestamp
        if len(h) == 28 and pms.df(h) in (17, 18) and pms.crc(h) == 0:
            msgs.append(h)
    return msgs


def nicb(h):                                    # ME bit 8 = NIC supplement-B (airborne pos)
    return int(bin(int(h[8:22], 16))[2:].zfill(56)[7])


def decode(msgs):
    ver = defaultdict(Counter); nacp = defaultdict(Counter); epu = defaultdict(list)
    nacv = defaultdict(Counter); velerr = defaultdict(list); sil = defaultdict(Counter)
    nic = defaultdict(Counter); rc = defaultdict(list); nmsg = Counter()
    NICa = {}
    # supplement A per aircraft, first pass over op-status
    for h in msgs:
        if pms.adsb.typecode(h) == 31:
            try:
                NICa[pms.adsb.icao(h)] = pms.adsb.nic_a_c(h)[0]
            except Exception:
                pass
    for h in msgs:
        ic = pms.adsb.icao(h); tc = pms.adsb.typecode(h); nmsg[ic] += 1
        if tc == 31:
            v = pms.adsb.version(h); ver[ic][v] += 1
            try:
                p, e, _ = pms.adsb.nac_p(h)
                if p is not None:
                    nacp[ic][p] += 1
                    if e is not None: epu[ic].append(e)
            except Exception: pass
            try:
                ph, _, unit = pms.adsb.sil(h, v)
                if ph is not None: sil[ic][(ph, unit)] += 1
            except Exception: pass
        elif tc == 29:
            try:
                p, e, _ = pms.adsb.nac_p(h)
                if p is not None:
                    nacp[ic][p] += 1
                    if e is not None: epu[ic].append(e)
            except Exception: pass
        elif tc == 19:
            try:
                nv, hv, _ = pms.adsb.nac_v(h)
                if nv is not None:
                    nacv[ic][nv] += 1
                    if hv is not None: velerr[ic].append(hv)
            except Exception: pass
        elif (9 <= tc <= 18 or 20 <= tc <= 22) and ic in NICa:
            try:
                n, r = pms.adsb.nic_v2(h, NICa[ic], nicb(h))
                if n is not None:
                    nic[ic][n] += 1
                    if r is not None: rc[ic].append(r)
            except Exception: pass

    mode = lambda c: c.most_common(1)[0][0] if c else None
    ac = []
    for ic in sorted(nmsg, key=lambda x: -nmsg[x]):
        s = mode(sil[ic])
        ac.append(dict(
            icao=ic, n=nmsg[ic], version=mode(ver[ic]),
            nacp=mode(nacp[ic]),
            epu=round(statistics.median(epu[ic]), 1) if epu[ic] else None,
            nacv=mode(nacv[ic]),
            velerr=round(statistics.median(velerr[ic]), 2) if velerr[ic] else None,
            nic=mode(nic[ic]),
            rc=round(statistics.median(rc[ic]), 1) if rc[ic] else None,
            sil_prob=(s[0] if s else None)))
    return ac


def summarize(ac):
    has = [a for a in ac if a["version"] is not None or a["nacp"] is not None
           or a["nacv"] is not None]
    nacp = Counter(a["nacp"] for a in ac if a["nacp"] is not None)
    nacv = Counter(a["nacv"] for a in ac if a["nacv"] is not None)
    nic = Counter(a["nic"] for a in ac if a["nic"] is not None)
    n_v2 = sum(1 for a in ac if a["version"] == 2)
    n_sil3 = sum(1 for a in ac if a["sil_prob"] == 1e-7)
    nacp_tot = sum(nacp.values())
    nacp_ge9 = nacp.get(10, 0) + nacp.get(9, 0) + nacp.get(11, 0)
    # per-aircraft scatter: claimed accuracy (EPU) vs integrity containment (Rc)
    scat = [dict(icao=a["icao"], epu=a["epu"], rc=a["rc"], nacp=a["nacp"],
                 nacv=a["nacv"])
            for a in ac if a["epu"] is not None and a["rc"] is not None]
    return dict(
        rec="dec14", n_ac=len(has),
        nacp={str(k): v for k, v in sorted(nacp.items(), reverse=True)},
        nacv={str(k): v for k, v in sorted(nacv.items(), reverse=True)},
        nic={str(k): v for k, v in sorted(nic.items(), reverse=True)},
        n_v2=n_v2, n_sil3=n_sil3,
        nacp_ge9=nacp_ge9, nacp_tot=nacp_tot,
        scatter=scat, aircraft=ac)


if __name__ == "__main__":
    msgs = load(BEAST)
    ac = decode(msgs)
    summ = summarize(ac)
    json.dump(summ, open(OUT, "w"), indent=1)
    print(f"{len(msgs)} CRC-ok DF17/18 msgs -> {summ['n_ac']} aircraft with integrity fields")
    print(f"  ADS-B version 2 (DO-260B): {summ['n_v2']}/{summ['n_v2']}")
    print(f"  SIL 3 (<=1e-7/hr):         {summ['n_sil3']}/{summ['n_sil3']}")
    print(f"  NACp distribution:         {summ['nacp']}")
    print(f"  NACp >= 9 (<=30 m):        {summ['nacp_ge9']}/{summ['nacp_tot']}")
    print(f"  NACv distribution:         {summ['nacv']}")
    print(f"  NIC distribution:          {summ['nic']}")
    print(f"wrote {OUT}")
