"""
Independent from-scratch implementation for blind receiver self-localization
via a coherent 2-channel 1090 MHz interferometer.

Nothing here reads the user's scripts. Only the shared features.json data file.
All geometry (az/el) is recomputed from a CANDIDATE receiver, never taken from
the data file's az/el fields (which would leak the surveyed receiver).
"""
import json, math
import numpy as np

C = 299792458.0
F = 1090e6
LAM = C / F                 # ~0.27504 m
D_BASE = 3.30               # baseline (m)
K = 2.0 * math.pi * D_BASE / LAM   # ~75.4 rad
FT2M = 0.3048

TRUTH_LAT = 41.88279
TRUTH_LON = -87.64671
TRUTH_ALT = 276.0           # m MSL

# WGS84
A = 6378137.0
E2 = 6.69437999014e-3

import os
DATA_PATH = os.environ.get('FEATURES_JSON', os.path.join(os.path.dirname(os.path.abspath(__file__)), 'features.json'))


def load(session, coh_min=0.5, cap_per_ic=None, seed=0):
    D = json.load(open(DATA_PATH))
    rows = [r for r in D if r['rec'] == session and r.get('coh', 0) >= coh_min
            and r.get('dphi') is not None and r.get('lat') is not None]
    if cap_per_ic is not None:
        rng = np.random.default_rng(seed)
        by = {}
        for i, r in enumerate(rows):
            by.setdefault(r['ic'], []).append(i)
        keep = []
        for ic, idxs in by.items():
            if len(idxs) > cap_per_ic:
                keep.extend(rng.choice(idxs, cap_per_ic, replace=False).tolist())
            else:
                keep.extend(idxs)
        keep.sort()
        rows = [rows[i] for i in keep]
    lat = np.array([r['lat'] for r in rows], float)
    lon = np.array([r['lon'] for r in rows], float)
    alt = np.array([r['alt'] for r in rows], float) * FT2M
    dphi = np.array([r['dphi'] for r in rows], float)
    coh = np.array([r['coh'] for r in rows], float)
    ic = np.array([r['ic'] for r in rows])
    return dict(lat=lat, lon=lon, alt=alt, dphi=dphi, coh=coh, ic=ic, n=len(rows))


def geodetic_to_ecef(lat_deg, lon_deg, alt_m):
    lat = np.radians(lat_deg); lon = np.radians(lon_deg)
    sl = np.sin(lat); cl = np.cos(lat)
    N = A / np.sqrt(1.0 - E2 * sl * sl)
    x = (N + alt_m) * cl * np.cos(lon)
    y = (N + alt_m) * cl * np.sin(lon)
    z = (N * (1.0 - E2) + alt_m) * sl
    return x, y, z


def az_el_from(rx_lat, rx_lon, rx_alt, ac_lat, ac_lon, ac_alt):
    """Azimuth (rad, from North, clockwise) and elevation (rad) of aircraft
    as seen from the receiver.  Vectorized over aircraft."""
    xr, yr, zr = geodetic_to_ecef(rx_lat, rx_lon, rx_alt)
    xa, ya, za = geodetic_to_ecef(ac_lat, ac_lon, ac_alt)
    dx = xa - xr; dy = ya - yr; dz = za - zr
    latr = math.radians(rx_lat); lonr = math.radians(rx_lon)
    sla = math.sin(latr); cla = math.cos(latr)
    slo = math.sin(lonr); clo = math.cos(lonr)
    E = -slo * dx + clo * dy
    Nn = -sla * clo * dx - sla * slo * dy + cla * dz
    U = cla * clo * dx + cla * slo * dy + sla * dz
    az = np.arctan2(E, Nn)
    el = np.arctan2(U, np.hypot(E, Nn))
    return az, el


def haversine_m(lat1, lon1, lat2, lon2):
    R = 6371000.0
    p1 = math.radians(lat1); p2 = math.radians(lat2)
    dp = math.radians(lat2 - lat1); dl = math.radians(lon2 - lon1)
    a = math.sin(dp/2)**2 + math.cos(p1)*math.cos(p2)*math.sin(dl/2)**2
    return 2*R*math.asin(math.sqrt(a))


# ----- objective -----
def resultant_over_psi(dphi, w, g_base_over_psi):
    """Given per-record measured phase dphi, weights w, and a precomputed
    array g[psi, i] = K cos(el) cos(az - psi), return (best_resultant, psi_idx,
    offset_at_best).  Offset absorbed as resultant phase."""
    # z[psi] = sum_i w_i exp(i (dphi_i - g[psi,i]))
    phase = dphi[None, :] - g_base_over_psi        # (P, N)
    z = (w[None, :] * np.exp(1j * phase)).sum(axis=1)   # (P,)
    r = np.abs(z) / w.sum()
    k = int(np.argmax(r))
    return r[k], k, np.angle(z[k])


def build_g(az, el, psi_grid):
    """g[p, i] = K cos(el_i) cos(az_i - psi_p).  (P, N)."""
    ce = np.cos(el)
    return K * ce[None, :] * np.cos(az[None, :] - psi_grid[:, None])


# ----- nuisance (semiparametric directional model) -----
AZ_BIN = math.radians(15.0)
EL_BIN = math.radians(2.0)

def cell_ids(az, el):
    """Map (az,el) to integer cell index. az in [0,2pi), el in rad."""
    a = np.mod(az, 2*math.pi)
    ai = np.floor(a / AZ_BIN).astype(np.int64)
    ei = np.floor(el / EL_BIN).astype(np.int64)
    return ai * 100000 + ei            # unique combined id


def learn_nuisance(az, el, resid, w):
    """Circular-weighted-mean residual per (az,el) cell.
    Returns dict cell_id -> mean angle."""
    cid = cell_ids(az, el)
    table = {}
    acc = {}
    for c, rsd, wi in zip(cid, resid, w):
        if c not in acc:
            acc[c] = 0j
        acc[c] += wi * np.exp(1j * rsd)
    for c, z in acc.items():
        table[c] = np.angle(z)
    return table


def apply_nuisance(az, el, table):
    cid = cell_ids(az, el)
    out = np.zeros(len(cid))
    for i, c in enumerate(cid):
        out[i] = table.get(c, 0.0)      # unseen cell -> 0 correction
    return out
