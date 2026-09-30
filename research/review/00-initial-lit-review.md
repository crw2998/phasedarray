# Initial literature review

I'll dig into this. One note up front: I don't have a subagent to delegate to in this interface, so I'll do the quality ratings myself against a stated rubric rather than pretend otherwise.I don't have a subagent to delegate to here, so the quality ratings below are mine, against a stated rubric. Everything is from searches run just now; where I could only reach an abstract or a citing paper rather than the full text, I say so.

## The direct lineage: NFC and aerial-bird localization

**Stepanian et al. 2016** (*Ecology and Evolution*, open access) is the founding paper for your exact problem. Six microphones mounted in pairs at the top and bottom of three 10-m poles, arranged as an equilateral triangle with 20-m sides, built from off-the-shelf parts for under $2,000, solved by time-difference-of-arrival. Validated with a kite-lofted GPS-plus-speaker package: 60.1% of vertical retrievals within ±5 m, 80.4% within ±10 m, mean Euclidean error 9.6 m. They also flag two things you'll hit: periodic acoustic self-surveys from a known impulse source to re-measure microphone positions as guyed towers drift out of vertical, and Spiesberger's methods for solving for atmospheric state alongside the source position.

**Gayk & Mennill 2020** (*Bioacoustics*) is the accuracy benchmark. Eight-element wireless array from commercial components with freely available processing software; triangulation accuracy 1.52 ± 0.34 m for synthetic tones, 2.04 ± 0.37 m for broadcast warbler flight calls, and 2.70 ± 0.48 m for actual passing migrants. The publisher version is paywalled, but there's an author PDF at web2.uwindsor.ca. Their 2023 follow-up in *Phil Trans R Soc B* applies the same rig to flock structure: microphones on poles in a 25-m square, mounted at the top and near the bottom of each 7.1-m pole.

**Dutilleux, Sandercock & Kålås 2023** (*Bioacoustics*) is the best demonstration of true 3D *tracking* rather than point localization. A ground-based 4-microphone planar array tracked Jack Snipe display flights for up to 25 s over a 280-m path, capturing a descent from roughly 141 m to 64 m at 77 km/h average and peaks near 92 km/h. Four low-self-noise microphones cabled to a single multichannel recorder, which sidesteps the synchronization problem entirely. Green OA copy at ntnuopen.ntnu.no.

**Matsubayashi et al. 2023** and **Suzuki et al. 2023** take the opposite hardware approach: one compact array, robot-audition software (HARK/HARKBird), MUSIC-based DOA. A single 16-microphone array on a tripod gave azimuth and elevation for Latham's Snipe courtship flights but not 3D coordinates. Quantified accuracy: azimuth error ≤5° and elevation ≤15° in most cases out to 35 m horizontal distance. Both open access.

That contrast is the central design decision for you. A compact phased array gives you bearing cheaply and with one box; range requires a long baseline. Nobody appears to have built a genuinely large-element phased array pointed at the night sky specifically for flight calls. The published NFC work is all 4–8 element sparse geometry.

## Signal processing

The field splits into three families:

- **TDOA / hyperbolic.** GCC-PHAT (Knapp & Carter 1976, paywalled IEEE) to estimate delays, then a hyperbolic or least-squares solver. This dominates the bioacoustics literature.
- **Steered response power.** Grinstein et al. 2024 review over 200 SRP papers with emphasis on SRP-PHAT and release X-SRP, a modular Python implementation. Open access in *EURASIP JASMP*, also on arXiv (2405.02991). This is the single best signal-processing entry point I found.
- **Subspace DOA.** MUSIC and variants, used in the HARK line. The HARK studies use SEVD-MUSIC with GHDSS separation, and note GSVD-MUSIC and iGEVD-MUSIC as noise-robust successors developed for drone audition.

For a **moving** source the aeroacoustics literature is better developed than the bioacoustics one. Merino-Martínez et al.'s review of phased-array acoustic imaging describes de-Dopplerization by resampling the time series via linear interpolation, with interpolation error small if analysis frequency is capped at a tenth of the sampling rate; upsampling before interpolation relaxes that. Flight calls are short enough that Doppler smearing is modest, but if you ever track wing sounds or continuous sonations it matters.

