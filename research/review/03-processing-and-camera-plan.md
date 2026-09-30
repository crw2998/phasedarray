# Direction estimation, atmospheric uncertainty and camera acquisition

**Revised conceptual processing plan · 20 September 2026.** This plan applies to the [three hardware options](#review=05-three-hardware-options.md): FPGA, 16-channel XMOS nodes and eight-channel ESP32-S3. The [earlier hardware proposal](#review=02-array-hardware-and-calibration-plan.md) supplies detailed microphone and calibration requirements. Its primary outputs are a calibrated sky-direction likelihood and a camera acquisition region at a specified exposure time. Range is reported only when supported by the observations.

## 1. Outputs and coordinate conventions

Use a surveyed local east–north–up coordinate system. Azimuth is clockwise from true north; elevation is above the local horizontal. Internally represent direction by a unit vector and its uncertainty in the tangent plane of the sphere. Near zenith, azimuth is singular even when the direction vector is accurate; acceptance metrics use angular separation and a sky confidence region.

Retain three separate physical quantities:

| Product | Meaning | Principal uncertainties |
|---|---|---|
| **Arrival direction** | Sourceward normal to the wavefront at the array, at acoustic reception time | SNR, channel calibration, geometry, coherence and competing arrivals |
| **Emission direction** | Geometric direction to the bird when it emitted the call | Wind/refraction correction and atmosphere/height uncertainty |
| **Exposure-time direction** | Predicted geometric direction to the bird when the camera exposes | Motion, sound travel time, processing/slew latency and optical registration |

Every event preserves the first product even if the second or third is uncertain. A precise arrival direction is not automatically an equally precise optical line of sight. Classification labels and possible track identities are annotations, with their own confidence.

## 2. Sound speed, wind and observability

### 2.1 Surface observations and atmospheric priors

The SHT45 temperature/RH records and BMP390 pressure record define a local thermodynamic sound-speed prior and frequency-dependent absorption estimates. A Cramer-type moist-air calculation includes temperature, pressure, water-vapour fraction and an explicitly documented CO₂ assumption. Its validity range must be respected; colder or hotter conditions require a validated extension or a broader model uncertainty. The Cramer paper is a methodological reference here; its full text was not available in this library. [Publisher record](https://pubs.aip.org/asa/jasa/issue/93/5) [[cramer-1993-moist-air-sound-speed]]

For scale, the elementary dry-air approximation gives dc/dT ≈ 0.6 m/s per °C near ambient temperatures. A 0.1 °C sensor uncertainty therefore contributes about 0.06 m/s to local c. Shielding errors and atmospheric gradients can exceed the sensor error. Absorption calculations follow the ISO 9613-1 model already identified by the review; they guide frequency weighting and simulation, without treating assumed call amplitude as a range measurement. [[iso-1993-atmospheric-absorption]]

For wind aloft, ingest an external vertical profile appropriate to the site: **ECCC HRDPS** where covered, **NOAA HRRR** where covered, and nearby radiosonde observations for checks. Archive model initialization time, forecast lead, valid time, grid location, terrain height and the original temperature, humidity, pressure and wind profile. Native low-level vertical fields are preferable to sparse pressure-level samples when available. Heights must be converted consistently between model terrain, mean sea level and local AGL; wind components must be rotated into true east/north as required. [ECCC data documentation](https://eccc-msc.github.io/open-data/msc-data/nwp_hrdps/readme_hrdps-datamart_en/) · [NOAA model documentation](https://www.emc.ncep.noaa.gov/emc/pages/numerical_forecast_systems/hrrr.php) [[eccc-2026-hrdps]] [[noaa-2026-hrrr]]

These are uncertain priors, not measured wind on the bird's path. Construct a profile ensemble using nearby grid cells, successive runs, available forecast ensembles and discrepancies with local observations. A missing or stale profile widens the optical pointing region. Radar-derived bird ground velocity must not be substituted for air velocity; appropriate meteorological wind products can be used as additional uncertain constraints.

### 2.2 Solving for c without sacrificing elevation

In a locally planar wavefront and homogeneous still-air model, let rᵢ be microphone coordinates, u the sourceward unit vector and q = u/c the sourceward slowness vector. The corrected delays satisfy

> τᵢ₀ = tᵢ − t₀ ≈ −(rᵢ − r₀) · q.

A robust weighted fit can first estimate the three components of q. When the microphone difference matrix has **rank three** and adequate conditioning, **u = q / ‖q‖** and **c_app = 1 / ‖q‖** are separately estimable under this model. A thermodynamic prior stabilizes the magnitude, but normalization yields a bearing estimate that need not be fixed to one guessed c. Calibrated sampling rate and surveyed length scale are prerequisites: their scale errors are otherwise absorbed by c_app. This is a model-derived design consequence, not a demonstrated field accuracy result.

A horizontal planar array measures only q's horizontal components. If ρ is their magnitude and e is elevation, then **ρ = cos(e)/c**. Consequently c and elevation are confounded when both are free. Even with known c, sensitivity to c error is approximately **δe = −cot(e) δc/c** in radians: a 1% error corresponds to about 1° at 30° elevation. Numerous microphones in the same plane do not resolve this degeneracy. A small vertical thickness can technically provide rank three while remaining too ill-conditioned to estimate c usefully.

Fit a regularized apparent c only when the geometry and event information support it. Otherwise marginalize over a plausible c prior and widen elevation uncertainty. Do not allow an unconstrained per-call c to absorb calibration errors, reflections or a wrong correlation peak. The small-array preprint supplies a useful practical example of bounded c fitting, but its elevation accuracy was not independently validated. [[eisen-2026-small-array-localization]]

### 2.3 Why a fitted scalar c cannot remove arbitrary wind

In uniform wind w, phase slowness and acoustic energy travel direction differ. With the sourceward q convention above, the local relation is **c ‖q‖ − w · q = 1**. The homogeneous-medium geometric source direction is proportional to **c u − w**, where u = q/‖q‖; it is generally not u. These expressions follow from the moving-medium plane-wave relation and are used here only to show the identifiability problem. A layered atmosphere additionally bends the ray.

Thus c_app can absorb an along-path speed change, but one event cannot determine an unknown wind vector, vertical thermal profile and bird position. Crosswind produces an angular effect of order **w⊥/c**: 10 m/s corresponds to about **1.7°**, as a first-order scale estimate rather than a universal correction. A scalar c fit cannot undo this rotation.

The first implementation reports arrival direction plus atmosphere-conditioned emission directions from a small ensemble of layered ray models. It searches over a broad plausible source-height/range prior when range is unresolved. Profiles and possible ray branches are marginalized rather than replaced with one exact correction. If data quality is insufficient, the system publishes an arrival direction and a broad camera search region. The review's atmospheric sources motivate this treatment, but several are abstract/metadata-only; a validated propagation implementation is a development requirement. [[goldman-2022-refraction-beamforming]] [[ostashev-2015-moving-media]]

Repeated optical/acoustic calibration events can estimate a slowly varying directional bias under a given weather regime. Such a correction is validated on held-out events and allowed to change with time and direction; it is not extrapolated as a universal sound-speed correction.

## 3. Processing stages

![Conceptual flow from synchronized audio through direction estimation and atmospheric uncertainty to a camera acquisition region](/lib/files/nfc-2026-pipeline-overview.svg)

The data flow is:

**Synchronous capture within each node → indexed PCM + timing/environment records → channel correction and, for distributed operation, inter-node clock mapping → multichannel call proposals → weighted delay/sky likelihood → uncertainty and atmosphere mapping → track hypotheses → camera acquisition region.**

The illustration depicts the original FPGA branch. The processing interfaces also accept XMOS and ESP32-S3 records under the acquisition contract below.

The raw archive branches off before correction. Candidate events, rejected solutions and camera outcomes remain linked to it.

### 3.1 Acquisition and quality control

Capture 8, 16 or up to 24/25 microphone channels according to the selected architecture, preserving one continuous sample sequence per synchronized node. FPGA and XMOS variants perform identical decimation across channels; the S3 uses a qualified hardware/software PDM path or a dedicated converter. Validate channel, bit and filter-epoch alignment before accepting an acquisition epoch. Save lossless PCM with sample indices, node/channel identities, timing-event associations and their uncertainty, oscillator state, firmware/filter versions, gain state, calibration ID and checksums. File boundaries do not reset the sample clock. Detect clipping, disconnected channels, startup transients, link errors, FIFO overflow, missing/repeated blocks and time-map discontinuities before estimating direction.

The FT601 branch uses a custom bulk-data recorder. XMOS can use USB Audio with acquisition-indexed metadata or a designed digital transport. ESP32-S3 can record directly to storage and send data over Wi-Fi. Transport arrival time does not define sample time. Multiple independent USB devices or Wi-Fi nodes do not become synchronized merely by recording them on one computer. Distributed TDOA requires the common-reference or measured per-node time mapping described in the [XMOS option](#review=05-three-hardware-options.md).

A rolling buffer retains audio before a call proposal and subsequent context. Thirty seconds is an initial Linux-host setting; MCU retention follows actual available memory and storage strategy. Eight channels at 48 kHz in 32-bit containers require 46.08 MB for 30 seconds, exceeding an 8 MB PSRAM module before firmware overhead. A two-second buffer requires 3.072 MB and remains subject to DMA, networking and application memory allocation. Disk recording and time indexing have priority over analysis. On overload, drop optional analysis work and log the gap in analysis rather than silently losing or resampling acquisition data.

At 48 kHz, 24 microphone channels generate **12.44 GB/h** in packed 24-bit PCM or **16.59 GB/h** in 32-bit containers (decimal GB, before metadata). A 12-hour session is approximately **149 GB** or **199 GB**, respectively. PPS events and counters are metadata rather than four additional audio channels. Optional raw PDM at 3.072 MHz is **9.216 MB/s**, or **33.18 GB/h**, when bit-packed across 24 channels. Archive diagnostic PDM clips with the exact decimation implementation; ordinary operation can retain PCM alone. SSD sizing uses the actual representation, and lossy audio is unsuitable for phase analysis.

### 3.2 Time and transfer-function correction

Where hardware PPS capture is implemented and qualified, associate its events with validated GNSS second labels, then fit sample index to UTC with the known decimation/filter latency and measured capture offset. For a local-only prototype without a qualified UTC mapping, retain relative sample time and flag absolute timing as unavailable; cross-node TDOA and precise exposure-time prediction then require additional timing qualification. Retain time-map uncertainty and receiver validity through GNSS outages. Hardware counters certify transport continuity, not microphone acoustic phase: apply the calibrated gain/phase/delay model for each complete path, including stable branch clock delay and any ADC startup offset. Corrections can be folded into steering vectors. Exclude invalid epochs. All PDM filters use the same coefficients and output phase; a common filter can suppress low-frequency rumble, but independent AGC, adaptive denoising and unknown per-channel filtering are disabled. XMOS and S3 implementations require a measured association between timing events and the audio sequence. Timestamping a DMA callback alone does not provide this association. The optional commercial rack uses its recorded electrical markers.

Maintain two data branches: a phase-preserving branch for localization, and a detector/classifier branch that can use resampling, PCEN and machine-learning features. A detector may supply a time–frequency mask; the original calibrated waveforms still supply the delays.

### 3.3 Event detection and usable bandwidth

Combine per-channel spectral call candidates with a multichannel coherence/beam-energy detector. Start with broad NFC sensitivity around 2–10 kHz; retain broader raw bandwidth for daytime vocalizations and adjust masks by event. Species classification follows detection and is not a mandatory gate for a coherent unfamiliar call. BirdVox/OpenSoundscape components provide starting points, with local validation for daylight, insects and site noise. BirdVox-full-night is useful for detection training, not synchronized localization ground truth. [[lostanlen-2019-pcen-birdvoxdetect]] [[lostanlen-2018-birdvox-full-night]] [[kitzeslab-2026-opensoundscape-software]]

Initial analysis windows of roughly 10–25 ms with overlapping updates are tunable values, not fixed optimal settings. Longer calls contribute several windows. Estimate the background cross-spectral covariance before and after the call. Retain frequency bins carrying call information and exclude noise-only bins; high-frequency attenuation often narrows the useful bandwidth with range. Measure coherence by frequency and separation using independent time segments/multitapers or averaged calibration events, since a single unsmoothed spectral snapshot can give a misleading coherence estimate.

### 3.4 Delay candidates and robust sky likelihood

For useful microphone pairs, compute band-limited GCC with regularized PHAT or SNR/coherence weighting. Keep multiple plausible delay peaks, a peak-width uncertainty and their frequency dependence. Use fractional-delay interpolation and physical delay bounds based on surveyed separation and the c prior. Unqualified full-band PHAT gives weak/noise-only bins excessive influence. [[chen-2006-tde-overview]] [[grinstein-2024-srp-review]]

Combine peaks using robust consensus and triangle/cycle closure. Closure detects many mismatched peaks but does not detect a set of consistent per-channel offsets: those cancel around every triangle. A coherent reflected arrival can also pass closure. Timing references, acoustic calibration and competing-arrival analysis are therefore independent requirements. [[eisen-2026-small-array-localization]]

Evaluate a weighted broadband steered-response likelihood on the upper hemisphere, then refine around several maxima. Retain longer baselines as direction-estimation candidates and select pair/frequency weights using call-duration delay quality and independently validated angular information. Use coherence as one diagnostic; a long-duration coherence average does not alone determine short-call utility, and coherent wavefront tilt can still bias direction. No one-metre cutoff follows from the aircraft study. The initial q fit supplies seeds and c information; SRP checks ambiguous peaks. Use surveyed assembled coordinates, including uncertainty from the frame and joints, in every steering model. See the [turbulence reassessment](#review=04-turbulence-and-aperture-reassessment.md).

Check the plane-wave approximation against possible near-field curvature. When curvature could exceed the calibrated delay tolerance, evaluate spherical-wave models over a coarse range grid and marginalize range while refining direction. A range estimate need not be publishable for nuisance-range marginalization to improve bearing. Reject a confident plane-wave direction if it depends on ignoring a detectable model mismatch.

Twenty-four microphones provide 276 pairs, but at most 23 independent time differences for one arrival. Fit with the induced covariance, or use an arrival-time/graph formulation; 276 independent likelihood factors would overstate confidence. Resample by microphone groups, frequency blocks and call segments when estimating uncertainty, with shared atmospheric effects treated separately.

### 3.5 Uncertainty, multiple sources and outputs

Retain a sky likelihood with secondary peaks rather than forcing every event to one point. Uncertainty includes delay statistics, surveyed coordinates, microphone response, UTC mapping, sound speed, refraction/wind and residual empirical bias. Formal solver covariance alone does not establish accuracy. An empirically calibrated angular region must attain its nominal coverage on held-out sources.

Use measured background covariance for robust beamforming if required. MUSIC, CLEAN-SC or other deconvolution methods are later comparisons against the SRP baseline; short calls, sparse bandwidth and multiple sources can violate their assumptions. A narrow deconvolved peak is not evidence of small absolute pointing error. [[grinstein-2024-srp-review]] [[sarradj-2017-acoular]]

Each event record includes reception sample/UTC, arrival-direction vector, angular region or sky map, atmosphere-conditioned emission directions, optional range posterior, SNR/bandwidth, usable microphones/pairs, calibration/profile IDs, alternative peaks, track associations and reasons for rejection. An event can be detection-valid, bearing-valid and range-invalid at the same time.

## 4. Tracking and range as a secondary estimate

Track several hypotheses on the sphere, using direction and angular velocity first. A particle or multi-hypothesis filter handles missed calls, ambiguous peaks and uncertain identities. Weak species evidence may influence association without making two same-species calls automatically the same bird. Calls can be seconds apart; predicted regions expand accordingly. Never convert a long gap into an apparently precise continuous trajectory. The marine tracking literature supplies useful uncertainty and association methods, with different signal and propagation conditions. [[macaulay-2022-porpoise-3d-tracking]]

Attempt range from wavefront curvature only when its likelihood is informative after timing, geometry and atmosphere uncertainty are included. The centre-to-edge curvature scale **D²/(8R)** is instructive: for an illustrative 1 m aperture and R = 300 m it is 0.417 mm, or **1.21 µs**; for D = 3 m it is 3.75 mm, or **10.9 µs**. These small terms explain why range can remain weak despite a useful bearing. These are hypothetical sensitivity examples, not an array layout.

Report range only when held-out validation supports the error model and the posterior materially contracts relative to the prior without sticking to search limits. Otherwise retain a broad range prior for camera prediction. Loudness is not a stand-alone range estimate because species, orientation, source level and absorption vary. Bearing triangulation becomes an option after separately located subarrays can each produce useful bearings; those groups need not have coherent signals between them if only bearings are fused.

### 4.1 Distributed XMOS TDOA and bearing fusion

Each XMOS node contributes calibrated local bearings and indexed waveforms. Processing first associates candidate emissions across nodes using feasible propagation-delay bounds, waveform/spectral similarity and track context. A matching species label alone is insufficient. Per-node time mappings and stable channel/filter delays are applied before cross-node correlation; original samples and the corrections remain archived.

For a homogeneous still-air model after timing correction, a microphone-pair delay obeys **Δtᵢⱼ = (‖x − rᵢ‖ − ‖x − rⱼ‖)/c**, where x is the emission position and r denotes surveyed microphone positions. Layered/windy propagation replaces each distance/c with a modeled travel time. Clock uncertainty and atmospheric uncertainty enter the likelihood. The unknown emission time cancels in TDOA, but an uncorrected clock offset does not.

A joint solver combines informative cross-node delays, local bearings and explicit priors. Range observability is checked for the actual geometry; one delay between two single receivers defines a surface rather than a unique 3D position. Local arrays supply additional spatial information, but nearly parallel bearing rays, weak curvature, uncertain c and unmodeled wind can leave range unresolved. Pair errors are correlated and must not be counted as independent measurements merely because many pairs exist.

When cross-node waveform correlation fails, valid local bearings remain available for bearing fusion or separate tracks. Longer paths are evaluated through short-call delay quality and independent position truth; no fixed separation cutoff is imposed. Range is published only when independent validation and posterior information support it. Fully populated multiple 16-channel nodes exceed the initial 25-microphone scope; partially populated nodes allow the first distributed experiment within that limit. [[verreycken-2021-batloc]] [[freeland-haynes-2026-gps-audiomoth-localization]]

## 5. Daytime camera acquisition

### 5.1 Sound travel time and pointing lead

For a reference microphone, acoustic reception occurs after emission:

> t_receive = t_emit + T_propagation.
>
> t_exposure − t_emit = T_propagation + L_processing + L_camera.

The camera controller predicts the bird's location at the actual exposure time. A first-order constant-velocity pointing lead is **Δθ ≈ v⊥/c + v⊥L/R**, where L includes processing, command, slew/settling and exposure delay. At R = 300 m, c = 343 m/s, transverse speed 15 m/s and L = 0.15 s, sound travel time is **0.875 s** and the estimated pointing lead is **2.94°**. Approximately 2.51° comes from sound propagation and 0.43° from system latency.

The propagation term is approximately independent of range only when transverse speed is known in metres per second. A bearing-only track usually knows angular rate instead, so uncertain range still creates lead uncertainty. One isolated call supplies neither a reliable velocity nor precise range. It should generate a broad acquisition region rather than a narrow telescope command.

### 5.2 Optical acquisition strategy

Begin with a continuously recording wide-field sky camera to associate acoustic events with existing image tracks and retain a video ring buffer. Once calibrated, acoustic directions can select likely image regions, while image tracking supplies present-time direction and angular velocity. A later steerable narrow-field imager receives predicted regions rather than unqualified point commands. The probability of the target falling inside the field of view is the operational criterion.

Camera choice, lens, field of view and pointing mount remain a later design stage. Their requirements are exposure timestamps tied to the same timebase, characterized latency and repeatability, adequate bird pixels/contrast, and a calibrated mapping from sky direction to image coordinates. A shared TTL pulse or PPS-driven LED visible to the calibration camera can measure relative timing; exposure feedback is preferable to relying on the host's frame-delivery timestamp. Rolling-shutter timing, if present, must be accounted for.

Calibrate optical intrinsics, lens distortion and array-to-camera rotation with surveyed targets or astronomical references as appropriate. Include the translation between camera and array: parallax is approximately **baseline/R**. A 1 m offset at 100 m is 0.57°, so uncertain range can matter even for good acoustic bearing. Thermal flexure and mount encoder/boresight errors enter the acquisition-region budget.

Where no profile or optical track can constrain atmospheric bias, retain multiple predicted regions or use a wider field. The system can also associate calls retrospectively with video at probable emission times. Acoustics only cues vocalizing birds; ordinary daylight flyovers may be silent, so optical detection remains necessary for broader coverage.

## 6. Validation and decision criteria

| Stage | Evidence required | Proposed acceptance target or decision |
|---|---|---|
| Acquisition bench | PDM test patterns, link-margin and decimation checks; repeated startup and acoustic phase checks for MEMS; common analog injection for the electret/ADC variant | No unexplained slips; residual electronic relative timing ≤2 µs as a target; exact channel map and gap accounting. Digital test patterns alone do not validate internal microphone ADCs. |
| Full-path calibration | Known source with actual capsules, cables and weather protection | Residual equivalent channel mismatch ≤5 µs over useful call bands, or an explicitly larger error budget |
| Timing to optics | Pulses/exposure feedback and a measured optical timing stimulus | Audio-to-exposure mapping ≤1 ms as an initial target; latency distribution measured independently of this mapping |
| Static and moving bearing | Independent elevated-source truth, held-out locations and realistic call levels | Aspirational 95th-percentile angular error ≤1° in a declared SNR/elevation/weather domain; empirical coverage of the reported regions |
| Migration-height performance | Source tests spanning feasible ranges into the intended operating envelope, including weak calls and failures | Publish accuracy **and recall** by range, elevation, call spectrum and weather; no altitude extrapolation from low-level validation |
| Camera trial | Independently tracked visible flyovers, known exposure times | Report fraction of cues with target inside the chosen FOV, false cues, acquisition delay and loss of track; select FOV from these results |
| Range trial | Independent source position and realistic propagation uncertainty | Publish range only for the subset with validated informative posteriors; retain bearing for the rest |

The 1° angular goal is a development target, not a claim for this parts list. A 0.1° boresight term, uncertain wind, several-millimetre geometry error and weak-call delay errors can dominate different regimes. Shared biases are not averaged down as if they were independent microphone noise. Validation must record failures and localization recall alongside error on accepted events. [[rhinehart-2020-localization-review]] [[freeland-haynes-2026-gps-audiomoth-localization]]

Before choosing geometry, simulate candidate coordinate sets with the same capped microphone count. Rank them by angular information after marginalizing c, range and calibration errors, then simulate point-spread ambiguities, missing channels, realistic call bandwidths, near-field curvature, ground reflection and atmospheric coherence loss. Use local measurements to replace optimistic noise/coherence assumptions. Pyroomacoustics and array_wah are useful starting points, but layered wind/refraction and site-specific turbulence require extensions or a separate propagation model. [[scheibler-2018-pyroomacoustics]] [[umadi-2025-array-wah]]

## 7. Implementation sequence

1. Compare a small number of IM73D122 and bare EM272Z1 channels for call-band noise, low-SNR delay precision and phase repeatability. Select the PCB microphone variant against localization recall and angular requirements.
2. Qualify the selected acquisition path: eight synchronized S3 channels, a complete 16-channel XMOS node, or FPGA capture progressing to 24 channels. Validate transport, sample indexing and timing independently. For distributed XMOS nodes, begin with a common cabled clock/epoch and then qualify independent GNSS-referenced operation. Archive calibration/time-map metadata and build a playback dataset with independent source truth.
3. Implement masked GCC, robust slowness fitting and coarse-to-fine SRP; establish empirically calibrated bearing errors and coherence versus separation.
4. Select the physical geometry using those measurements, then complete the geometric/acoustic calibration and held-out validation.
5. Add external weather profiles and compare still-air, fitted-c and layered propagation estimates against optical truth. Preserve the simpler model when the more complex one does not improve held-out results.
6. Add sparse-call tracking and wide-field visual association; measure exposure-time acquisition success before choosing a narrow-field camera/mount.
7. Add range or separated subarrays only where validation shows a useful gain.

The first software deliverable is a reproducible replay pipeline and event viewer, followed by a real-time branch sharing the same calibration and likelihood code. X-SRP is a useful prototype; optimized native code may be needed for real-time sky searches on the proposed Pi host. ODAS and Acoular provide comparisons, while OpenSoundscape contributes audio handling/detection/localization components. None is assumed to provide a complete atmospheric camera-cueing system without adaptation. [[grinstein-2024-xsrp-code]] [[grondin-2022-odas]] [[sarradj-2017-acoular]] [[kitzeslab-2026-opensoundscape-software]]
