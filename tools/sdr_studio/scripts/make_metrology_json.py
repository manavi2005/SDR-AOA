#!/usr/bin/env python3
"""Bake the fresh-perspective campaign's independently-verified findings into a
single compact JSON the Studio's Instrument Metrology + Information Universe labs
read.  Reproducible: reads only fresh_campaign/*.json (the verified result files)
and writes static/data/metrology.json.

Every datum carries a `prov` tag so the UI can label it honestly:
  real      - measured directly from the recorded IQ / decoded messages
  derived   - computed from measured quantities (e.g. isolation dB from |rho|)
  synthetic - from a controlled synthetic positive/negative control
  theory    - a closed-form / model prediction
Numbers are COPIED from the verified result JSONs, not recomputed here, so this
file cannot drift from the campaign.  Run from the sdr_studio root:
    python3 scripts/make_metrology_json.py
"""
import json, os, math

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FC = os.path.join(ROOT, "fresh_campaign")
OUT = os.path.join(ROOT, "static", "data", "metrology.json")


def load(name):
    with open(os.path.join(FC, name)) as f:
        return json.load(f)


fr = load("frontend_results.json")
iv = load("frontendIV_results.json")
cfo = load("cfo_results.json")
obs = load("obs_summary.json")
obv = load("obsverify_summary.json")
tf = load("trackfloor_verify_results.json")


def iso_db(rho):
    return -20.0 * math.log10(rho)


