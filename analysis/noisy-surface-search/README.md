# Noisy surface-mass loss pilot

The middle-temperature current-start layout (T=0.03, tail charge=1) is the
most balanced candidate in this short pilot, but its weak-signal improvement
is not established. Keep the existing fixture pending a larger experiment.

Fresh confirmation used 3,000 independent matched calls per layout and SNR:

| Layout | -10 dB p95 error | -15 dB RMS error | -15 dB errors >=20 degrees |
| --- | ---: | ---: | ---: |
| Current split | 2.85 degrees | 10.83 degrees | 34/3000 = 1.13% |
| Current start, T=0.10, tail=0 | 4.55 degrees | 8.16 degrees | 40/3000 = 1.33% |
| Previous random start, T=0.10, tail=0 | 2.37 degrees | 10.48 degrees | 44/3000 = 1.47% |
| Current start, T=0.03, tail=1 | 2.71 degrees | 8.63 degrees | 30/3000 = 1.00% |

For the middle-temperature layout versus the current split, the paired
weak-signal rate difference is -0.13 percentage points, with an individual
95% interval of [-0.57, +0.33] percentage points. Its weak RMS difference is
-2.19 degrees, with interval [-4.56, +0.28]; its -10 dB p95 difference is
-0.145 degrees, with interval [-0.315, +0.003]. Those intervals include no
improvement. The -10 dB RMS difference is -0.061 degrees with interval
[-0.114, -0.005], an individual nominal interval among multiple comparisons.

The warmest current-start layout substantially worsens ordinary precision
(-10 dB p95 difference +1.70 degrees, interval [+1.42, +2.02]). Its weak RMS
falls, while the count beyond 20 degrees rises. Squared angular loss can
reward reducing the severity of occasional distant errors while tolerating
more moderately large errors. A surface-mass tail charge has not removed
that tradeoff uniformly across initial geometries.
For example, the warm current-start layout has 40 errors beyond 20 degrees
versus 34 in the current split, but only 12 beyond 45 degrees versus 27.

The screen of all 12 trials supports these pilot-specific findings:

- T=0.01 often gives better ordinary precision than T=0.10, but does not
  consistently improve weak-signal reliability. Its quadrature is also less
  resolved, so these runs do not isolate temperature from numerical effects.
- T=0.10 reduces -18 dB RMS from 30.71 to 27.16 degrees in the current-start
  zero-tail run, and from 31.28 to 27.01 degrees in the random-start zero-tail
  run. Both were selected by the predeclared weak-MSE rule. This favors the
  most difficult -18 dB condition, whose squared errors dominate the average.
- The tail charge helps the current-start T=0.03 screen but is inconsistent
  across starting layouts. Only that middle-temperature/tail combination was
  additionally confirmed; the zero-tail middle-temperature counterpart has
  only the 600-call screen, so a fresh isolated tail-effect claim is unavailable.

Five numerical tests passed, including all 24 coordinate gradients, all five
call types, independently regenerated noise, and exact full-frequency scores.
All 95 difficult hard-peak checks passed: 70 screening checks, 20 primary
confirmation checks and 5 supplemental checks. The largest finer-search
direction change was 0.056 degrees; the largest source-cache score discrepancy
against direct spectral steering was 0.000052 normalized-score units. All
retained poses pass the existing mechanical/cable model.

See [temperature sweep](results/temperature-sweep.png),
[fresh comparison](results/fresh-confirmation.png),
[all screen metrics](results/screen-summary.csv),
[fresh metrics](results/confirm-summary.csv), and
[paired intervals](results/assessment.json). Finalist coordinates are exported
at full precision next to these files; no fixture CAD was changed.

This exploratory study varies temperature and an angular-tail penalty while
optimizing the full noisy SRP surface. It compares the resulting layouts using
the existing hard-peak localization simulator on independently generated calls.
The complete protocol is frozen in `results/plan.json` before capture.

