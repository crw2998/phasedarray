Keep the current split geometry. This round tested 60 starts against 3,000
fixed synthetic calls: six previous layouts, 24 randomized perturbations and
30 independently generated layouts. Both finalists improve typical accuracy
but increase large errors on fresh weak signals. Their coordinate exports
are experimental proposals, not replacements for the existing printable
fixture. No global optimum or full solver convergence is established.

The comparison below uses 3,000 fresh calls with exactly 20% of each requested
type, matched directions and noise, and the unchanged whole-call estimator.

| Layout | −10 dB p95 | −15 dB p95 | −15 dB errors ≥20° | −15 dB RMS |
| --- | ---: | ---: | ---: | ---: |
| Current split | 2.80° | 8.64° | 36/3000 = 1.20% | 9.69° |
| Primary, random start 07 | 2.27° | 7.16° | 61/3000 = 2.03% | 12.20° |
| Secondary, current split perturbation 04 | 2.25° | 7.28° | 59/3000 = 1.97% | 11.56° |

The primary's −10 dB p95 improvement is 0.54°, with a paired 95% interval of
0.39–0.78°. Its −15 dB large-error increase is 0.83 percentage points, with
a paired interval of +0.30 to +1.43 points. That fails the prespecified
requirement to keep the interval's upper endpoint within +0.5 points.
The secondary also has more weak-signal large errors; its comparisons remain
descriptive because it was not the primary hypothesis. The extra failures
concentrate in the three shorter high-frequency call types. Thrush steady
calls improve, but they do not offset the harm across the equal-weight mixture.

All 60 final poses passed the physical checker; 42 passed both competing-
response audits. Those 42 and two references received 52,800 noisy training
estimates. The frozen finalists and references received 40,000 fresh estimates,
including the 1,000-call −20 dB stress subset. All 60 difficult-capture checks,
180 noiseless boundary checks and 60 exact spectral-response checks passed.
These validate the computation, not the field model or the proposed hardware
arrangement. The noiseless ambiguity constraint did not prevent weak-signal
failures, so it should not substitute for the noisy validation.

Sampling stability passed 63 of 96 mixture/per-type/SNR groups. The primary's
−15 dB p95 varies more across seeds than the stated tolerance; weak-signal
failure rates are more stable. Do not claim convergence across every regime.
Only 29 of 180 SLSQP stages reported success; most stopped at their iteration
budget. The primary's last stage and all secondary stages reached that limit.
These are finite-budget refinements of feasible layouts, not proven optima.

The 30 independent layouts draw every microphone's XYZ position and board yaw
afresh across the permitted envelope. They use no reference coordinates,
ring or bank template, or acoustic preselection. Constructive rejection
sampling enforces board clearance, acoustic clearance, unique port assignment
and cable reach; therefore the accepted layouts are not uniformly distributed
over the feasible set. All 24 XYZ coordinates vary during refinement; each
start's eight board yaws remain fixed. The generator seed is 431207, and
`results/starts-60.json` preserves every start and its sampling record.

The call population contains exactly 600 examples of each requested type:
double upsweep, single upsweep, sibilant, thrush upsweep and thrush steady.
A double upsweep is one bird with two simultaneous voices. The first three
types last 50–300 ms; thrush calls last 250–700 ms. Sweep distances vary, using
the unchanged waveform model in `../call-localization/simulate.py`. Source
directions are uniform by area over the upper hemisphere. Training and fresh
evaluation use six disjoint seeds each, giving 3,000 calls in each population.

The objective is the mean analytical local SRP angular mean-square error at
−10 dB per-microphone in-band SNR. Its square root gives local RMS error, not
the 95th percentile or the probability of selecting a wrong direction. The
derivation and its limitations are in
[`../analytical-array-loss/README.md`](../analytical-array-loss/README.md).
Cached full-waveform autocorrelations accelerate the spectral response and
its coordinate gradient without pruning signal bins. Tests compare both
accelerated losses and gradients with independent calculations.

Each start receives three SLSQP stages of up to 60 iterations. A stage limits
each coordinate's change to 12 mm and uses conservative convex corridors for
board and cable clearance. Smooth competing-response constraints cover the
mean and worst tenth of the call population. Candidate directions begin
with the reference and start's strongest peaks, directions just beyond 20°,
and fixed random directions. Each stage adds newly found peaks. The final
5° grid audit allows each mean competing-response statistic to exceed the
current array by at most 0.005. A separate 2.5° grid plus 32 directions around
the 20° boundary checks all 3,000 training calls again. These are sampled
noiseless response checks, not certified bounds on noise-induced failures.
They also count broad beam shoulders beyond 20°, which need not be distinct
lobes. Rejected layouts and solver failures remain in the results.