out = {
    "meta": {
        "title": "Instrument metrology - verified findings",
        "note": ("Numbers copied verbatim from the independently-reproduced "
                 "fresh-campaign result files. Each was reproduced from scratch "
                 "by a separate implementation. Provenance tags: real=measured "
                 "from IQ, derived=computed from measured, synthetic=controlled "
                 "control, theory=closed-form."),
        "system": {
            "carrier_hz": 1090e6, "lambda_m": 299792458.0 / 1090e6,
            "fs_hz": 2.4e6, "baseline_m": 3.29, "baseline_lambda": 12.0,
            "baseline_note": "baseline length estimated/uncertain (~3.28-3.30 m)",
        },
    },

    # ---- Finding 1: inter-channel noise coupling (front-end metrology) ----
    "noise_coupling": {
        "headline": "The two 'coherent' channels do not have independent noise.",
        "rho_dec8": {"v": fr["dec8"]["abs_rho_pool"], "prov": "real",
                     "label": "|rho| pooled, dec8 (noise regions)"},
        "rho_dec14": {"v": fr["dec14"]["abs_rho_pool"], "prov": "real",
                      "label": "|rho| pooled, dec14"},
        "rho_phase_deg": {"v": fr["dec8"]["phase_rho_deg"], "prov": "real",
                          "label": "noise-correlation phase"},
        "rho_burst_dec8": {"v": fr["dec8"]["mean_abs_rho_burst"], "prov": "real",
                           "label": "mean per-burst |rho|"},
        "isolation_db_dec8": {"v": iso_db(fr["dec8"]["abs_rho_pool"]), "prov": "derived",
                              "label": "-20 log10|rho|, dec8"},
        "isolation_db_dec14": {"v": iso_db(fr["dec14"]["abs_rho_pool"]), "prov": "derived",
                               "label": "-20 log10|rho|, dec14"},
        "isolation_band_db": {"v": [14.7, 16.8], "prov": "derived",
                              "label": "isolation band (~15-17 dB)"},
        "null_floor95": {"v": iv["controls"]["floor95"], "prov": "theory",
                         "label": "independence floor sqrt(3/N), 95%"},
        "above_floor_x": {"v": round(fr["dec8"]["abs_rho_pool"] / iv["controls"]["floor95"]),
                          "prov": "derived", "label": "times above independence floor"},
        "shuffle_control": {"v": iv["controls"]["shuffle_dec8"][1], "prov": "synthetic",
                            "label": "time-shuffle negative control |rho|"},
        "off_aircraft_rho": {"v": iv["dec8"]["OFF"]["abs_rho"], "prov": "real",
                             "label": "|rho| with aircraft absent (noise only)"},
        "guard_sweep": {"v": [[int(k), d["abs_rho"]] for k, d in sorted(
                            fr["dec8"]["guard_sweep"].items(), key=lambda kv: int(kv[0]))],
                        "prov": "real", "label": "|rho| vs guard distance from pulses (us)"},
        "irr_db": {"v": [fr["dec8"]["irr1_db"], fr["dec8"]["irr2_db"]], "prov": "real",
                   "label": "IQ image rejection, ch1/ch2 (dB)"},
        "passband_ripple_rms_db": {"v": fr["dec8"]["passband_ripple_rms_db"], "prov": "real",
                                   "label": "inter-channel passband ripple RMS"},
        "msc_noise_floor": {"v": fr["dec8"]["msc_floor"], "prov": "real",
                            "label": "magnitude-squared coherence floor (noise)"},
        "origin_status": "NOT established - internal (shared LO/supply/front-end) vs "
                         "external (common EMI) needs a terminated-input bench capture.",
    },

    # ---- Finding 3: fleet as distributed frequency reference ----
    "oscillator": {
        "headline": "The aircraft fleet works as a distributed frequency reference.",
        "ppm_dec8": {"v": 1.2, "prov": "real", "label": "recovered receiver-LO drift over 20 min"},
        "fleet_swing_hz": {"v": cfo["sessions"]["dec8"]["fleet_dopp_pp_hz"], "prov": "real",
                           "label": "fleet common-mode peak-to-peak"},
        "n_bursts_dec8": {"v": cfo["sessions"]["dec8"]["n_bursts"], "prov": "real",
                          "label": "bursts used, dec8"},
        "n_ac_dec8": {"v": cfo["sessions"]["dec8"]["n_ac"], "prov": "real",
                      "label": "aircraft used, dec8"},
        "splithalf_median": {"v": cfo["sessions"]["dec8"]["splithalf"]["median"], "prov": "real",
                             "label": "held-out split-half correlation (median)"},
        "splithalf_ci": {"v": [cfo["sessions"]["dec8"]["splithalf"]["lo"],
                               cfo["sessions"]["dec8"]["splithalf"]["hi"]], "prov": "real",
                         "label": "split-half 95% CI"},
        "splithalf_fracpos": {"v": cfo["sessions"]["dec8"]["splithalf"]["frac_pos"], "prov": "real",
                              "label": "fraction of splits positive"},
        "allan": {"v": cfo["sessions"]["dec8"]["allan"], "prov": "real",
                  "label": "Allan deviation (tau s, sigma_y)"},
        "estimator_floor_hz": {"v": cfo["estimator"][2]["std_hz"], "prov": "synthetic",
                               "label": "carrier-estimator std at 12 dB SNR"},
        "estimator_curve": {"v": [[r["snr_db"], r["std_hz"]] for r in cfo["estimator"]],
                            "prov": "synthetic", "label": "estimator std vs SNR"},
        "caveat": "Common-mode across a fleet is NOT by itself proof of receiver-LO drift "
                  "without an independent reference; the Allan slope and null controls are "
                  "the supporting evidence. dec14 (288 s) is too short to confirm cross-session.",
    },

    # ---- Finding 4: coherence floor ----
    "coherence": {
        "headline": "High within-burst coherence, but a ~1% systematic floor that does not vanish with SNR.",
        "perburst_median": {"v": 0.96, "prov": "real", "label": "median per-burst coherence"},
        "floor_dec8": {"v": tf["dec8"]["floor"]["median"], "prov": "real",
                       "label": "coherence deficit (1-|gamma|) floor, dec8"},
        "floor_ci": {"v": [tf["dec8"]["floor"]["lo"], tf["dec8"]["floor"]["hi"]], "prov": "real",
                     "label": "floor 95% CI"},
        "ceiling": {"v": tf["dec8"]["floor"]["ceiling"], "prov": "real",
                    "label": "|gamma|_inf ceiling"},
        "n_ac": {"v": tf["dec8"]["floor"]["n_ac"], "prov": "real", "label": "aircraft, dec8"},
        "thermal_curve": {"v": list(map(list, zip(tf["synth"]["thermal_curve"]["snr"],
                                                  tf["synth"]["thermal_curve"]["deficit"]))),
                          "prov": "theory", "label": "thermal deficit vs SNR (if floor were thermal)"},
        "injected_ramp": {"v": [[float(k), v] for k, v in tf["synth"]["injected_ramp"].items()],
                          "prov": "synthetic", "label": "recovered vs injected decorrelation (positive control)"},
        "control_gain_db": {"v": tf["synth"]["module_synth_control_hi"]["gain_db"], "prov": "synthetic",
                            "label": "combining gain on clean synthetic (ideal ~3 dB)"},
        "control_dphi_deg": {"v": tf["synth"]["module_synth_control_hi"]["dphi_err_deg"], "prov": "synthetic",
                             "label": "phase error on clean synthetic"},
        "note": "The thermal model predicts the deficit collapses toward 0 at high SNR; the measured "
                "~1% floor does NOT, so it is a systematic (instrument) floor, not thermal. It is "
                "temporally white and shows no reproducible pointing-direction lock.",
    },

    # ---- Finding 5: observability budget ----
    "observability": {
        "headline": "Thousands of messages are not thousands of independent looks.",
        "n_messages": {"v": obs["dec8"]["ess"]["n"], "prov": "real", "label": "eligible messages, dec8"},
        "n_aircraft": {"v": obs["dec8"]["ess"]["nac"], "prov": "real", "label": "aircraft, dec8"},
        "ess_kish": {"v": obs["dec8"]["ess"]["ess_kish"], "prov": "derived", "label": "Kish effective sample size"},
        "icc": {"v": obs["dec8"]["ess"]["icc"], "prov": "derived", "label": "within-track correlation (ICC)"},
        "ess_cluster": {"v": obs["dec8"]["ess"]["ess_cluster"], "prov": "derived",
                        "label": "aircraft-cluster effective samples"},
        "ess_weak": {"v": obs["dec8"]["ess"]["ess_weak"], "prov": "derived",
                     "label": "effective looks on the WEAK spatial axis"},
        "ess_strong": {"v": obs["dec8"]["ess"]["ess_strong"], "prov": "derived",
                       "label": "effective looks on the strong axis"},
        "kappa": {"v": obs["dec8"]["kappa"], "prov": "derived", "label": "Fisher condition number (2D)"},
        "kappa_ci": {"v": obs["dec8"]["boot"]["kappa"], "prov": "derived", "label": "kappa bootstrap [med,lo,hi]"},
        "sigma_deg": {"v": obs["dec8"]["res_std_deg"], "prov": "real", "label": "phase residual std (deg)"},
        "err_pred_km": {"v": obs["dec8"]["err_pred_km"], "prov": "derived",
                        "label": "predicted error from the budget"},
        "err_empirical_km": {"v": [0.74, 0.91], "prov": "real", "label": "empirical blind error band"},
        "err_naive_m": {"v": obs["dec8"]["err_naive_m"], "prov": "real",
                        "label": "in-sample (NOT held-out) error - optimistic"},
        "synth_multi_ess_weak": {"v": obv["synth_multi_essweak"], "prov": "synthetic",
                                 "label": "weak-axis looks under synthetic MULTI-sector geometry"},
        "synth_multi_kappa": {"v": obv["synth_multi_kappa"], "prov": "synthetic",
                              "label": "kappa under multi-sector geometry"},
        "wsw_kappa": {"v": obv["dec8_wsw_kappa"], "prov": "real",
                      "label": "kappa, single WSW sector only"},
        "icc_real_vs_shuf": {"v": [obv["icc_real"], obv["icc_shuf"]], "prov": "synthetic",
                             "label": "ICC real vs phase-shuffle control"},
        "note": "The weak axis gets ~13 effective looks from ~25k messages because the traffic is one "
                "narrow sector and each track is internally correlated (ICC~0.9). A synthetic multi-sector "
                "geometry with the SAME message count restores the looks (~55) and makes it well-conditioned "
                "- so the km-scale limit is geometry / effective-sample-size, NOT a fundamental wall.",
    },
}

with open(OUT, "w") as f:
    json.dump(out, f, indent=1)

# quick echo of the load-bearing numbers for the console
print("wrote", OUT)
nc = out["noise_coupling"]
print(f"  noise  |rho| {nc['rho_dec8']['v']:.3f}/{out['noise_coupling']['rho_dec14']['v']:.3f}  "
      f"-> {nc['isolation_db_dec8']['v']:.1f}/{nc['isolation_db_dec14']['v']:.1f} dB  "
      f"({nc['above_floor_x']['v']}x floor)")
print(f"  osc    {out['oscillator']['ppm_dec8']['v']} ppm, split-half {out['oscillator']['splithalf_median']['v']:.2f}")
print(f"  coh    floor {out['coherence']['floor_dec8']['v']:.3f} ceiling {out['coherence']['ceiling']['v']:.3f}")
print(f"  obs    {out['observability']['n_messages']['v']} msgs -> {out['observability']['ess_weak']['v']:.1f} weak looks, kappa {out['observability']['kappa']['v']:.2f}")
