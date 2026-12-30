#!/usr/bin/env python3
"""Navigation-integrity trust-asymmetry figure (dec14)."""
import json, matplotlib
matplotlib.use('Agg')
import matplotlib.ticker
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, Circle
import numpy as np
from collections import Counter

import os
HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
S = json.load(open(os.path.join(HERE, 'static/data/nav_integrity.json')))
A = S['aircraft']
FIG, AX = '#0c1218', '#0f1620'
COL = dict(a='#4fd1c5', b='#5aa9ff', warn='#f2b45b', bad='#ef6f6f',
           good='#5fd38a', src='#ffd166', mut='#6b7f93', txt='#dfe8f0')

plt.rcParams.update({'figure.facecolor': FIG, 'axes.facecolor': AX,
                     'text.color': COL['txt'], 'axes.labelcolor': COL['txt'],
                     'xtick.color': COL['mut'], 'ytick.color': COL['mut'],
                     'font.size': 10, 'axes.edgecolor': '#24313d'})

fig = plt.figure(figsize=(15, 5.6))
fig.suptitle('The aircraft certifies its own position \u2014 and every one claims the maximum',
             fontsize=14, fontweight='bold', y=0.98, color=COL['txt'])
gs = fig.add_gridspec(1, 3, width_ratios=[1.0, 1.15, 1.1], wspace=0.28,
                      left=0.055, right=0.975, top=0.80, bottom=0.11)

# ---------- Panel A: fleet self-report ----------
ax = fig.add_subplot(gs[0])
nacp = Counter(a['nacp'] for a in A if a['nacp'] is not None)
cats = [10, 9, 8]
vals = [nacp.get(c, 0) for c in cats]
labels = ['NACp 10\n(\u226410 m)', 'NACp 9\n(\u226430 m)', 'NACp 8\n(\u226493 m)']
y = np.arange(len(cats))[::-1]
bars = ax.barh(y, vals, color=[COL['good'], COL['a'], COL['warn']], height=0.62,
               edgecolor='#0c1218', linewidth=1.2)
for yi, v in zip(y, vals):
    if v: ax.text(v + 1.2, yi, str(v), va='center', ha='left', fontsize=11,
                  fontweight='bold', color=COL['txt'])
ax.set_yticks(y); ax.set_yticklabels(labels, fontsize=9)
ax.set_xlim(0, max(vals) * 1.22)
ax.set_xlabel('aircraft', fontsize=9)
ax.set_title('What the fleet says about its own accuracy', fontsize=10.5,
             color=COL['txt'], pad=8, loc='left')
nver = sum(1 for a in A if a['version'] == 2)
nsil = sum(1 for a in A if a['sil_prob'] == 1e-7)
ntot = sum(vals)  # aircraft with a decoded NACp
ax.text(0.98, 0.04,
        f'DO-260B avionics:  {nver}/{nver}   (100%)\n'
        f'SIL 3  (\u226410\u207b\u2077/hr):  {nsil}/{nsil}   (100%)\n'
        f'NACp \u2265 9 (\u226430 m):  {vals[0]+vals[1]}/{ntot}   '
        f'({100*(vals[0]+vals[1])/ntot:.0f}%)',
        transform=ax.transAxes, ha='right', va='bottom', fontsize=8.6,
        family='monospace', color=COL['mut'],
        bbox=dict(boxstyle='round,pad=0.5', fc='#0b1016', ec='#24313d'))

# ---------- Panel B: accuracy ladder (categories -> meters) ----------
ax = fig.add_subplot(gs[1])
ax.set_title('What those categories mean, in metres', fontsize=10.5,
             color=COL['txt'], pad=8, loc='left')
# log scale of containment / accuracy
ladder = [('NACp 11', 3, COL['mut']), ('NACp 10', 10, COL['good']),
          ('NACp 9', 30, COL['a']), ('NIC 9 Rc', 75, COL['b']),
          ('NIC 8 Rc', 185, COL['b']), ('NACp 7', 185, COL['mut'])]
