# Staged noisy-surface geometry search

Training and independent evaluation are complete (2026-10-09). The search found
layouts with better ordinary precision, but did **not** establish fewer large
direction errors at −18 dB. **Keep the current fixture for now.** No hardware
or fixture CAD was changed. The finalist coordinates are saved for further
study, not released as a replacement mechanical design.

## Fresh-call results

The frozen protocol used 60 starts, including 30 independent global random
poses, and 3,000 fixed training calls with two independent noise realizations.
An independent 1,500-call screen chose three finalists. These and both
references then received **6,000 entirely new matched calls per signal level**.
Across screening and confirmation, 126,000 hard-peak direction estimates were
saved. The table below uses only the fresh confirmation population.

| Layout | −10 dB p95 error | −15 dB p95 error | −15 dB errors ≥20° | −18 dB errors ≥20° |
|---|---:|---:|---:|---:|
| Current split | 2.86° | 8.53° | 70/6,000 (1.17%) | 812/6,000 (13.53%) |
| Previous pilot | 2.76° | 8.43° | 59/6,000 (0.98%) | 757/6,000 (12.62%) |
| Random start, `mass-53` | 2.65° | 8.17° | 53/6,000 (0.88%) | 825/6,000 (13.75%) |
| Pilot refined, `mass-04` | 2.47° | 7.48° | 60/6,000 (1.00%) | 811/6,000 (13.52%) |
| Current refined, `mass-06` | 2.47° | 7.54° | 64/6,000 (1.07%) | 804/6,000 (13.40%) |

The pilot and current refinements improve ordinary p95 error by about 13% and
−15 dB p95 error by about 12%. Their individual paired 95% intervals for both
p95 differences exclude zero. The random-start finalist has the lowest
−15 dB large-error count, but its rate difference from current is −0.28
percentage points with a paired interval of **[−0.62, +0.05] percentage points**.
That interval does not establish a reduction in large-error frequency.

At −18 dB, the current-refined finalist's rate difference is −0.13 percentage
points, with a paired interval of **[−1.03, +0.75] percentage points**. All
three finalists fail the predeclared stress noninferiority guard: the upper
paired 95% bound must be no greater than +0.5 percentage points. All pass the
−15 dB rate guard and the ordinary precision guard. Failure of the stress
guard reflects insufficient evidence of noninferiority, not proof of harm.

Screening had suggested a much larger stress benefit for `mass-04`: 232 versus
179 large errors. Fresh confirmation gave **812 versus 811**. The selection
screen is therefore unsuitable as evidence for that benefit. Likewise, the
lowest fitted smooth loss belongs to a hyperparameter variant that did not
advance from the hard-peak screen. A better training proxy is not a guarantee
of better hard-peak reliability.

The random-start finalist reduces −18 dB p95 severity from 86.34° to 80.25°
(paired difference interval [−10.86°, −0.76°]), while its large-error frequency
is slightly higher in this sample. Severity and frequency need separate
consideration. At stress level, short high-frequency calls account for most
large errors: current-layout rates are 18.5% for double upsweeps, 20.4% for
single upsweeps, 22.6% for sibilants, 3.8% for thrush upsweeps and 2.4% for
thrush steady calls. Those are descriptive point estimates, not tested
between-type causal conclusions.

Intervals use 1,000 type-stratified paired bootstrap draws and are individual
nominal 95% intervals, not simultaneous coverage across all comparisons.
There were no ≥20° errors at −10 dB in these 6,000 calls for any layout; this
does not imply zero true risk. Saved assessments retain a nonzero exact
upper bound when no events or no paired discordances are observed. The plot
uses individual Wilson intervals on absolute rates.

![Fresh confirmation performance](results/fresh-comparison.png)

![Finalist acoustic-center positions](results/finalist-layouts.png)

## Training and numerical qualification

The [frozen protocol](results/plan.json) and
[training validation](results/training-validation.json) verify all 82
completed phase jobs, 142 optimizer stages, and exact physical checks.
Only **12 of 142 stages reported solver success**; most reached their finite
budgets. These are completed budgeted runs, not fully converged solutions or
a proven global optimum.

Independent finer direction searches passed on 75 difficult cases, covering
all five layouts, five call types and three signal levels. The largest
estimated-bearing change was 0.029°. Cached surface scores differed from
direct spectral scores by at most 0.000041 in normalized score units.
A balanced 120-noise-realization quadrature audit found at most a 1.21%
per-SNR loss change from 4,096 to 8,192 directions. This is a subset
sensitivity check, not full-dataset quadrature convergence.