On error models, Spiesberger's work is the rigorous foundation and is mostly paywalled (JASA, *Am Nat*); I'm working from citing papers. Spiesberger & Fristrup 1990 show that when call duration × bandwidth reaches about 10, cross-correlation permits localization even below the noise level — directly relevant, since NFCs are short but broadband enough to qualify. Spiesberger 2001 shows unambiguous 2D localization needs at least four receivers, though a region of unambiguity exists with three, and his isodiachron geometry generalizes hyperbolas to variable sound speed. A recent caution: Pascoe, Spiesberger & Mellinger 2024 report that Ishmael's uncorrected least-squares TDOA locator produces errors with mean 0.1 km and maximum 0.9 km even in near-ideal simulated geometries. Worth reading before trusting any off-the-shelf solver.

## Hardware and synchronization

This is where projects actually fail. Two recent papers are the state of the art:

**Verreycken et al. 2021** (*Communications Biology*, OA, data and Matlab on Zenodo) is the best hardware paper in bioacoustics. A 64-microphone planar grid at 1.2 × 1.2 m resolved pallid bat echolocation beams during hunting, and the same modular units deploy sparsely around a water body to reconstruct trawling-bat flight paths from TDOA, with variable spacing over long distances. They use Knowles SPH0641LU4H-1 digital MEMS microphones with ultrasonic support, which is the same part family the drone-detection people use.

**Chronister et al. 2026** (*Communications Biology*, OA) is the low-cost end: GPS-AudioMoth recorders plus an open-source pipeline covering detection, time-delay estimation, localization, error rejection, and resolution of simultaneous sources.

**Eisen, Brown & Sanz Matias 2026** (bioRxiv preprint, not peer-reviewed) has the most explicit pipeline description I found. Four to six GPS-synchronized recorders — Frontier Labs Solar BAR at roughly 35 m spacing plus an elevated Song Meter SM4 — with positions surveyed by an Emlid Reach RS2 GNSS to sub-meter accuracy. The processing combines automated multi-recorder event matching, frequency-selective FFT cross-correlation for TDOA, geometric cycle-consistency filtering to resolve ambiguous correlation peaks, and nonlinear optimization of both source location and effective sound speed. That cycle-consistency step is the most transferable idea in the paper.

Two synchronization realities to plan around. GPS-disciplined clocks in field recorders typically land around 1 ms, which is the figure used as a standard error term in simulation. At 340 m/s, 1 ms is 34 cm of path error. And an alternative when GPS isn't available: one group calibrated recorder drift at up to 0.4 s per hour, found it strictly linear under stable temperature and humidity, and used hourly broadcast exponential chirps with linear interpolation to reach 10⁻⁴ s synchronization. Practitioner discussions on WILDLABS also warn that a recorder's true sampling rate can drift substantially over an hour, for instance if one unit sits in sun and heats up — relevant if you're considering AudioMoth Dev nodes.

**Kaneko & Gamper 2022** (*JASA Express Letters*, free) is the design-space simulation: distributed arrays in simulated forest scenes with reverberation, ambient noise, and measurement error, finding SNR and the spectral weighting in the localization algorithm to be the dominant factors.

## Adjacent fields worth raiding

- **Counter-UAS acoustics.** A 2026 *Acta Acustica* paper (OA) uses INMP441 I2S MEMS microphones with TDOA plus a Random Forest noise discriminator, and reports honestly on its limits: angular ambiguity when the target is directly overhead, and effective range of about 60 m. The overhead-ambiguity failure mode is exactly what a zenith-pointed NFC array will encounter.
- **Aeroacoustic flyover arrays.** Large ground arrays with de-Dopplerized beamforming and deconvolution, used on real aircraft. Mostly AIAA/Elsevier paywalled, but methodologically the most mature "track a sound source moving across the sky" literature that exists.
- **Infrasound arrays.** PMCC (Cansi 1995) processes element triplets and progressively incorporates sensors from inside outward, refining wavefront parameters and discarding false detections, with localization accuracy increasing with array aperture. A genuinely different architecture from GCC-PHAT worth considering for weak, noisy arrivals.
- **Distributed acoustic sensing.** The wildcard. A buried telecom fiber at Curtin University detected aircraft noise and supported estimates of detection range, aircraft position, and speed (*npj Acoustics* 2025, OA). There's also a 2025 SPIE paper on 3D drone localization via DAS using an adaptive-bandpass SRP-PHAT variant, which I could only see in abstract. Whether DAS has the sensitivity for a 60 dB passerine call at 200 m is very doubtful, but the "kilometres of aperture for free" argument is interesting enough to check.