Each training surface uses one of 100 fixed calls, two independent microphone
noise realizations, and three signal levels (-18, -15, -10 dB): 600 equally
weighted conditions. All five user-specified call types have equal weight.
Source waveforms, directions and noise seeds remain fixed; microphone signals
and steering change continuously with all 24 microphone coordinates.

The normalized score excludes direction-independent diagonal microphone energy.
Its noiseless true-direction score is 0.875. Temperature is therefore in fixed,
source-energy-normalized score units, not a posterior probability calibration.
At each equal-solid-angle direction, cost is squared angular distance in radians,
with an optional additional 1 radian-squared charge beyond 20 degrees. The loss
averages this cost over the softmax-weighted entire surface. The stabilizing
maximum inside exponent evaluation merely subtracts a common constant; it does
not select a direction, and the gradient is the exact smooth weighted-sum gradient.

The factorial pilot uses temperatures 0.01, 0.03, 0.10; tail charges 0 and 1;
and two starting layouts: the current split geometry and the previous rejected
gradient-random-07 candidate. All 12 runs have the same finite optimizer budget:
two 18-iteration SLSQP stages on 1,024 then 2,048 quadrature directions. These
are short refinement runs, not converged solutions or a global search.

The existing full-board clearances, acoustic-port clearance, fixed controller
pose, 32 mm height limit, and 145 mm conservative cable-route allowance remain
mandatory. Microphone board yaw is fixed per starting layout. Printed supports,
real curved cable paths and acoustic scattering are not modeled; no fixture
CAD is changed by this study.

Every optimized layout and both starting references are screened using 600
fresh matched calls at -18, -15 and -10 dB. This population is deliberately
exploratory and cannot establish a precise ranking of rare failures. The
lowest weak-signal mean-squared error in each starting family is then frozen
for confirmation on 3,000 additional fresh matched calls at -15 and -10 dB.
Confidence intervals and a finer numerical search audit qualify the results.

Both primary finalists had temperature 0.10 and no tail charge. After that
screen, a fixed middle-temperature representative (current-start, temperature
0.03, tail charge 1) was additionally declared **before any confirmation
results were inspected**. It uses the same 3,000 fresh matched calls. Its
declaration, capture and combined report are separate artifacts; the original
selection and original confirmation remain unchanged. This addition checks a
precision tradeoff not represented by the two warm primary finalists.

Only 2 of 24 optimizer stages reported convergence. One trial (random start,
temperature 0.10, tail charge 1) retained its unchanged seed because no improved
iterate passed the exact mechanical checks within the short iteration budget.
That outcome cannot isolate the effect of the tail charge.

The colder surface quadrature also needs qualification: on a balanced 60-case
subset, the maximum loss change between 4,096 and 8,192 directions was 6.24%
at temperature 0.01, 0.99% at 0.03 and 0.074% at 0.10. The optimizer used fewer
directions. Cold-setting behavior therefore mixes temperature effects with
quadrature and finite-budget effects; no full numerical convergence is claimed.

Large reproducible correlation caches are held outside Git in
`/root/workspace/noisy-surface-cache`; seeds, call metadata, source hashes,
optimized coordinates and individual simulation errors are saved here.

Reproduction (NumPy; SciPy available through the configured Python path):

```sh
python3 -m unittest test_model -v
python3 pilot.py
python3 normalize_records.py
python3 evaluate.py screen
python3 evaluate.py screen --merge
python3 evaluate.py select
python3 evaluate.py confirm
python3 evaluate.py confirm --merge
python3 supplement.py
python3 combine.py
python3 numerics.py quadrature
python3 numerics.py screen
python3 numerics.py confirm
python3 assess.py
python3 figures.py
python3 validate.py
```

Two CPU processes may partition optimization/capture using `--worker 0` or
`--worker 1`, with `--workers 2`; merge capture with `--workers 2 --merge`.
`normalize_records.py` relocates copied seed diagnostics under
`starting_layout_context`, so previous analytical scores cannot be mistaken
for measurements of the new geometry. It preserves every coordinate and
all new pilot diagnostics, recording the original optimizer-record hash.