Whole PCB envelopes must fit within X = ±112 mm and Y = ±78 mm; acoustic Z
lies between 0 and 32 mm. The controller retains the supplied bottom pose.
The cable screen includes 20 mm straight connector departures at both ends,
a joining segment, and 20 mm slack. Its maximum allowance is 145 mm, below
the ordered nominal 150 mm harness. This is a geometric allowance, not
qualification of actual boots, bend radii or printed mounts. Every accepted
point also passes the independent physical checker.

All physically and acoustically admissible optimized layouts compete on a
600-call training prefix with matched noise at −15 and −10 dB. The primary
has the smallest −10 dB 95th-percentile error among layouts whose −15 dB
rate of errors ≥20° is no more than 0.5 percentage points above the current
array. The secondary is the next eligible layout, or a weak-signal contrast
when only one qualifies. Selection is frozen before evaluating fresh calls.
The current array and previous X stretch accompany both finalists.

Fresh evaluation uses all 3,000 heldout calls at −15, −10 and 0 dB, plus a
balanced 1,000-call subset at −20 dB. Calls, source directions and channel
noise match across layouts and SNRs. The estimator remains the previous
whole-call energy SRP implementation: 48 kHz PCM, 2–10.5 kHz analysis band,
3° search grid, 12 refined maxima, 4096 frequency bins and eightfold lag
interpolation. It does not receive the true source direction or waveform.
Matched, type-stratified bootstrap intervals quantify differences in p95,
RMS and the rate of errors ≥20°. The primary should improve −10 dB p95 and
keep the upper −15 dB rate-difference interval within +0.5 percentage points.
Independent-seed and half-population comparisons assess sampling stability.
Intervals for secondary and per-type comparisons are descriptive and do not
provide simultaneous coverage across all comparisons.
Absolute error-rate bounds use Wilson intervals. The stored bootstrap rate
interval can collapse to zero when no errors are observed; this does not
establish zero risk. Paired comparisons with no observed discordances use
an exact upper bound on unseen discordances rather than a zero-width interval.

Independent numerical checks reconstruct 15 difficult captures per final
layout with a 1° grid, 32 refined maxima, 8192 frequency bins and sixteenfold
interpolation, then compare full-frequency steering scores. Noiseless
horizon and zenith checks cover all five call types, and exact spectral
response comparisons check the training cache at the final poses. The
model assumes one far-field source and independent microphone noise. It
does not include fixture scattering, reflections, wind or calibration errors.

The fine-grid audit streams the same cubic interpolation and pair-sum response
through `dense_kernel.c` to reduce memory traffic. `test_native.py` compares
shared-grid and per-call directions against the frozen NumPy evaluator on
several geometries. A C compiler is required; its flags disable floating-point
contraction and do not enable fast-math. The optimization itself uses the
unchanged NumPy implementation.

`results/optimization.json` preserves all starts, stage statuses and histories.
`optimizer-summary.csv` distinguishes physical and acoustic admission from
solver convergence. `screen.json.gz`, `selection.json`, `final.json.gz` and
`assessment.json` preserve selection and the fresh comparison. Coordinate
CSVs retain full precision and controller port assignment. Constraint NPZ
archives share repeated directions without loss; use `constraint_archive.load`
to reconstruct them. `validation.json` records population checks, source hashes
and export checks. Keep these artifacts in the private project repository.

To review the committed round, run `test_core.py` and `validate.py` in an
environment with `requirements.txt` installed. Set `OPENBLAS_NUM_THREADS=1`
and `PYTHONDONTWRITEBYTECODE=1`. Full regeneration requires a separate
checkout with an empty study results directory; the following sequence
assumes that clean state and runs from its repository root:

```sh
python3 analysis/gradient-layout-search/core.py
python3 -m unittest discover -s analysis/gradient-layout-search -p 'test_*.py' -v
python3 analysis/gradient-layout-search/optimize.py
python3 analysis/gradient-layout-search/random_starts.py
python3 analysis/gradient-layout-search/extend.py
python3 analysis/gradient-layout-search/constraint_archive.py
python3 analysis/gradient-layout-search/pipeline.py
```

The first `optimize.py` command establishes the preserved six-start protocol;
`extend.py` expands it to 60 and resumes completed starts. After expansion,
resume with `extend.py`, rather than the six-start command. The archive
watcher may run alongside the optimizer. The pipeline waits for all 60,
then runs the finer audit, training screen, frozen selection, fresh capture,
numerical review, analysis, figures, exports and validation. Checkpoints
refuse changed source or input bindings. Large capture files are compressed
JSON; partition checkpoints are temporary and the merged populations are
the committed artifacts.

The original frozen selection marks two layouts with exactly 8 errors in
600 calls as failing a boundary of 5 + 3 errors, due to floating-point
rounding. `selection-gate-audit.json` corrects those two eligibility flags
using exact integer counts. Neither layout displaces the chosen primary
or secondary. The original selection file remains intact so the fresh
capture source bindings and the timing of selection remain auditable.
