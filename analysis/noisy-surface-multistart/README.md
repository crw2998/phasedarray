# Staged noisy-surface geometry search

Training is complete. Fresh-call evaluation is running. The frozen protocol
is in `results/plan.json`; `results/training-validation.json` verifies all
82 completed phase jobs, 142 optimizer stages, and their physical checks.
Only 12 stages reported solver success; most reached their finite budgets.
Training outcomes are not yet fresh-call evidence or a fixture recommendation.

Sixty starts include thirty independent global XYZ/yaw random draws, selected
only for mechanical feasibility in the preceding study. Their original
unoptimized poses are reused. Six reference poses (including the promising
pilot pose) and twenty-four physically feasible random perturbations supply
the other starts. All24 XYZ coordinates vary; yaw is fixed per starting pose.

The primary objective is the noisy whole-surface squared angular distance plus
a charge for mass beyond20 degrees. T=0.03 and charge=1rad² are the initial
settings. Independent per-microphone noise is present in the training data.
Per-SNR losses are normalized by the current geometry's loss on the same
population and quadrature, with weights55% at−15dB,25% at−18dB and20% at−10dB.
This explicitly stresses−18dB without letting its larger raw squared errors
overwhelm primary weak-signal performance and ordinary precision.

The broad search uses150 balanced calls and two noise realizations. Eight
promoted starts train on all3,000 fixed calls with both noise realizations;
four receive finer4096-direction optimization. Nearby temperatures(.02,.05)
and tail charges(.5,2) are tested from the best two, with two additional
full-dataset finalists. These are finite-budget runs. Optimizer status and
quadrature sensitivity will be reported rather than implying convergence.

Original finite-waveform correlations are factored by call/noise realization,
with the three SNRs sharing interpolation. Float32 file-backed storage is
streamed in small batches; all computation uses double arithmetic. Tests
qualify this against the pilot's double-cache kernel across all call types,
SNRs and independent noise draws, as well as all24 gradient coordinates.

Every retained pose passes the existing complete-board, acoustic-clearance,
controller/antenna and conservative145mm cable checks. Actual cable bends,
printed supports, scattering, wind, reverberation and calibration error remain
outside this model. This study does not change hardware or fixture CAD.

After training, six candidates and two references undergo a fresh1500-call
hard-peak screen at−15,−18 and−10dB. Three selected candidates and both
references then receive6000 entirely new matched calls per SNR. Wrong-direction
rates and their severity are reported separately. Individual paired intervals
qualify differences; they are not simultaneous intervals across all choices.

Run with Python3, NumPy and SciPy (the current configured SciPy location is
`/tmp/gradient-scipy`):

```sh
OPENBLAS_NUM_THREADS=1 PYTHONPATH=/tmp/gradient-scipy python3 -m unittest test_population -v
OPENBLAS_NUM_THREADS=1 PYTHONPATH=/tmp/gradient-scipy python3 -c 'from protocol import freeze; freeze()'
OPENBLAS_NUM_THREADS=1 PYTHONPATH=/tmp/gradient-scipy python3 supervisor.py train
OPENBLAS_NUM_THREADS=1 PYTHONPATH=/tmp/gradient-scipy python3 pipeline.py capture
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
