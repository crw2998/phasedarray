# Longer full-data geometry refinements

Completed 2026-10-09 UTC. Eight promising arrangements received longer
refinements on all 3,000 training calls, then an independent comparison
against the fixed previous winner and the current split fixture.

**This round did not produce several superior arrangements. None passed
the predeclared test for better balanced −10/−15 dB precision.** None
improved both p95 errors on the fresh dataset. Keep previous mass-04 as the
accuracy reference. Several alternatives remain competitive for mechanical
reasons, with the tradeoffs below.

Long-05 is the only point-estimate win on balanced precision: 0.9948, a
0.52% improvement. Its individual paired 95% interval is [0.9621, 1.0306];
its family-adjusted one-sided upper bound is 1.0411. The gain is uncertain
and small. Its simpler height arrangement is useful, but it also has a rare
large −10 dB error and higher measured −15 dB RMS.

## Fresh-call comparison

Each layout receives the same 6,000 fresh calls at each signal level,
1,200 of each of the five call types. There are 180,000 direction estimates.
The mix, duration rules, randomized sweeps, single-bird double upsweeps and
estimator are unchanged.

Angles below are degrees; failure rates are percentages. The primary score
is the geometric mean of the candidate/reference p95 ratios at −10 and
−15 dB. Lower is better. A confirmed win requires its one-sided bootstrap
upper bound below 1, with Bonferroni adjustment over eight candidates, and
neither p95 more than 5% above the reference. No candidate passes.

| Layout | p95 −10 | p95 −15 | RMS −15 | ≥20° −15 | ≥20° −18 | Primary ratio | Adjusted upper |
|---|---:|---:|---:|---:|---:|---:|---:|
| Current split | 2.871 | 8.970 | 9.725 | 1.050% | 13.550% | — | — |
| Previous mass-04 | 2.478 | 7.542 | 8.285 | 0.950% | 12.967% | 1.0000 | — |
| long-00 | 2.474 | 7.568 | 8.231 | 0.933% | 12.933% | 1.0011 | 1.0085 |
| long-01 | 2.441 | 7.739 | 9.039 | 0.983% | 13.150% | 1.0056 | 1.0602 |
| long-02 | 2.444 | 7.647 | 10.230 | 1.100% | 13.550% | 1.0001 | 1.0429 |
| long-03 | 2.623 | 8.024 | 8.907 | 0.950% | 12.600% | 1.0614 | 1.1186 |
| long-04 | 2.497 | 7.763 | 9.335 | 1.067% | 12.383% | 1.0186 | 1.0687 |
| long-05 | 2.449 | 7.552 | 9.563 | 0.883% | 12.733% | 0.9948 | 1.0411 |
| long-06 | 2.596 | 7.955 | 8.612 | 0.850% | 13.250% | 1.0513 | 1.1103 |
| long-07 | 2.636 | 7.984 | 9.318 | 0.933% | 13.133% | 1.0613 | 1.1174 |

The 10,000 bootstrap draws preserve matching across layouts and both
precision levels, and stratify by call type. Secondary intervals are
individual paired 95% intervals; bootstrap coverage is approximate.
All eight pass the separate −15 dB rate guard allowing +0.5 percentage
points at its individual upper bound. That does not certify equal severity.
Long-02 has higher −15 dB RMS by 1.94° (paired interval [0.21°, 3.62°]).

−18 dB was explicitly stressed in training and reported separately.
Long-04 has the lowest observed ≥20° rate: 743/6,000 versus 778/6,000
for old mass-04. Its difference is −0.583 percentage points, with paired
interval [−1.450, +0.283]; this is not a clear improvement. Its −18 dB
RMS is 29.80° versus 29.94°. Long-05 has 764/6,000 ≥20° errors but
higher −18 dB p95/RMS: 85.84°/30.78° versus 82.29°/29.94°.
No blanket stress veto replaces the ordinary/weak precision comparison.

[Full per-type results](results/confirm-summary.csv) and
[paired intervals and decisions](results/assessment.json) accompany the
[comparison PNG](results/fresh-comparison.png) and
[SVG](results/fresh-comparison.svg). Old04 denotes the fixed previous
winner; numbers 00–07 denote long-00–long-07.

## Mechanical alternatives

Dimensions cover the microphone PCB outlines. Each final pose passes the
existing complete-board, component, controller, antenna, vertical acoustic
access and conservative cable checks. Printed supports, actual bend arcs
and acoustic scattering remain unqualified.

| Layout | PCB union W × D, mm | Approximate acoustic Z, mm | Max cable screen, mm |
|---|---:|---|---:|
| Previous mass-04 | 167.3 × 152.4 | 0, 6.92, 32 | 144.8 |
| long-01 | 167.7 × 150.7 | 0, 14.38, 32 | 145.0 |
| long-02 | 166.1 × 146.2 | 0, 1.93, 32 | 144.2 |
| long-04 | 169.5 × 141.3 | 0, 0.97, 32 | 145.0 |
| long-05 | 171.7 × 139.3 | near 0 and 32 | 144.1 |

Long-05 reduces depth by about 13 mm and is almost a two-plane arrangement:
lower microphones are at 0–0.00113 mm and upper ones at 31.99–32 mm.
It is the most plausible mechanical alternative to investigate first if
its error tradeoff is acceptable. Long-04 reduces depth by about 11 mm,
but one lower microphone has a 0.97 mm offset and its ordinary/weak
precision is slightly worse in this dataset.