## Detection front-end

If you need to find the calls before localizing them: Lostanlen et al. 2019 (*PLOS ONE*, OA) combine per-channel energy normalization with a context-adaptive neural network layer, released as BirdVoxDetect, trained on BirdVox-full-night, 62 hours from six sensors covering roughly 1,000 km². Paired with OpenSoundscape's localization module (Lapp et al. 2023, *MEE*, OA) that's a workable end-to-end stack.

One constraint to design around: estimated maximum detection range for NFCs is 200–800 m above ground depending on species, below the altitude at which many individuals migrate, and Horton et al. 2015 found height or distance dominated detection, with temperature and humidity also mattering at higher altitudes.

## Source quality ratings

Rubric: directness to aerial-source tracking, hardware/algorithm transparency, ground-truth validation, reproducibility (code or data released), venue. Access noted as OA / green OA / paywalled / preprint.

**Tier A — read these first**
- Verreycken et al. 2021, *Comm Biol* — OA, code+data on Zenodo, validated, scalable hardware
- Stepanian et al. 2016, *Ecol Evol* — OA, full BOM and geometry, GPS ground truth, exactly your problem
- Gayk & Mennill 2020, *Bioacoustics* — green OA, off-the-shelf build, accuracy measured on real flight calls
- Rhinehart et al. 2020, *Ecol Evol* — OA, the field's best review, five-step framing
- Grinstein et al. 2024, *EURASIP JASMP* — OA + arXiv + X-SRP code; best SP-side reference
- Chronister et al. 2026, *Comm Biol* — OA, open pipeline, cheapest credible hardware path
- Dutilleux et al. 2023, *Bioacoustics* — green OA; only convincing 3D flight-path reconstruction in the bird literature
- Spiesberger's error-theory papers (1990, 2001, 2004) — paywalled, foundational; I read them only through citing works

**Tier B — solid, narrower, or partly inaccessible**
- Kaneko & Gamper 2022, *JASA-EL* — free; simulation only, no field validation
- Lapp et al. 2023, *MEE* (OpenSoundscape) — OA; a tool paper, localization is one module
- Suzuki et al. 2023, *Appl Sci* — OA; angular errors quantified, but perched birds, single array
- Matsubayashi et al. 2023, *Ecol Evol* — OA; DOA only, one individual, authors call it preliminary
- Merino-Martínez et al. 2019, *CEAS Aeron J* — different domain, but the moving-source treatment transfers directly
- Pascoe, Spiesberger & Mellinger 2024, *JASA* — paywalled, abstract only; important negative result
- Horton et al. 2015, *Int J Biometeorol* — paywalled; small captive sample but the only quantitative NFC/atmosphere data
- Wilson et al. 2014 (Sound Finder) — author PDF available; widely used, now dated relative to OpenSoundscape
- npj Acoustics 2025 (DAS aircraft) — OA; speculative for your use case but well executed
- Buchmann et al., *Ibis* (AudioMoth + BirdNET + localization workflow) — paywalled; I saw only the abstract and reference list

**Tier C — use with caution**
- Eisen et al. 2026, bioRxiv — preprint, not peer-reviewed, self-described as documenting current state; but the richest pipeline detail I found
- *Acta Acustica* 2026 drone MEMS paper — OA, honest about limits, modest novelty
- SPIE CIOP 2025 DAS drone paper — conference proceeding, paywalled, abstract only
- HARKBird conference papers and WILDLABS threads — grey literature; the practical drift observations are useful, the claims aren't peer-reviewed

## The gap I'd point you at

The NFC localization literature is six or eight microphones on poles, solved by TDOA, validated once, and then mostly not followed up. The dense-aperture phased-array methods with real beamforming and deconvolution live in aeroacoustics and counter-UAS, where nobody cares about 3 kHz chip notes from a thrush. The Verreycken MEMS architecture is the obvious bridge: it's already modular, already scales to 64 channels, and already publishes its firmware and data. A dense upward-facing MEMS aperture plus a sparse GPS-synced outer ring would give you bearing from beamforming and range from the long baselines, which is what neither camp currently has.

A deeper investigation could pull in the marine-mammal 3D tracking literature, where hyperbolic and model-based localization under uncertain sound speed is far more mature than in aeroacoustics, and could systematically compare the paywalled AIAA and IEEE array-design proceedings that only surfaced here as abstracts.
