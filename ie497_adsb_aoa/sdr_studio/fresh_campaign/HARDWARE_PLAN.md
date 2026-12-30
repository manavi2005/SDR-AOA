# Prioritized hardware / data-collection experiment plan

Ranked by **information gained per unit cost/time/complexity**, each tied to a specific campaign finding it
would resolve. None of these are assumed necessary — they are the controlled experiments that would turn
the current empirical results into mechanism-level conclusions.

| # | Experiment | Resolves | Cost | Why it's decisive |
|---|------------|----------|------|-------------------|
| 1 | **Terminated-input (50 Ω) capture** on both channels, no antenna | Result 1 (noise coupling): internal common-mode vs external broadband | **Very low** (minutes, two 50 Ω loads) | With no antenna signal, any residual inter-channel noise correlation is **purely internal** (shared LO/supply/ground). Directly converts the "~15–18 dB isolation, origin ambiguous" result into a certified internal-coupling number. |
| 2 | **Common-source injection**: split one generator/noise source into both inputs via a known splitter | Result 1 + the ~90° phase floor partition (discovery H1) | **Low** (splitter + generator) | Measures the true inter-channel transfer function and isolation against a known common input; partitions the per-burst phase floor into instrument (seen here) vs propagation (absent here). |
| 3 | **Second recording with angular diversity** — reorient the array toward a different traffic sector, OR record a site that sees two opposed corridors | Result 5 (ESS collapse), Result 4c (directional multipath), Result 3 (CFO cross-session) | **Moderate** (one session) | The single biggest scientific lever. The observability budget proves a second sector restores effective looks (16→55) and κ→1.4; it also powers the elevation/azimuth-locking test that collinearity currently kills, and gives a second long session to confirm the LO-drift result. |
| 4 | **Longer recording (≥20–40 min)**, same geometry | Result 3 (fleet frequency reference) | **Low** (just record longer) | dec14 (288 s) was too short to confirm the LO-drift cross-session; a long session confirms the Allan σ∝τ trend at larger τ and makes Result 3 cross-session-reproduced. |
| 5 | **Antenna + cable swap** between the two channels | Result 2 (which channel owns the IQ-image asymmetry: ch2 IRR 59↔68 dB varies, ch1 rock-stable) | **Low** | If the asymmetry follows the hardware when swapped, it is front-end; if it stays with the channel index, it is downstream. |
| 6 | **Add a SECOND, SHORT or ORTHOGONAL baseline** (3rd coherent channel at ≪12λ) — NOT merely a wider aperture | Absolute-phase ambiguity (unresolved) + Result 5 | **Moderate–high** (a genuinely coherent 3rd channel) | A short/orthogonal baseline coarsely unwraps the 12λ ambiguity (its lobe spacing is wide), which a *longer* baseline alone **worsens**. This is the aperture-synthesis point: diversity of baseline length beats raw length. (Note the RX3 we have is independently clocked and did not align — a *coherent* 3rd channel is required.) |
| 7 | **Amplitude sweep** (calibrated step attenuator on one channel) | Result 4 (the confounded close-range/high-amplitude floor term) | **Low** | Deconfounds amplitude from range/geometry for the residual floor term that current single-sector data cannot separate. |

**Headline recommendation:** #1 and #2 are near-free and decisive for the most novel finding (noise
coupling); do them first. #3 (angular diversity) is the highest-value *science* investment — it is the one
change that the observability budget predicts would move blind localization from km toward the hundred-metre
regime **by geometry alone**, and it simultaneously unlocks the multipath and CFO cross-session tests.
Prefer **baseline-length diversity (a short/orthogonal 3rd coherent channel)** over a wider two-element
aperture, which would worsen the ambiguity it is meant to fix.
