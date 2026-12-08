# Full-width layout assessment

This study asks whether moving eight microphones toward the edges of the current
232 mm-wide fixture earns a worthwhile acoustic improvement. The current v5
acoustic positions span only 118.5 mm in X; its longest baseline is 154.1 mm.
All alternatives keep the existing controller and 30 × 34 mm microphone PCBs.
New printable mounts are outside this study.

## Result and recommendation

**The 40% X-stretch of the current layout is the best compromise among the
tested wider alternatives.** It increases acoustic X span from 118.5 to
165.9 mm and the maximum baseline from 154.1 to 192.9 mm, retaining the current
Y coordinates and heights. Outer jacks turn inward; inner jacks keep their
existing orientations. This is a candidate for a new mechanical prototype,
not a qualified printing release or a global optimum.

The independent evaluation contains 89,600 direction estimates: 5,120 matched
calls per weak SNR (−20 and −15 dB), and 1,280 per cleaner SNR (−10 and 0 dB),
for seven layouts. All populations retain the exact equal five-class mixture.
The cleaner populations were not extended because their sampling checks passed.

| Layout | Acoustic X span / maximum baseline, mm | P95 error at −10 dB | ≥20° errors at −15 dB | Maximum paper cable allowance, mm |
|---|---:|---:|---:|---:|
| Current split | 118.5 / 154.1 | 3.09° | 1.17% | 136.3 |
| **X-stretch 40%, mixed jack orientations** | **165.9 / 192.9** | **2.63°** | **1.29%** | **138.4** |
| Hand-picked irregular ellipse | 182.9 / 184.4 | 2.63° | 3.11% | 141.9 |
| Random ellipse 0041 | 188.8 / 189.2 | 3.08° | 4.53% | 144.6 |
| Random ellipse 0001 | 195.5 / 195.6 | 3.31° | 2.36% | 142.4 |
| Wide irregular corners | 191.0 / 216.1 | 2.74° | 4.32% | 140.4 |
| Old ring, acoustic reference only | 180.0 / 180.0 | 2.62° | 4.80% | Does not pass |

For the stretch, the moderate-noise P95 improvement is **0.46° (about 15%)**;
the paired nominal 95% bootstrap interval for stretch minus current is
−0.82° to −0.13°. At −15 dB, the large-error difference is +0.12 percentage
points, with paired interval **−0.27 to +0.49 percentage points**. This sample
does not establish equal risk: it permits a small increase or decrease. The
individual nominal Wilson intervals are 0.91–1.51% for current and 1.01–1.64%
for stretch. Their P95 errors at −15 dB are 8.64° and 8.49°, respectively.

At −20 dB, stretch is worse: 36.27% versus 33.22% large errors, a paired increase
of 3.05 percentage points (interval +1.70 to +4.38). All tested layouts perform
poorly at this level with this estimator. At 0 dB the gain is small, 0.53° to
0.50° P95. Calibration and real acoustics can therefore matter more than the
ideal geometry improvement. The directional-sector breakdown also shows that
the improvement is not uniform; near-horizon sector intervals are wide.

The fully widened alternatives do not earn their extra span in this experiment.
The hand-picked ellipse matches stretch's moderate-noise precision but raises
weak-call large errors to 3.11%. The two random ellipse finalists looked good
in the small selection screen but did not outperform current on the fresh calls.
The corner layout's 216 mm baseline gives only a small, uncertain precision
improvement and substantially more weak-call large errors.

The narrowband companion used **4,096 matched frequency/direction scenarios
per layout**, uniformly covering 3–10 kHz, plus endpoint probes. All pooled,
per-frequency-bin, and finer-search checks passed. A competing local peak
within 1 dB occurred in 0.93% of current cases, 3.52% of stretch cases, 17.70%
for the hand-picked ellipse, 41.77% for random 0041, 13.53% for random 0001,
26.03% for the corners, and 41.80% for the old ring. This explains the
tradeoff; these percentages are **not whole-call failure probabilities**.

