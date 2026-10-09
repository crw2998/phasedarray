# Noisy surface-mass loss pilot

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
```

Two CPU processes may partition optimization/capture using `--worker 0` or
`--worker 1`, with `--workers 2`; merge capture with `--workers 2 --merge`.
`normalize_records.py` relocates copied seed diagnostics under
`starting_layout_context`, so previous analytical scores cannot be mistaken
for measurements of the new geometry. It preserves every coordinate and
all new pilot diagnostics, recording the original optimizer-record hash.
