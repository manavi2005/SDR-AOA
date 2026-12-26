import { arrayLab } from "./array.js";
import { multipathLab } from "./multipath.js";
import { beamformingLab } from "./beamforming.js";
import { localizationLab } from "./localization.js";
import { observabilityLab } from "./observability.js";
import { waveformLab } from "./waveform.js";
import { weaksignalLab } from "./weaksignal.js";
import { explorerLab } from "./explorer.js";
import { discoveriesLab } from "./discoveries.js";
import { plannerLab } from "./planner.js";
import { atlasLab } from "./atlas.js";
import { metrologyLab } from "./metrology.js";
import { infoUniverseLab } from "./infouniverse.js";
import { wavePhysicsLab } from "./wavephysics.js";
import { observatoryGameLab } from "./observatory_game.js";
import { detectiveLab } from "./detective.js";
import { toursLab } from "./tours.js";
import { ambiguityLab } from "./ambiguity.js";
import { failureAtlasLab } from "./failureatlas.js";
import { traceLab } from "./trace.js";
import { cathedralLab } from "./cathedral.js";
import { antenna3dLab } from "./antenna3d.js";
import { invSkyLab } from "./invsky.js";
import { insideSignalLab } from "./insidesignal.js";
import { infoCosmosLab } from "./infocosmos.js";
import { detectiveGameLab } from "./detectivegame.js";

// `section` groups the sidebar nav. Order here is the display order.
export const LABS = [
  cathedralLab,        // PLAYGROUND — Grating-Cone Cathedral, 3D ambiguity (flagship)
  antenna3dLab,        // PLAYGROUND — Antenna Builder, immersive 3D rooftop sandbox (flagship)
  invSkyLab,           // PLAYGROUND — Invisible Sky, immersive airspace→burst (flagship)
  insideSignalLab,     // PLAYGROUND — Inside the Signal, two-channel IQ microphysics (flagship D)
  infoCosmosLab,       // PLAYGROUND — Information Cosmos, the collapse as physics (flagship E)
  detectiveGameLab,    // PLAYGROUND — RF Detective: diagnose the instrument (flagship F)
  explorerLab,         // OBSERVE — the immersive RF world (flagship)
  metrologyLab,        // INSTRUMENT — receiver metrology (flagship)
  infoUniverseLab,     // INSTRUMENT — information universe (flagship)
  arrayLab,            // DESIGN — build your own interferometer (flagship)
  beamformingLab,      // DESIGN
  multipathLab,        // DESIGN — multipath (flagship)
  wavePhysicsLab,      // DESIGN — wave physics playground
  observatoryGameLab,  // DESIGN — design an observatory (game)
  ambiguityLab,        // ANALYZE — dynamic 12λ ambiguity branches (PhasorLab E01 core)
  localizationLab,     // ANALYZE
  observabilityLab,    // ANALYZE
  waveformLab,         // ANALYZE
  weaksignalLab,       // ANALYZE
  plannerLab,          // ANALYZE
  discoveriesLab,      // LEARN — verified findings, explorable
  atlasLab,            // LEARN — research atlas (timeline + findings)
  failureAtlasLab,     // LEARN — Failure Atlas: the real negatives, first-class
  traceLab,            // LEARN — Measurement→Physics trace (live claim registry)
  detectiveLab,        // LEARN — RF detective challenge
  toursLab,            // LEARN — guided tours
];
