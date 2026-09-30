# Acoustic localization and 3D tracking of nocturnal flight calls: expanded review

**Revision, 18 September 2026.** Aircraft-derived aperture claims in §§3.2, 4.3 and 7.2
were corrected after checking source-size confounding and controlled propagation studies.
See [the evidence reassessment](#review=04-turbulence-and-aperture-reassessment.md).

**Scope.** Localization and tracking of flying birds, principally nocturnal migrants
producing flight calls (NFCs), with ground-based microphone arrays; together with the
signal-processing, error-theory, hardware and synchronization literature, and adjacent
fields (aeroacoustics, counter-UAS, infrasound, distributed acoustic sensing, marine-mammal
and bat tracking) whose methods transfer.

**Structure.** Each section of the initial review (document `00`) is restated briefly and
then extended with verification against the primary sources, commentary, first-order
quantitative analysis, and open questions. Citation chips link to library entries; each
entry holds the abstract, key findings, access status and a verification record.

**Confidence vocabulary.** *Verified* — checked against full text held in the library.
*Reported* — taken from an abstract, landing page or citing work only. *Estimated* —
first-order calculation in this document, assumptions stated in Methods.

---

## 0. Summary of corrections to the initial review

Verification against the primary sources changes several load-bearing claims. The most
consequential is that **no published study has validated 3D position accuracy against
independent ground truth for a source above ~90 m**, i.e. within the altitude band where
most nocturnal migration occurs.

| # | Initial claim | Finding | Status |
|---|---|---|---|
| 1 | Pole array validated with a kite; 9.6 m mean error | Helium balloon-kite; calls detectable only to ~90 m AGL (occasionally ~130 m); towers 9.14 m, not 10 m; no wild birds localized [[stepanian-2016-nfc-3d]] | Verified |
| 2 | 2.70 ± 0.48 m accuracy "for actual passing migrants" | Figure is Sound Finder's internal error estimate, not ground-truthed; ± are standard errors; migrants flew low (species means 2.7–34.5 m); speaker validation used one fixed point at 10.5 m [[gayk-2020-warbler-3d]] | Verified |
| 3 | 25 m square, 7.1 m poles attributed to the 2023 flock paper | Geometry originates in the 2020 paper (microphones at 7 m and 1 m) [[gayk-2020-warbler-3d]]; 2023 flock altitudes mean 10.3 m, range 1.1–107.8 m [[gayk-2023-flock-structure]] | Verified |
| 4 | Jack Snipe: descent 141→64 m at 77 km/h, peaks ~92 km/h | Means over 3 tracked flights of 33 displays; 92 km/h is a maximum start speed; no ground truth; microphone positions from handheld GPS (±5 m) [[dutilleux-2023-jack-snipe]] | Verified |
| 5 | Latham's Snipe from a single 16-channel array; ≤5° az / ≤15° el to 35 m | Study also triangulated in 2D from two 8-channel arrays 66.7 m apart; angular accuracy figures belong to [[suzuki-2023-azimuth-elevation]] (loudspeaker at 6.55 m, 16 kHz sampling), not [[matsubayashi-2023-lathams-snipe]] | Verified |
| 6 | "Chronister et al. 2026" GPS-AudioMoth pipeline | First author Freeland-Haynes (Chronister 4th of 9), *Commun Biol* 9:975; 99 % within 5 m, mean 1.14 m, **but only 34 % of call windows localized**; ground-level speakers, height not tested [[freeland-haynes-2026-gps-audiomoth-localization]] | Verified |
| 7 | 64-mic MEMS array deployed sparsely around water to track trawling bats; publishes firmware; GPS-free design implied | Water-body deployment is a proposed design only; field demo was 10 × 10-mic arrays on a roof localizing songbird DOA; synchronization by cabled pseudo-random sequence; Zenodo holds processed data and plotting scripts, no firmware [[verreycken-2021-batloc]], [[verreycken-2021-batloc-zenodo]] | Verified |
| 8 | GPS-disciplined recorders ~1 ms | Applies to timestamp-based GPS clocks; AudioMoth GPS-sync post-processing claims < 1 µs alignment, bench standard deviation ±1.5 µs [[openacousticdevices-2025-gps-sync]] | Verified |
| 9 | Unattributed drift study (0.4 s/h, chirps, 10⁻⁴ s) | Lellouch, Haupert & Sueur 2025, *Applied Acoustics* 235:110648; numbers match [[lellouch-2025-tdoa-soundscape]] | Reported |
| 10 | Spiesberger 2001: 4 receivers for 2D | Also: **5 receivers for unambiguous 3D**; isodiachrons are from 2004, not 2001 [[spiesberger-2001-hyperbolic-receivers]], [[spiesberger-2004-isodiachrons]] | Reported |
| 11 | Ishmael least-squares: mean 0.1 km, max 0.9 km | Confirmed; omitted larger results: ±7.5 m/s sound-speed error → up to 4 km; start/end clock correction → 10–1000 km [[pascoe-2024-ishmael-errors]] | Reported |
| 12 | Horton et al. 2015 source of "200–800 m" detection range | Figure is not in that paper; it appears in [[osterhaus-2025-radar-nfc]], attributed to Evans & Mellinger 1999, Evans & Rosenberg 2000, Farnsworth et al. 2004 | Reported |
| 13 | Buchmann et al., *Ibis*, paywalled, localization workflow | *Ibis* 168(2), CC BY; AudioMoths synchronized by hand-clap, not GPS; published abstract >92 % within 2 m [[buchmann-2026-birdnet-localization]] | Verified (preprint) |
| 14 | Eisen et al. 2026: elevated SM4 and cycle-consistency pipeline | Elevated SM4 intermittent and "unreliable"; no ground truth; height estimates explicitly "qualitative" [[eisen-2026-small-array-localization]] | Verified |
| 15 | Counter-UAS paper: overhead ambiguity, ~60 m range | Single 8-mic planar array, 15 cm spacing (aliases above ~1.1 kHz); 2D localization only; 60 m is *detection* range; tests at 5–20 m altitude; internally inconsistent error figures [[ghouli-2026-drone-mems]] | Reported (full text as HTML) |
| 16 | DAS aircraft study: detection range, position and speed | Position never solved (triangulation left to future work); only turboprops at 70–120 Hz; 10 m gauge length; manual detection [[gurevich-2025-das-aircraft]] | Verified |
| 17 | SPIE DAS drone 3D localization, "kilometres of aperture" | Fibre coiled on a cylinder — a compact array; angular error < 2° only [[li-2025-das-drone-3d]] | Reported |
| 18 | Cansi 1995 PMCC for infrasound | Original is a seismic-array paper; infrasound application later [[cansi-1995-pmcc]], [[lepichon-2010-pmcc-enhancements]] | Reported |
| 19 | GSVD- and iGEVD-MUSIC "developed for drone audition" | General noise-robust methods; drone audition is one application [[nakadai-2017-hark-oss]] | Verified |
| 20 | Knapp & Carter as the source of GCC-PHAT | Paper's own proposal is the ML weighting; PHAT is one of several weightings compared [[knapp-1976-gcc]] | Reported |
| 21 | Aeroacoustic flyover literature "mostly paywalled" | NLR and TU Delft host free copies; flyover studies take trajectory from ADS-B, radar, cameras or light sensors, not acoustically [[sijtsma-2004-flyover-array]], [[merino-martinez-2016-functional-beamforming-flyover]] | Verified |

---

## 1. The direct lineage: NFC and aerial-bird localization

### 1.1 Restatement

The lineage comprises the pole-mounted six-microphone TDOA array
([[stepanian-2016-nfc-3d]]); the eight-element wireless array
([[gayk-2020-warbler-3d]]), later applied to flock structure
([[gayk-2023-flock-structure]]); the four-microphone planar array for Jack Snipe display
flights ([[dutilleux-2023-jack-snipe]]); and HARKBird compact-array DOA work on snipe
([[matsubayashi-2023-lathams-snipe]], [[suzuki-2023-azimuth-elevation]]). The wider
terrestrial array lineage — [[mennill-2006-duet-localization]],
[[mennill-2012-wireless-array]], [[collier-2010-antbird-wsn]],
[[hedley-2017-doa]], [[sumitani-2021-harkbird-multiarray]], HARKBird songbird studies
([[suzuki-2017-harkbird]], [[matsubayashi-2017-great-reed-warbler-harkbird]],
[[suzuki-2018-hark-reed-warbler]]; software [[hri-jp-2008-hark-software]]) and the
Sound Finder solver used by the 2020 NFC array ([[wilson-2014-sound-finder]], validated
in 2D only) — is reviewed in
[[blumstein-2011-array-review]] and [[rhinehart-2020-localization-review]].

### 1.2 The validated envelope

Taken together, the verified figures describe a narrow envelope:

| Study | Source height | Ground truth | Reported error |
|---|---|---|---|
| Stepanian et al. 2016 | ≤ ~90 m (rarely ~130 m) | GPS on balloon-kite | 60 % within ±5 m vertical; mean 9.6 m |
| Gayk & Mennill 2020 | 10.5 m fixed speaker; wild birds mostly < 35 m | Speaker position only | 1.5–2.0 m (speaker); 2.7 m (model estimate, wild) |
| Gayk & Mennill 2023 | mean 10.3 m, max 107.8 m | None | — |
| Dutilleux et al. 2023 | 64–141 m | None | — |
| Suzuki et al. 2023 | 6.55 m speaker | Speaker position | ≤5° az, ≤15° el to 35 m horizontal |
| Freeland-Haynes et al. 2026 | ground-level speakers | Speaker position | mean 1.14 m, 34 % recall; height untested |

No study reports position error against ground truth above ~130 m, and the only
above-50 m validation is the balloon-kite test. The accuracy literature for NFC
localization is therefore an accuracy literature for low-flying or perched sources.
Error figures for wild migrants are solver-internal estimates and should be read as
precision under the model, not accuracy.

### 1.3 Commentary

**Two measurement problems are conflated under "localization".** A compact array
measures the direction of a wavefront; a distributed array measures wavefront curvature
across a baseline comparable to the source range. The boundary is the Fraunhofer
distance 2D²/λ: for a 1.2 m aperture, about 25 m at 3 kHz and 67 m at 8 kHz
(*estimated*). A compact array observing a bird at 150–500 m is in the far field and
returns bearing only; a 20 m aperture places the same bird in the near field. The
HARKBird bearing-only results and the pole-array 3D results are consistent with this
boundary rather than with a difference in algorithmic sophistication. The
rule of thumb in the bat-tracking literature — accurate localization from one to ten
array dimensions ([[hermans-2023-bat-lidar-tracking]]) — expresses the same limit.

**Range precision from curvature degrades with the square of range.** For a source
broadside to (directly above) a planar aperture D, the path-length difference between
aperture centre and edge is approximately D²/8R. A path-length error δs therefore maps to

> δR ≈ 8 R² δs / D²

| Aperture D | Range R | δs = 1 cm (≈30 µs) | δs = 5 cm (≈150 µs) | δs = 34 cm (1 ms) |
|---|---|---|---|---|
| 20 m | 100 m | 2 m | 10 m | 68 m |
| 20 m | 200 m | 8 m | 40 m | 272 m |
| 20 m | 400 m | 32 m | 160 m | 1,090 m |
| 50 m | 200 m | 1.3 m | 6 m | 44 m |
| 100 m | 400 m | 1.3 m | 6 m | 44 m |

(*estimated*.) With a 20 m aperture the pole array's ~10 m error at ≤90 m corresponds to an
effective path-length error of a few centimetres, consistent with the table. The same
error budget at 300 m would give roughly 90 m range error. Extrapolating any lineage
accuracy figure to migration altitudes without rescaling by (R/D)² is unsupported.

**The receiver count is a hard constraint.** Unambiguous 3D hyperbolic localization
requires five receivers, not four ([[spiesberger-2001-hyperbolic-receivers]]).
Four-microphone designs — including the Jack Snipe array — rely on geometric priors
(source above ground, within a plausible volume) to exclude the mirror solution. For
overhead sources this is usually adequate, but it is an assumption that should be stated.

**Vertical baselines do not provide range for overhead sources.** Microphones at the top
and bottom of a pole form a baseline aligned with the line of sight to an overhead bird;
the TDOA approaches the full baseline length regardless of range. The vertical offset
(≈7.5 m in the pole array, 6 m in the 2020 wireless array) breaks the coplanar mirror
ambiguity and improves conditioning for low-elevation sources. Volumetric geometries
consistently outperform planar ones in bat-array simulations ([[umadi-2025-array-wah]]),
but range for overhead sources still derives from horizontal aperture.

**Bearing triangulation from several compact arrays is established, not novel.**
Multi-array HARKBird ([[sumitani-2021-harkbird-multiarray]]), the two-array Latham's Snipe
triangulation, the tetrahedral 68 mm DOA array ([[hedley-2017-doa]]; 95 % within 12°
azimuth, 9° elevation) and two-array drone localization
([[lim-2025-drone-distributed-arrays]]) all exist. Per-ray lateral error is approximately
R·δθ: 3.5 m per degree at 200 m, 7 m per degree at 400 m (*estimated*). At 10° angular
error and 300 m, per-ray errors exceed 50 m. Triangulation at NFC ranges requires angular
accuracy of 1–2°, which no bird-DOA study has yet demonstrated at range.

**Recall is as important as accuracy.** The GPS-AudioMoth pipeline localized 34 % of call
windows; the Jack Snipe study tracked 3 of 33 displays. Pipelines tuned to reject
uncertain solutions report excellent accuracy on a small fraction of events. For
population-level inference (flock structure, altitude distributions) the selection
process is a potential bias: low-SNR, high-altitude calls are precisely those rejected.

**Validation practice.** Balloon-kite GPS, fixed loudspeakers and solver-internal
estimates make up the ground truth in this lineage. A multirotor carrying a loudspeaker
and RTK-GNSS receiver provides a repeatable 3D validation target to several hundred metres.
Rotor noise overlaps the call band; the DREGON benchmark shows plain GCC-PHAT failing
8–28 % of the time on a UAV-embedded array ([[strauss-2018-dregon]]), though a ground array
with the drone at 100+ m range faces a much more favourable geometry. Tethered or
suspended speakers below the drone reduce the problem.

### 1.4 Open questions

- Position error versus range and elevation, against independent ground truth, above 100 m.
- Whether single calls provide sufficient time–bandwidth product for stable TDOA at
  300–500 m given absorption (§5).
- Track association across successive calls: thrushes and warblers call at intervals of
  seconds and move tens of metres between calls, so tracking at altitude is chiefly a
  data-association problem over sparse detections. The particle-filter tracking of
  harbour porpoise clicks ([[macaulay-2022-porpoise-3d-tracking]]), which outperformed
  click-by-click localization, is the closest methodological template.
- Individual identity within flocks. Cross-species in-flight associations detected from
  single-microphone data ([[vandoren-2025-social-associations]]) cannot distinguish
  individuals; the authors identify triangulating arrays as the missing capability.

---

## 2. Signal processing

### 2.1 Restatement

TDOA via generalized cross-correlation ([[knapp-1976-gcc]]; review in
[[chen-2006-tde-overview]]) with hyperbolic or least-squares solution
([[smith-1987-closed-form-ls]], [[chan-1994-hyperbolic-estimator]]); steered response
power ([[grinstein-2024-srp-review]], code [[grinstein-2024-xsrp-code]]; foundational
thesis [[dibiase-2000-srp-phat-thesis]]); subspace methods ([[schmidt-1986-music]]) in
HARK ([[nakadai-2010-hark]], [[nakadai-2017-hark-oss]]). Moving-source processing from
aeroacoustics ([[merino-martinez-2019-acoustic-imaging-review]]). Error theory from
Spiesberger ([[spiesberger-1990-passive-localization-tomography]],
[[spiesberger-2001-hyperbolic-receivers]], [[spiesberger-2004-isodiachrons]]) and
[[pascoe-2024-ishmael-errors]].

### 2.2 Commentary

**GCC weighting.** Knapp & Carter's contribution is the maximum-likelihood weighting;
PHAT is one of several processors compared. PHAT whitens the cross-spectrum and gives equal
weight to every bin, which amplifies out-of-band noise for short, band-limited NFCs
(roughly 2–10 kHz, tens of milliseconds). Restricting the weighting to the detected call
band, as in the frequency-selective correlation of
[[eisen-2026-small-array-localization]], or SNR-weighted (ML-type) variants, is required
rather than optional. The DREGON benchmark shows Wiener-filtered GCC-PHAT reducing failure
rates from up to 28 % to ~1 % under rotor noise ([[strauss-2018-dregon]]), a direct
demonstration of the value of noise-aware weighting.

**Cycle consistency is an established constraint.** The closure condition
τ₁₂ + τ₂₃ + τ₃₁ = 0 is standard in multi-source TDOA disambiguation and is the basis of
PMCC triplet processing in infrasound ([[cansi-1995-pmcc]],
[[lepichon-2010-pmcc-enhancements]]). Its use in the bioacoustics pipeline is a sound
transfer rather than a new method.

**SRP bridges sparse and dense apertures.** SRP-PHAT evaluates a coherent sum over all
pairs at candidate positions, using near-field curvature on a distributed array and
far-field bearing on a compact one within the same functional. Its cost is the search: a
1 km × 1 km × 600 m volume at 1 m resolution is 6 × 10⁸ points (*estimated*).
Coarse-to-fine search, stochastic region contraction, or TDOA initialisation followed by
SRP refinement reduce this to tractable figures; [[grinstein-2024-srp-review]] catalogues
these.

**Doppler versus motion across the integration window.** At 15 m/s the maximum Doppler
shift at 8 kHz is ~350 Hz (*estimated*), which matters for narrowband analysis but little
for broadband correlation of a 50 ms call. The bird moves 0.75 m during that call. Doppler
time-warping is modelled explicitly in [[umadi-2025-array-wah]], where long constant-frequency
calls suffer more than FM sweeps — the same distinction applies to long NFC buzzes versus
short chips. The one-tenth-of-sampling-rate interpolation rule for de-Dopplerization is
validated for Mach ≤ 0.81 and altitudes ≥ 30 m ([[merino-martinez-2019-acoustic-imaging-review]]);
bird speeds are far inside that regime.

**Deconvolution is absent from bioacoustic beamforming.** Beamforming maps are the source
distribution convolved with the array point-spread function; sparse arrays have high
sidelobes. Aeroacoustics applies DAMAS ([[brooks-2006-damas]]), CLEAN-SC
([[sijtsma-2007-clean-sc]]) and functional beamforming
([[merino-martinez-2016-functional-beamforming-flyover]]) to separate point sources. No NFC
study has used them. Open implementations exist in acoular
([[sarradj-2017-acoular]]).

**Solver failure modes are larger than the initial review stated.** The Ishmael results
include 4 km errors from ±7.5 m/s sound-speed uncertainty and 10–1000 km errors from
start/end clock correction ([[pascoe-2024-ishmael-errors]]). The general lesson for
aerial arrays is that linearised least squares amplifies sound-speed and clock errors
unpredictably. Minimum requirements for a credible pipeline: nonlinear solution from
multiple starts or a grid; posterior or bootstrap uncertainty; residual-based rejection;
and sound speed treated as uncertain. Marine work supplies worked examples: likelihood
surfaces combining direct and reflected arrivals with sound-speed spread folded in
([[nosal-2007-sperm-whale-3d-track]], [[nosal-2006-sperm-whale-drtd]]), propagation-model
ambiguity surfaces replacing hyperbolic fixing ([[tiemann-2004-model-based-localization]]),
and linear error propagation identifying receiver position as the dominant error
([[wahlberg-2001-array-accuracy]]).

**Tracking.** Sequential Monte Carlo acoustic tracking ([[ward-2003-particle-filter-tracking]])
and its marine application ([[macaulay-2022-porpoise-3d-tracking]]) turn a series of
uncertain single-call positions into a trajectory with velocity, and naturally accommodate
missed detections. Standardised evaluation for moving-source tracking exists in LOCATA
([[evers-2020-locata]]).

### 2.3 Open questions

- Head-to-head comparison of GCC-PHAT/TDOA, SRP-PHAT and MUSIC on NFCs at realistic SNR.
- Whether learned delay or DOA estimators trained in simulation
  ([[scheibler-2018-pyroomacoustics]]) transfer to sparse outdoor arrays.

---

## 3. Hardware and synchronization

### 3.1 Restatement

Modular 64-channel MEMS hardware ([[verreycken-2021-batloc]]); GPS-AudioMoth networks
([[freeland-haynes-2026-gps-audiomoth-localization]], [[hill-2019-audiomoth-hardwarex]],
[[hill-2018-audiomoth]], [[openacousticdevices-2025-gps-sync]]); GNSS-surveyed
GPS-synchronized recorders ([[eisen-2026-small-array-localization]]); acoustic-chirp drift
correction ([[lellouch-2025-tdoa-soundscape]]); design-space simulation
([[kaneko-2022-forest-simulation]]); practitioner discussion
([[wildlabs-2023-gps-recorder-sound-localization]],
[[wildlabs-2025-audiomoth-dev-localization]]).

### 3.2 Commentary

**Timing budget.** Combining §1.3 with the synchronization figures (broadside, D = 50 m,
R = 300 m; *estimated*):

| Timing error | Path error | δR |
|---|---|---|
| 1 ms (timestamp-based GPS clock correction) | 34 cm | ≈ 98 m |
| 100 µs (acoustic chirp correction) | 3.4 cm | ≈ 10 m |
| 20 µs (one sample at 48 kHz) | 0.7 cm | ≈ 2 m |
| 1.5 µs (AudioMoth GPS-sync bench s.d.) | 0.05 cm | < 0.2 m |

The initial review's "GPS ≈ 1 ms" conflates two mechanisms. Timestamp-only GPS
clocks in commercial recorders give millisecond-level alignment; PPS-referenced
sample-counting with post-hoc resampling gives microsecond alignment at the clock level
([[openacousticdevices-2025-gps-sync]]; the same document gives "a few milliseconds" for
standard real-time-clock correction from GPS). With PPS-referenced sync, the
synchronization term drops out of the error budget and the limits become TDOA estimation
precision (SNR, bandwidth), microphone position survey, and atmospheric propagation.

**Synchronization alternatives in the verified literature.** Cabled common-clock
acquisition (Jack Snipe; bat arrays with NI DAQ in [[hermans-2023-bat-lidar-tracking]]);
cabled pseudo-random reference sequence ([[verreycken-2021-batloc]]); periodic acoustic
reference from an earbud ([[hedley-2017-doa]] — needed because SM3 GPS sync was inadequate
for a 68 mm array); hand-clap alignment ([[buchmann-2026-birdnet-localization]]); hourly
broadcast chirps ([[lellouch-2025-tdoa-soundscape]]). For large outdoor apertures only
PPS-referenced GPS and broadcast references scale without cables.

**Clock drift is separate from offset.** Crystal tolerance of 20 ppm is 72 ms per hour
(*estimated*). Linear drift under stable conditions ([[lellouch-2025-tdoa-soundscape]])
is not guaranteed under differential solar loading; the WILDLABS example of sun-heated
drift is hypothetical and applies to the firmware mode that takes GPS fixes only at the
start and end of a recording ([[wildlabs-2025-audiomoth-dev-localization]]). Continuous
PPS logging removes the issue.

**Microphone self-noise sets the detection floor.** Low-cost digital MEMS capsules (e.g.
INMP441, used in [[ghouli-2026-drone-mems]]) have SNR near 61 dBA (equivalent input
noise ≈ 33 dBA); low-noise analogue MEMS parts reach ≈ 70 dBA SNR (EIN ≈ 24 dBA) (manufacturer
datasheet figures, *reported*). At a quiet rural site at night, ambient levels in the
2–10 kHz band can fall below the self-noise of the cheaper capsules. Coherent summation
over N capsules improves SNR by up to 10·log₁₀N dB for uncorrelated self-noise — 18 dB for
64 elements — the principal argument for dense MEMS apertures, subject to the coherence
limit below.

**Atmospheric coherence is a measurement question, not an established aperture limit.**
The aircraft study inferred a useful frequency-dependent processing radius (approximately
4000/f m) indirectly; it did not measure the coherence of an isolated compact elevated
source. Source extent affects its level estimates, and ambient turbulence was not separated
from aircraft-associated flow. Its result cannot establish a one-metre NFC aperture cap
or predict worse coherence at 300 m by multiplying propagation distance
([[sijtsma-2004-flyover-array]]). Controlled loudspeaker/tower experiments independently
demonstrate atmospheric fluctuations and spatial decorrelation on vertical/slanted paths
([[kamrath-2021-vertical-phase]], [[ostashev-2021-vertical-coherence]]; reported).
Successful waveform TDOA on 20 m baselines at heights up to about 90 m provides a more
direct NFC precedent ([[stepanian-2016-nfc-3d]]), without validating arbitrary separation
at migration altitude. Both beamforming and waveform cross-correlation can be degraded;
the relevant tests are call-duration delay precision and independently measured angular
error. See the [turbulence reassessment](#review=04-turbulence-and-aperture-reassessment.md).

**Spatial aliasing.** Alias-free beamforming requires element spacing below λ/2
(2.1 cm at 8 kHz). The 15 cm spacing of the counter-UAS array aliases above ~1.1 kHz,
below the NFC band. Filled apertures at NFC frequencies are impractical beyond a few
decimetres; practical dense arrays are sparse and irregular, and aeroacoustic arrays
concentrate elements toward the centre partly for coherence reasons
([[sijtsma-2004-flyover-array]]).

**Position survey must match timing.** A 5 cm position error equals ~150 µs timing error
(*estimated*). Receiver position uncertainty dominated location error in the sperm-whale
array analysis ([[wahlberg-2001-array-accuracy]]). Handheld GPS (±5 m, Jack Snipe) is
inadequate for sub-10 m work at range; RTK-GNSS gives 1–2 cm horizontal; acoustic
self-survey outperforms GPS survey under canopy ([[collier-2010-antbird-wsn]]).

**Environmental hardening is under-reported.** Dew, rain, wind noise on elevated capsules
and Orthoptera choruses (loud in the 4–10 kHz band during autumn migration) are not
quantified in any hardware paper for upward-facing or elevated microphones.

### 3.3 Open questions

- Field-measured synchronization of GPS-sync AudioMoth units under temperature cycling,
  and end-to-end TDOA precision on real NFCs.
- Signal coherence of NFCs versus sensor separation (1–100 m) and range (50–500 m).
- Weatherproofing of upward-facing MEMS arrays without loss of high-frequency response.

---

## 4. Adjacent fields

### 4.1 Restatement

Counter-UAS acoustics ([[ghouli-2026-drone-mems]]); aeroacoustic flyover arrays; infrasound
(PMCC); distributed acoustic sensing ([[gurevich-2025-das-aircraft]], [[li-2025-das-drone-3d]]).
Added here: marine-mammal and bat 3D tracking, atmospheric propagation.

### 4.2 Counter-UAS

The cited paper is a 2D, single-planar-array system with detection (not localization) to
60 m and tests at 5–20 m altitude; its "overhead ambiguity" is the ordinary azimuth
singularity of a planar array at zenith. It carries little information about 3D
localization of elevated sources. More useful counter-UAS references: the few-microphone
localization review [[blanchard-2020-uav-few-mics]]; the long-running Stevens acoustic
detection system [[sedunov-2019-stevens-dads]]; two-array triangulation with explicit
azimuth/elevation decoupling [[lim-2025-drone-distributed-arrays]] (field tests only at
4–6 m altitude; sound collection above 10 m reported as difficult); and the DREGON
benchmark with Vicon ground truth [[strauss-2018-dregon]]. Drones radiate far more power
than passerines, so short counter-UAS ranges are a conservative indicator for NFC work.

### 4.3 Aeroacoustic flyover arrays

Flyover arrays obtain aircraft trajectories from light sensors, cameras, radar or ADS-B and
then beamform along the known path with emission-time reconstruction
([[sijtsma-2004-flyover-array]], [[sijtsma-2010-beamforming-flyover]],
[[merino-martinez-2016-functional-beamforming-flyover]]). The NFC problem inverts this. An
iterative scheme — coarse trajectory from TDOA, then tracking beamforming along it to refine
position and to extract weaker subsequent calls — combines both. Frequency-dependent
weighting is also useful, but the aircraft-derived processing radius is not a quantitative
coherence limit for bird calls (§3.2).

### 4.4 Infrasound

PMCC originated in seismology ([[cansi-1995-pmcc]]) and was later adapted to infrasound
([[lepichon-2010-pmcc-enhancements]]). Infrasound supplies formal uncertainty analysis for
array slowness estimates ([[szuberla-2004-infrasound-uncertainty]]), network design at global
scale ([[marty-2019-ims-infrasound]]), and a case study of an elevated moving source (a
sounding rocket) where cross-winds deflected apparent azimuth by ~3° per 50 m/s of
stratospheric wind and upward refraction created shadow zones
([[blom-2017-elevated-moving-infrasound]]). The scales differ by orders of magnitude, but the
cross-wind azimuth bias mechanism applies to NFCs under a nocturnal low-level jet (§5).

### 4.5 Distributed acoustic sensing

The Curtin study detected turboprops at 70–120 Hz and estimated speed and per-channel
distance from Doppler fits; position was not solved, and the 10 m gauge length averages out
short wavelengths ([[gurevich-2025-das-aircraft]]). The SPIE drone study used fibre wound on
a cylinder — a compact array ([[li-2025-das-drone-3d]]). Neither supports DAS as a
long-aperture sensor for kilohertz sources; gauge lengths of metres are incompatible with
centimetre wavelengths. General reviews: [[xenaki-2025-das-overview]],
[[lindsey-2021-fiber-optic-seismology]]. DAS is excluded as an NFC sensor on physical grounds.

### 4.6 Marine-mammal tracking

The most mature literature for 3D localization under uncertain propagation. Relevant
elements: nested arrays — two ~1 m volumetric sub-arrays within a ~1 km five-node array,
reducing the nodes that must detect a directional click from five to two
([[gassmann-2015-beaked-whale-3d]]; see also [[gassmann-2013-killer-whale-tracking]]);
model-based localization with propagation-model ambiguity surfaces
([[tiemann-2004-model-based-localization]]); combined direct/reflected-arrival likelihoods
with sound-speed spread and receiver-position uncertainty
([[nosal-2006-sperm-whale-drtd]], [[nosal-2007-sperm-whale-3d-track]],
[[nosal-2007-pairwise-spectrogram]]); multi-source association
([[baggenstoss-2011-multiple-sperm-whales]]); particle-filter 3D tracking with calibrated
error models ([[macaulay-2022-porpoise-3d-tracking]]); error propagation
([[wahlberg-2001-array-accuracy]]); software ([[mellinger-2001-ishmael]]); and textbook
treatment ([[zimmer-2011-pam-cetaceans]]). The nested-array architecture is a direct
precedent for the hybrid design proposed in §7.

### 4.7 Bat tracking

Bat arrays provide the closest biological analogue for 3D flight reconstruction:
[[holderied-2003-bat-echolocation-range]] (source levels and detection range from 3D
positions); [[koblitz-2018-arrayvolution]] (review of field array configurations);
[[hermans-2023-bat-lidar-tracking]] (eight-microphone 2 m arrays, common-clock DAQ,
residual-based rejection of positions with >0.5 m error, maximum ranges 20–37 m, LiDAR
co-registration); [[umadi-2025-array-wah]] (open array-design simulator with Doppler and
absorption). Ranges are an order of magnitude shorter than NFC altitudes, but the practices
— overdetermined arrays for self-assessed error, explicit rejection thresholds, environmental
co-registration — transfer directly.

---

## 5. Detection front-end and the propagation limit

### 5.1 Restatement

PCEN-based detection ([[lostanlen-2019-pcen-birdvoxdetect]]) trained on BirdVox-full-night
([[lostanlen-2018-birdvox-full-night]], [[lostanlen-2017-birdvox-full-night-dataset]]);
classification ([[salamon-2016-flight-call-classification]]); OpenSoundscape localization
([[lapp-2023-opensoundscape]], [[kitzeslab-2026-opensoundscape-software]]); newer detectors
([[vandoren-2024-nighthawk]]). Detection range and atmospheric effects
([[horton-2015-nfc-atmosphere]]; range figures via [[osterhaus-2025-radar-nfc]]).

### 5.2 Commentary

**BirdVox-full-night is unsuitable for localization development.** Its sensors are
kilometres apart, single-channel and unsynchronized. No public multichannel, synchronized
NFC dataset with ground truth exists.

**Atmospheric absorption dominates at flight-call frequencies.** ISO 9613-1
([[iso-1993-atmospheric-absorption]]) coefficients at 15 °C and 80 % RH: ≈ 8 dB/km at 2 kHz,
24 dB/km at 4 kHz, 49 dB/km at 6 kHz, 84 dB/km at 8 kHz; at 10 °C and 60 % RH the 8 kHz figure
is ≈ 136 dB/km (*estimated*). Over 400 m this adds 20–34 dB at 6–8 kHz beyond 52 dB of
spherical spreading. High-frequency warbler and sparrow calls therefore have much shorter
detection and localization ranges than thrush calls, and usable bandwidth — hence TDOA
precision — shrinks with distance. Detection range should vary more with call frequency and
humidity than with array design; the humidity and temperature effects reported by
[[horton-2015-nfc-atmosphere]] are consistent with this.

**Refraction and wind on migration nights.** Heavy-migration nights often feature a surface
inversion and a nocturnal low-level jet ([[embleton-1996-outdoor-propagation]],
[[ostashev-2015-moving-media]]). Sound speed rises ~0.6 m/s per °C through an inversion, and
a 10 m/s wind is a ~3 % effective sound-speed perturbation along the path. Straight-ray
solvers with one sound speed will bias elevation and range; joint estimation of effective
sound speed ([[eisen-2026-small-array-localization]]) absorbs the mean but not the gradient.
[[goldman-2022-refraction-beamforming]] found that modelling refraction gave no significant
improvement in *detection* of elevated sources with near-ground arrays, turbulence and ground
scattering dominating; the result concerns detection ROC, not localization bias, and does
not establish that refraction is negligible for position estimates.

**Detection and localization are coupled.** A single-channel detector wastes localization
effort on low-SNR events and misses calls that only array gain would reveal. A coherence- or
beamforming-based multichannel detector detects weaker calls and supplies a coarse position
simultaneously.

**Calls versus birds.** Radar and call counts correlate across nights but not within nights
([[osterhaus-2025-radar-nfc]]; r ≈ 0.34–0.42 across, ≈ 0 within), within-night radar–acoustic
correlation was 0.14 and thermal–acoustic ≈ 0 in [[horton-2015-radar-thermal-acoustic]], and
call counts decline with flight height ([[farnsworth-2004-calls-radar]],
[[horton-2015-radar-thermal-acoustic]]). Acoustics nonetheless adds substantial predictive
power for migration intensity when combined with weather ([[vandoren-2023-acoustic-migration]]).
Localization would convert call counts into altitude-resolved observations, directly
addressing the within-night mismatch. Context: [[farnsworth-2005-flight-calls]],
[[osterhaus-2025-call-in-dark]], [[nilsson-2018-radar-validation]],
[[vandoren-2018-migration-forecast]].

### 5.3 Open questions

- Calibrated flight-call source levels; essentially unmeasured and required for every
  range calculation above.
- Concurrent acoustic-array, radar and thermal observation to measure the fraction of
  migrants calling as a function of altitude.

---

## 6. Source quality ratings

### 6.1 Rubric

The initial rubric merges relevance, methodological quality and accessibility into one tier.
The library records access separately, and each entry carries a verification note. Sources
added in this expansion are marked *added* rather than tiered.

### 6.2 Recommended tier and access adjustments

| Source | Initial | Recommended | Basis |
|---|---|---|---|
| Stepanian et al. 2016 | A | A (scope-limited) | Validation to ~90 m only; no wild birds |
| Gayk & Mennill 2020 | A, green OA | A for methods; accuracy for wild birds is model-internal | §0 row 2 |
| Freeland-Haynes et al. 2026 (cited as Chronister) | A | A; correct attribution | 34 % recall; 2D validation |
| Verreycken et al. 2021 | A, "firmware published" | A for hardware design; no firmware released | §0 row 7 |
| Dutilleux et al. 2023 | A, "only convincing 3D reconstruction" | B | 3 of 33 flights; no ground truth; ±5 m mic positions |
| Eisen et al. 2026 | C | C | Confirmed preprint; heights qualitative |
| Matsubayashi et al. 2023 | B, "single array" | B | Also two-array 2D triangulation |
| Buchmann et al. | B, paywalled | B, OA (CC BY) | §0 row 13 |
| Merino-Martínez et al. 2019 | B | A for moving-source methods; OA | CC BY; directly transferable |
| Pascoe et al. 2024 | B | A | Sound-speed and clock-correction results bear directly on array design |
| Horton et al. 2015 (*Int J Biometeorol*) | B | B; not the source of detection-range figures | §0 row 12 |
| Acta Acustica 2026 drone paper | C | C (low relevance) | 2D, low altitude, inconsistent errors |
| npj Acoustics 2025 DAS | B | C for NFC relevance | No positions; turboprops only |
| SPIE 2025 DAS drone | C | C (not long-aperture) | Coiled fibre |
| Sijtsma & Stoker 2004 flyover | — | A (added) | Turbulence coherence limit on aperture |
| Gassmann et al. 2015 nested arrays | — | A (added) | Direct precedent for hybrid design |
| Macaulay et al. 2022 | — | A (added) | 3D particle-filter tracking, calibrated errors, OA |
| Spiesberger 2001 | A | A | Adds five-receiver 3D requirement |

---

## 7. The identified gap: hybrid dense–sparse apertures

### 7.1 Restatement

A dense upward-facing MEMS aperture for bearing combined with a sparse GPS-synchronized outer
ring for range is proposed as a design neither bioacoustics nor aeroacoustics currently
realises.

### 7.2 Commentary

The physics supports the concept — bearing precision scales with aperture in wavelengths and
channel count, range precision with the square of baseline — but verification narrows the claim.

1. **Architectural precedent exists.** Nested volumetric sub-arrays within a kilometre-scale
   array are operational in beaked-whale tracking ([[gassmann-2015-beaked-whale-3d]]);
   multi-array bearing fusion exists in HARKBird and WASN literature
   ([[sumitani-2021-harkbird-multiarray]], [[cobos-2017-wasn-localization-survey]]). The
   defensible gap is narrower: high-channel-count, deconvolution-capable apertures operated at
   NFC ranges with a ground-truthed uncertainty budget including atmospheric effects.
2. **"Already scales, already publishes firmware" does not hold.** The 64-channel system's
   sparse field deployment was not demonstrated and firmware is not public
   ([[verreycken-2021-batloc]]). The HARK and ODAS stacks ([[nakadai-2017-hark-oss]],
   [[grondin-2022-odas]]) are open alternatives for the processing side.
3. **Synchronization is solvable cheaply.** PPS-referenced GPS sync at the microsecond level
   ([[openacousticdevices-2025-gps-sync]]) removes the 1 ms objection raised in the initial
   review; the binding constraints are TDOA precision at low SNR, coherence over long
   baselines, and sound-speed structure.
4. **Evaluate large apertures against angular ground truth.** No defensible one-metre
   aperture cap follows from the aircraft study. Longer baselines remain candidates for
   improving direction. Measure their useful delay information across frequency, call
   duration and weather; select weights from those results and account for correlated
   propagation errors. Coherence loss is one possible constraint, not an established
   dominant constraint for NFCs.
5. **Several dense sub-arrays may outperform one core plus a ring.** Three or four sub-arrays
   at 50–100 m separation each provide high-gain bearings and beamformed signals; correlating
   beamformed outputs between sub-arrays gives long-baseline TDOAs with array gain rather than
   single-capsule SNR, and reduces to the nested-array architecture above.
6. **Five receivers minimum.** Each geometry must provide at least five non-degenerate
   receivers (or sub-array bearings plus TDOAs) per event for unambiguous 3D
   ([[spiesberger-2001-hyperbolic-receivers]]).

### 7.3 Suggested research sequence

1. Simulate the full error budget — timing, microphone position, SNR under ISO absorption,
   layered sound-speed and wind profiles, coherence loss — for candidate geometries at
   100–600 m, adapting [[umadi-2025-array-wah]] or [[scheibler-2018-pyroomacoustics]].
2. Measure NFC-band coherence, delay precision and angular error versus sensor separation
   with a compact elevated playback source. Prefer a quiet suspension for the first
   atmospheric experiment; drone rotors and their flow introduce an additional confound.
   Extend to representative heights and real flyovers with independent angular truth.
3. Build one common-clock MEMS sub-array; validate bearing against the drone with RTK ground
   truth to ≥ 300 m.
4. Add sub-arrays; validate 3D position error as a function of range and elevation.
5. Deploy on migration nights with concurrent radar and/or vertically pointing thermal imaging
   for independent altitude distributions.

---

## Methods

Sources cited in the initial review, and additional sources in the same and adjacent fields,
were retrieved from publisher sites, open repositories, arXiv, bioRxiv and institutional
repositories, using DOI resolution and open-access discovery services (Unpaywall, OpenAlex,
Crossref, PubMed). Paywalled sources are recorded as metadata with abstracts only; no
shadow-library sources were used. For each source, `library/meta/<id>.json` records
bibliographic data, abstract, key findings, commentary, and a verification note comparing
the initial review's characterisation with the source. Full text of downloaded PDFs was
extracted to `library/text/` and a subset of verification claims was re-checked against it.
Verification status in §0 is *Verified* where checked against full text in the library and
*Reported* where only abstracts, indexed text or HTML were available.

Quantitative estimates marked *estimated* assume sound speed 343 m/s; Fraunhofer distance
2D²/λ; broadside curvature range error δR ≈ 8R²δs/D²; per-ray lateral error R·δθ; ISO
9613-1 pure-tone absorption at 101.325 kPa; array gain 10·log₁₀N for uncorrelated noise.
These are first-order approximations for design orientation, not substitutes for
geometry-specific simulation.