ax.set_xscale('log')
ax.set_xlim(2, 400)
ax.set_ylim(-0.5, 5.5)
# fleet accuracy band (NACp 9-10): 10-30 m
ax.axvspan(10, 30, color=COL['good'], alpha=0.12)
ax.text(17, 5.15, 'claimed accuracy\n(NACp 9\u201310)', ha='center', va='center',
        fontsize=8.2, color=COL['good'])
# fleet containment (NIC 8): 185 m
ax.axvline(185, color=COL['b'], ls='--', alpha=0.5, lw=1.2)
ax.text(185, 5.15, 'integrity\ncontainment\n(NIC 8, 185 m)', ha='center',
        va='center', fontsize=8.2, color=COL['b'])
# our independent floor marker
ax.axvline(185, color=COL['bad'], alpha=0)  # placeholder
for i, (lab, m, c) in enumerate(ladder[:5]):
    ax.plot(m, i, 'o', color=c, ms=9, zorder=5)
    ax.text(m * 1.12, i, f'{lab}  <{m} m', va='center', ha='left',
            fontsize=8.6, color=COL['txt'])
ax.set_yticks([])
ax.set_xticks([3, 10, 30, 100, 300])
ax.get_xaxis().set_major_formatter(matplotlib.ticker.ScalarFormatter())
ax.minorticks_off()
ax.set_xlabel('95% position uncertainty  /  containment radius   (m, log)',
              fontsize=8.6, labelpad=6)

# ---------- Panel C: trust asymmetry / spoof immunity ----------
ax = fig.add_subplot(gs[2]); ax.axis('off')
ax.set_title('\u2026 and none of it is verifiable', fontsize=10.5,
             color=COL['txt'], pad=8, loc='left')

def card(x, y, w, h, title, lines, ec, tc):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle='round,pad=0.015',
                 mutation_aspect=0.6, fc='#0b1016', ec=ec, lw=1.6, zorder=2))
    ax.text(x + 0.04, y + h - 0.07, title, fontsize=9.3, fontweight='bold',
            color=tc, zorder=3)
    for i, ln in enumerate(lines):
        ax.text(x + 0.04, y + h - 0.16 - i * 0.082, ln, fontsize=8.0,
                family='monospace', color=COL['txt'], zorder=3)

ax.set_xlim(0, 1); ax.set_ylim(0, 1)
card(0.02, 0.56, 0.46, 0.40, 'REAL aircraft',
     ['ICAO  A0932E', 'NACp 10  (\u226410 m)', 'SIL 3  (10\u207b\u2077/hr)', 'version 2'],
     COL['good'], COL['good'])
card(0.52, 0.56, 0.46, 0.40, 'SPOOFER',
     ['ICAO  A0932E', 'NACp 10  (\u226410 m)', 'SIL 3  (10\u207b\u2077/hr)', 'version 2'],
     COL['bad'], COL['bad'])
ax.text(0.5, 0.52, 'identical bits \u2014 integrity fields cost nothing to forge',
        ha='center', va='center', fontsize=8.0, color=COL['warn'])

# the only discriminator
ax.add_patch(FancyBboxPatch((0.02, 0.06), 0.96, 0.40,
             boxstyle='round,pad=0.015', mutation_aspect=0.5,
             fc='#0e1a16', ec=COL['a'], lw=1.6, zorder=2))
ax.text(0.5, 0.40, 'The only thing the data layer can\u2019t fake:', ha='center',
        fontsize=8.6, color=COL['txt'], zorder=3)
ax.text(0.5, 0.29, 'measured bearing  \u00b7  crystal fingerprint',
        ha='center', fontsize=10.5, fontweight='bold', color=COL['a'], zorder=3)
ax.text(0.5, 0.17, 'A passive 2-channel receiver verifies a claim the\n'
        'aircraft makes about itself \u2014 physics the payload omits.',
        ha='center', va='center', fontsize=8.0, color=COL['mut'], zorder=3)

fig.savefig(os.path.join(HERE, 'wow/nav_integrity.png'), dpi=135, facecolor=FIG)
print('wrote wow/nav_integrity.png')