All large-error rate stability checks passed. **160 of 168** combined rate/P95
sampling groups passed; every group for current and stretch passed. Eight
percentile-tail groups in other layouts remain unsettled, including weak-call
mixture P95 for random 0041 and the old ring. Their full intervals and flags
are retained; no all-metric convergence claim is made. The 140 built-in
numerical checks, 70 targeted denser-search checks, and 315 noiseless boundary
checks passed. The maximum bearing change in the targeted dense audit was
0.0345°. Artifact validation also recalculated packaging, checked source and
waveform bindings, proved old paired rows unchanged, and matched the CSVs to
their source results.

Paper cable allowances include 20 mm slack/bend allowance. **Measure the actual
15 cm leads and connector/boot datums before qualifying new CAD.** The current
fixture's routed harness and supports are not carried over automatically.
For a widened prototype, use the stretch's saved XYZ/yaw/port proposal and
verify the new mounts against the actual PCBs and cables. Preserve the current
geometry as the comparison prototype; this study has not replaced its models.

Figures: [call performance](results/performance.svg),
[narrowband comparison](results/narrowband-performance.svg),
[selected layouts](results/selected-layouts.svg),
[direction sectors](results/direction-sectors.svg).
Data: [summary CSV](results/summary.csv),
[target positions](results/target-positions.csv),
[validation](results/validation.json).

## Candidate construction and packaging

The catalog contains the current split layout, the old 180 mm ring as an
acoustic reference, nine deliberate alternatives, and eighteen random layouts.
The deliberate alternatives include modest outward shifts, anisotropic
stretching, widely separated banks, irregular corners, a chevron, and an
irregular ellipse. Some turn outer RJ45 jacks inward to retain cable reach.

Nine hundred random proposals were generated with a fixed seed: 300 wide-bank,
300 mixed inner/outer-bank, and 300 irregular-ellipse layouts. Respectively 89,
111 and 43 passed the packaging screen and a 150 mm minimum X-span threshold. Six per family were selected randomly
**before acoustic evaluation**. All attempts, including rejections, are saved.
This is a varied search, not a global optimization or proof that the winner is
the best possible eight-microphone layout.

The conservative packaging model checks board/component/connector prisms,
1 mm body clearance, clear upward acoustic paths, antenna exclusion, cable
clearance, and a one-to-one controller-port assignment. Microphone board bodies
must fit X ±112 mm and Y ±78 mm. Each connector gets 20 mm of straight departure;
the connecting segment gets 20 mm extra length for slack/bends. The resulting
allowance must be ≤145 mm for the nominal 150 mm cables. Cable intersections
are checked with 3 mm cable radius and 6 mm connector-departure radius.

These are **paper fit checks**. They do not qualify actual cable bend radii,
plug/boot dimensions, latch access, new printed posts or braces, frame joints,
wind stiffness, tolerances, or printer fit. The current v5's qualified routed
cable model differs from this common straight-segment screening model; compare
candidates using the same model, not against that different v5 route length.
The old ring fails this new frame/cable screen and is a reference only.

## Acoustic experiment

The existing finite-waveform harness is reused without modification. It models
48 kHz PCM, speed of sound 343 m/s, one stationary far-field source, uniformly
random directions over the **upper hemisphere**, and independent band-limited
Gaussian noise at each microphone. Whole-call conventional energy SRP searches
the fixed 2–10.5 kHz analysis band. The estimator receives neither the true
direction nor the call's occupied frequency band.

Every population contains exactly 20% of each user-specified class:

| Class | Waveform | Duration |
|---|---|---|
| Double upsweep | One bird, two voices with independent starts, equal energy, upward 0.75–1.25 kHz sweeps that stay within 5.5–8 kHz | 50–300 ms |
| Single upsweep | One upward sweep within the same frequency and sweep-distance ranges | 50–300 ms |
| Sibilant | Quivering between frequencies 562.5–937.5 Hz apart within 5–10 kHz; 30–150 Hz modulation | 50–300 ms |
| Thrush upsweep | 1.125–1.5 kHz upward sweep within 2.5–4 kHz | 250–700 ms |
| Thrush steady | A steady center frequency within 3–4 kHz | 250–700 ms |