The simulation models a single far-field source uniformly distributed over
the upper hemisphere and independent microphone noise band-limited to
2–10.5 kHz. SNR refers to active-call signal RMS relative to each microphone's
band-limited noise RMS. Wind, reverberation, acoustic scattering, microphone
mismatch and position/calibration errors are outside the model.

## Saved artifacts

- [Fresh summary by call type and signal level](results/confirm-summary.csv),
  [screening summary](results/screen-summary.csv) and
  [paired assessment and guards](results/assessment.json).
- [Optimizer stages and solver status](results/training-summary.csv),
  [finer-search audit](results/numerical-audit.json) and
  [quadrature audit](results/quadrature-audit.json).
- Full-precision acoustic-center coordinates, fixed board yaw and controller
  port assignment: [random-start finalist](results/mass-53-coordinates.csv),
  [pilot refinement](results/mass-04-coordinates.csv),
  [current refinement](results/mass-06-coordinates.csv).
- Saved call metadata and every direction estimate:
  [screen](results/screen.json.gz), [confirmation](results/confirm.json.gz).
- [Final source and artifact hash manifest](results/validation.json).

## Method and reproduction

Sixty starts include thirty independent global XYZ/yaw random draws, selected
only for mechanical feasibility in the preceding study. Their original
unoptimized poses are reused. Six reference poses (including the promising
pilot pose) and twenty-four physically feasible random perturbations supply
the other starts. All 24 XYZ coordinates vary; yaw is fixed per starting pose.

The primary objective is the noisy whole-surface squared angular distance plus
a charge for mass at or beyond 20 degrees. T=0.03 and charge=1 rad² are the initial
settings. Independent per-microphone noise is present in the training data.
Per-SNR losses are normalized by the current geometry's loss on the same
population and quadrature, with weights 55% at −15 dB, 25% at −18 dB and
20% at −10 dB. This explicitly stresses −18 dB without letting its larger raw squared errors
overwhelm primary weak-signal performance and ordinary precision.

The broad search uses 150 balanced calls and two noise realizations. Eight
promoted starts train on all 3,000 fixed calls with both noise realizations;
four receive finer 4,096-direction optimization. Nearby temperatures (.02,.05)
and tail charges (.5,2) are tested from the best two, with two additional
full-dataset finalists. Temperature is in absolute normalized-score units;
the softmax mass is not a calibrated posterior probability.

Original finite-waveform correlations are factored by call/noise realization,
with the three SNRs sharing interpolation. Float32 file-backed storage is
streamed in small batches; all computation uses double arithmetic. Tests
qualify this against the pilot's double-cache kernel across all call types,
SNRs and independent noise draws, as well as all 24 gradient coordinates.

Every retained pose passes the existing complete-board, acoustic-clearance,
controller/antenna and conservative 145 mm cable checks. Actual cable bends,
printed supports, scattering, wind, reverberation and calibration error remain
outside this model. This study does not change hardware or fixture CAD.

After training, six candidates and two references undergo a fresh 1,500-call
hard-peak screen at −15, −18 and −10 dB. Three selected candidates and both
references then receive 6,000 entirely new matched calls per SNR. Wrong-direction
rates and their severity are reported separately. Individual paired intervals
qualify differences; they are not simultaneous intervals across all choices.

Run with Python 3, NumPy and SciPy (the current configured SciPy location is
`/tmp/gradient-scipy`):

```sh
OPENBLAS_NUM_THREADS=1 PYTHONPATH=/tmp/gradient-scipy python3 -m unittest test_population -v
OPENBLAS_NUM_THREADS=1 PYTHONPATH=/tmp/gradient-scipy python3 -c 'from protocol import freeze; freeze()'
OPENBLAS_NUM_THREADS=1 PYTHONPATH=/tmp/gradient-scipy python3 supervisor.py train
OPENBLAS_NUM_THREADS=1 PYTHONPATH=/tmp/gradient-scipy python3 pipeline.py capture
OPENBLAS_NUM_THREADS=1 PYTHONPATH=/tmp/gradient-scipy python3 validate.py
```

Completed phase records and captures are resumable. If an optimizer process is
interrupted, its completed stages are retained and the incomplete stage
restarts from its best feasible checkpoint, so an interrupted job can exceed
its nominal iteration budget; traces disclose this. Large deterministic caches
stay outside Git under `/root/workspace/noisy-multistart-cache`.

`train_fast.py` adds a four-entry exact objective memo cache to the preserved
frozen `train.py`. An equivalence test produced identical coordinates, retained
losses, solver iterations and traces. The original protocol, objectives,
gradients and schedule are unchanged. `implementation-amendment.json` records
the qualified implementation and the early restart at saved checkpoints.
Each subsequent optimizer stage also records the actual trainer source hash.
