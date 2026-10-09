# Longer full-data geometry refinements

In progress. Eight promising poses receive up to three longer constrained
refinements on the frozen 3,000 training calls, with two noise realizations
and explicit −18 dB stress. Each round allows 100 iterations, uses 4,096
directions, and rebuilds the feasible movement corridor. The tolerance is
ten times tighter than the previous search.

The old `mass-04` stays fixed as the benchmark. The candidate starts include
that pose, `mass-06`, `mass-07`, `mass-53`, both refined hyperparameter poses,
and the promising `mass-56` and `mass-09`. All are refined using the same
temperature, tail charge and SNR weights. Two come from global random starts;
their initial acoustic arrangements differ substantially from the bank layouts.

All eight retained poses and two references will receive 6,000 fresh matched
calls at each of −10, −15 and −18 dB. No test-screen selection precedes that
comparison. A balanced precision score compares the geometric mean of p95
error ratios at −10 and −15 dB against old `mass-04`; per-level precision,
large-error rates and −18 dB severity are also reported. Statistical claims
about that primary score account for comparison of eight candidates.

The aim is several distinct competitive geometries for later selection on
mechanical properties. An acoustic score improvement does not qualify printed
supports, acoustic scattering or real curved cable paths. Previous studies,
hardware and fixture CAD are preserved.

Run the corrected continuation and evaluation from this directory with
NumPy/SciPy available (the original eight continuation records are saved):

```sh
OPENBLAS_NUM_THREADS=1 PYTHONPATH=/tmp/gradient-scipy python3 guarded_pipeline.py
```

Completed rounds and interrupted-stage checkpoints are resumable. Large
deterministic training correlations reuse the previous cache outside Git.
The frozen protocol is in `results/plan.json`.

A geometry-only diagnostic subsequently found that closed corridor boundaries
can pass the optimizer while strict collision checks reject contact or floating
point violations at that boundary. The returned poses remained valid, but
some improved trial poses were rejected. The correction in `guarded.py`
requires a positive 0.0001 mm interior clearance and keeps all strict physical
predicates. Its projection also respects the XYZ and local movement bounds.
Eight recorded boundary trials all passed the original strict screen after
submicron corrections. The correction is qualified in `test_guarded.py`.

Final extra refinements use the same 3,000 calls, losses and gradients, with
up to two further 100-iteration rounds per pose. A guarded protocol is frozen
in `results/guarded/plan.json` before any fresh test calls are captured.
The fresh comparison uses the guarded final poses. The old benchmark and
statistical criteria remain fixed. Original continuation records are retained.

After one static worker completed its four candidates, the remaining three
were redistributed across both cores using `rebalance.py`. The scientific
inputs and stopping criteria are unchanged. The active round resumed from
its saved best feasible point under the existing interruption rule; its trace
retains the pre-interruption history. `results/scheduling-amendment.json`
binds the archived checkpoint and replacement scheduler. This interrupted
stage can exceed its original iteration budget.