The same call, source direction, and eight noise streams are used for every
layout at a given SNR. The selection screen uses 80 calls at −15, −10 and 0 dB.
Four alternatives were chosen on weak-call large-error rate and moderate-call
precision, with both random and deliberate designs represented. The widest
deliberate corner layout was additionally prespecified as a contrast before
examining holdout outcomes. The current split and old ring are references.

Final evaluation uses fresh, disjoint random seeds at −20, −15, −10 and 0 dB,
starting at 1,280 calls per SNR. Indexed RNG streams permit exact matched
population extensions. Source, catalog, geometry and call-model fingerprints
guard resume operations. Writes are atomic; completion and equal class counts
are validated before analysis. No selection-screen calls enter final intervals.

The primary summaries are 95th-percentile bearing error and fraction of calls
with ≥20° bearing error. The latter measures large errors, not a direct
classification of every error as a competing lobe. Wilson intervals describe
individual rates; 1,000 stratified paired whole-call bootstrap replicates
describe percentile uncertainty and differences from the current layout.
Zero-event bootstrap intervals can degenerate; retain Wilson upper bounds.
Intervals are nominal, per comparison; there is no multiple-comparison or
optional-stopping correction. They describe Monte Carlo uncertainty rather
than guaranteeing the same coverage after adaptive stopping.

Sampling stability is tested against half-to-full population changes and
independent-seed agreement, separately for the mixture and every class. The
criteria are inherited from the prior study and written into convergence.json.
These are descriptive stability checks, not distribution-free guarantees.
Numerical checks compare a finer grid/more local maxima, denser correlation
interpolation, and direct uncompressed frequency steering. A further targeted
dense-grid audit checks the worst observed calls and near-horizon cases.

A separate, matched narrowband comparison samples 3–10 kHz and direction,
with endpoint probes, adaptive sampling, checks by 1 kHz frequency bin, and a
finer-search audit. Its competitor strength and connected half-power beam
diameter help explain the results. Beam diameter is **not** bearing error;
competitor exceedance is **not** a noisy-call failure probability.

An additional deterministic diagnostic checks all five call classes at eight
off-grid horizon directions and zenith, without noise. These 315 checks do not
enter probability estimates or the bootstrap population.

## Reproduction and outputs

Run from the repository root with NumPy available and one BLAS thread:

```sh
export OPENBLAS_NUM_THREADS=1
python3 analysis/full-width-search/search.py generate
python3 analysis/full-width-search/search.py screen --samples 8
python3 analysis/full-width-search/search.py select
python3 analysis/full-width-search/search.py final --samples 128
python3 analysis/full-width-search/extend_contrast.py
python3 analysis/full-width-search/stabilize.py --ceiling 512
python3 analysis/full-width-search/assess.py stats
python3 analysis/full-width-search/assess.py audit
python3 analysis/full-width-search/directions.py
python3 analysis/full-width-search/boundary.py
python3 analysis/full-width-search/assess.py narrowband
python3 analysis/full-width-search/extend_narrowband.py --minimum-common-samples 2048
python3 analysis/full-width-search/report.py
python3 analysis/full-width-search/validate.py
```

Matplotlib is needed only for report.py. The locally installed temporary plotting
dependency directory is optional; a normal Matplotlib installation also works.
extend_narrowband.py supports adding the contrast to an already complete,
validated six-layout narrowband report; it reuses only matching inputs.
stabilize.py saves every convergence stage and extends only unsettled SNRs. Its
ceiling is explicit; reaching it is not a claim that every percentile settled.

The results directory preserves the candidate catalog, every random attempt,
selection and holdout scenarios, convergence and numerical audits, bootstrap
assessment, CSV summaries, narrowband results, standalone figures, and an
interactive index.html. The viewer exposes proposal geometry and aggregate
results; its plots distinguish the selection screen from independent outcomes.
target-positions.csv preserves target acoustic inlet coordinates, board yaws,
and provisional port assignments from the common paper model. These are design
targets, not a statement of printing or assembly accuracy. The direction-sector
figure is exploratory; the source JSON retains its paired uncertainty intervals.

The model excludes channel calibration errors, response differences, finite
distance, source motion, wind noise, reflections, enclosure and bracket
scattering, and structural vibration. Any recommended geometry still needs a
new mechanically qualified fixture and measured channel/position calibration.