Long-01/02 offer modest footprint changes with intermediate heights.
Long-02's RMS deterioration deserves attention despite its similar p95.
Long-00 stays almost identical to the old winner, with at most 0.18 mm
initial movement, so offers little new manufacturing choice. The global
starts remain distinct but have poorer ordinary/weak precision here.

Each results/long-NN-coordinates.csv contains full-precision acoustic-center
XYZ in millimetres, fixed board yaw in degrees and selected controller port.
They share the frame of the corresponding guarded round JSON, which records
the controller bottom-face pose. Use the physical board model to derive
mounting holes from these acoustic centers. Rounded heights above and
JSON clusters within 1 mm are descriptive, not shared mounting planes.
Recheck any snapping or fixture-driven coordinate change. Prototype
measurements will determine actual relative microphone positions.

[Candidate top views](results/candidate-layouts.png) and
[SVG](results/candidate-layouts.svg) color the acoustic height; controller,
connectors, supports and cable bends are omitted. [Geometry properties](results/geometry-properties.json)
include all ten layouts and matched-position distances. The cable model
permits at most 145 mm for nominal 150 mm cables and includes 20 mm connector
departures at both ends plus 20 mm slack/bend allowance. Actual supports
and cable paths still require CAD checks.

## Rare-error counterexample

Long-05 makes a 132.62° error on one −10 dB call: a 57.5 ms sibilant
centered near 9.05 kHz, with frequencies about 698 Hz apart. Every other
layout estimates that same call within 2.35°. This event raises its −10 dB
RMS to 2.10°, versus 1.23° for old mass-04. One event is insufficient to
establish a higher underlying rare-error probability, but its severity
must not disappear behind the p95 statistic.

The finer search changes this incorrect bearing by only 0.0054°.
A post hoc, independent full-frequency calculation locally maximizes in the
correct and rival basins. Long-05 scores 0.64687 near the correct direction
and 0.67333 near the rival. Old mass-04 scores 0.78154 and 0.29958.
The rival beats the nearby correct lobe under exact scoring; the coarse
angular search and cached-score approximation do not explain this failure.
This local diagnostic does not prove global optimality.

[The counterexample](results/strong-call-counterexample.json) is reproducible
with [diagnose.py](diagnose.py). It does not alter training, the holdout,
the estimator or the winning criteria.

The soft whole-surface objective improved without reliably improving fresh
hard-peak accuracy. Long-04 lowers the 4,096-direction training objective
from old mass-04's 0.68032 to 0.64350, yet its fresh balanced p95 ratio is
1.0186. Further work could target competing-peak decisions and rare-error
severity more directly. This round does not prove other starts or
objectives cannot find better arrangements.

## Refinement and verification

The starts, in order, are old mass-04, mass-06, mass-07, mass-53,
hyper-0-1, hyper-0-3, mass-56 and mass-09. **Long-04 is distinct from the
old mass-04 reference.** XYZ coordinates move; yaw stays fixed. Each
start receives up to three rebuilt rounds of 100 SLSQP iterations,
4,096 directions and ten-times tighter tolerance, using the same
3,000 calls/two noise draws. All use temperature 0.03, tail charge 1
and weights 0.55/0.25/0.20 at −15/−18/−10 dB.

A geometry-only diagnostic found closed optimizer boundaries could pass
while strict physical predicates rejected contact or floating-point
violations. All retained poses remained valid, but improved trial poses
could be discarded. Guarded.py adds a positive 0.0001 mm numerical margin,
preserves the strict predicates and respects global/local position bounds.
This numerical guard sits on the existing clearances; it is not a
required manufacturing precision. Three geometry regression tests passed.

All eight then receive up to two extra full-data, 100-iteration guarded
rounds. The correction and protocol were frozen before new test captures.
Long-07 accepted 20 improving valid moves in its first corrected round
and moved up to 4.41 mm. All final solver exits succeed; long-02/03/04/07
meet the guarded retained/endpoint stability criterion. The other four
exhaust the extra-round limit with unchanged best poses and small endpoint
differences. These are local constrained results, not global convergence.

Twenty full-training scores at 4,096/8,192 directions preserve the ranking;
maximum relative change is 0.183%. All 150 difficult-case audits pass:
maximum bearing change 0.0424°, relative exact objective deficit
0.00000252, cached/direct normalized score difference 0.0000443.
[Validation](results/validation.json) binds source files, origins, protocols,
results and physical checks. Earlier trainer/statistical qualification
checks and all three clearance regression tests passed.

The simulator uses whole-event energy-weighted broadband SRP at 48 kHz,
2–10.5 kHz filtering, a 3° grid and 12 refined peaks. It assumes known
call boundaries, one fixed far-field source in the upper hemisphere and
independent Gaussian microphone noise. Wind, reverberation, scattering,
channel mismatch, position uncertainty and calibration error are not
simulated. These are model results, not hardware qualification.

Original studies and continuation records are retained. The active
[guarded protocol](results/guarded/plan.json) supplements the
[original continuation](results/plan.json). A scheduling amendment records
redistribution across both cores and checkpoint resumption. No scientific
input or test criterion changed during the independent comparison.

Run the resumable pipeline from this directory with the study dependencies
available (Python 3.13.5, NumPy 2.2.4, SciPy 1.18.1, Matplotlib 3.11.2 and
a C compiler in this run):

    OPENBLAS_NUM_THREADS=1 PYTHONPATH=/tmp/gradient-scipy python3 guarded_pipeline.py

The wrapper's dependency paths are specific to this VM. The large external
training cache can be regenerated from the saved protocol. After editing
this report, regenerate the manifest with python3 -c 'import report; report.validate()'
using the same dependency environment.
