The array positions can be optimized against a fixed call dataset using a
deterministic analytical loss with gradients in all 24 coordinates. This is a
nonconvex continuous design problem. Fixing the calls removes sampling noise
from the objective; it does not remove the spatial phase ambiguities.

`loss.py` supplies two local angular losses and a separate smooth ambiguity
surrogate. The evaluator reconstructs the same fixed calls and source directions
from the completed full-width study. It leaves that study and the fixture models
unchanged. No new geometry has been optimized or qualified for printing.

The numerical findings are in `results/summary.csv` and
`results/assessment.json`. `results/local-loss-comparison.png` compares the
analytical local losses against actual RMS angular errors on the same 1,280
calls, with exactly 20% of each requested call type. The previous weak-SNR study
used 5,120 calls; this comparison deliberately uses the same 1,280-call prefix
at every SNR. Neither local RMS nor the CRB is the previously reported p95.

The local SRP approximation is useful when estimates remain near the true
direction. At -10 dB it predicts approximately 1.50 degrees RMS for the current
array and 1.41 degrees for the 40% X stretch; the corresponding simulated RMS
errors are 1.47 and 1.32 degrees. At 0 dB, the analytical and simulated RMS
agree closely across the seven layouts. It fails when wrong-lobe selections
dominate: at -10 dB the corner layout has an analytical local RMS of 1.35 degrees
but an actual simulated RMS of 3.86 degrees. At -15 dB the approximation
underestimates every layout's total RMS considerably. These are comparisons,
not independent validation of a subsequently optimized layout.

An optimizer should therefore use local accuracy together with an ambiguity
constraint or a separately assessed ambiguity objective. The supplied coarse
ambiguity surrogate is not calibrated to an error probability, and it is not
guaranteed to rank designs correctly at weak SNR. Do not replace the completed
noise simulations with these numbers. If these previously held-out calls are
used to optimize coordinates, they become training data; evaluate finalists
using newly reserved calls and directions.

For a fixed array P (eight rows, XYZ in metres), let Q be P with its centroid
subtracted and let G = Q'Q. For call j, let u_j be its source unit vector and
T_j a 3-by-2 orthonormal tangent basis perpendicular to u_j. This avoids the
azimuth singularity at zenith. In the ideal far-field, equal-gain,
independent-microphone Gaussian model, with unknown common waveform,

    J_j(P) = kappa_j T_j' G T_j
    kappa_j = 8 pi^2 B duration_j rho_j <f^2>_j / c^2
    L_CRB(P) = mean_j trace(J_j(P)^-1).

Here B = 8,500 Hz is the fixed 2--10.5 kHz noise-analysis bandwidth, rho is the
active-call signal power / per-mic in-band noise power, c = 343 m/s, and <f^2>
is the exact spectral-energy-weighted frequency second moment. The real
two-sided noise PSD is noise_variance / (2B). All signal energy is measured
consistently with the prior waveform harness. The result has units radians
squared. Its square root, converted to degrees, is a local angular RMS bound
under regular small-error conditions, not a p95 prediction or a guaranteed
lower bound on a biased estimator's spherical error at low SNR. The upper-
hemisphere boundary introduces additional nonregular behaviour near horizon.

The local SRP approximation also accounts for noise-noise cross-power. For a
positive-frequency bin, use y_f = s_f a_f(u) + n_f with circular complex noise
covariance sigma_f^2 I, M = 8, k_f = 2 pi f / c and the normalized rank-one
steering projector P_f(v) = a_f(v) a_f(v)' / M. With constant noise variance
across the analysis band and C_j = T_j' G T_j, the expected negative score
Hessian and score-gradient covariance at the true direction are

    H = 2 sum_f |s_f|^2 k_f^2 C_j
    V = 2 sum_f k_f^2 (sigma_f^2 |s_f|^2 + sigma_f^4/M) C_j.

The first-order local covariance is H^-1 V H^-1. Converting the sums to an
ideal independent-frequency, rectangular-observation model gives

    Cov_local_SRP = (1 + eta_j) J_j^-1
    eta_j = (observation_duration_j / duration_j)
            * <f^2>_uniform_noise_band / (M rho_j <f^2>_j).

The observation includes the existing 384 guard samples. FFT zero-padding
does not add independent noise observations. This approximation uses flat
stationary noise PSD and is not the exact finite-record, per-channel RMS-
normalized noise model used by the simulation. It excludes false peaks,
large-error nonlinear behaviour, reflections, scattering and calibration
errors. The empirical comparison tests the usefulness of this idealization;
the formulas and their interpretation are our derivation for this model.

The derivative with respect to microphone i's position in metres follows
directly from the small inverse matrices. For the CRB call loss, write
C = T'GT and q_i for the centered position:

    gradient_i trace(J^-1) = -(2/kappa) T C^-2 T' q_i.

Multiply by 1/1000 for coordinates in millimetres. The SRP-local derivative
has the additional position-independent multiplier (1 + eta). No finite
differences, simulated noisy captures, autodiff dependency or direction
search are needed to evaluate these local losses or their gradients.

The global ambiguity surrogate uses each fixed call's spectrum rather than
its centre frequency alone:

    gamma_j(P,u,v) = sum_f w_jf |mean_i exp(i 2 pi f p_i.(u-v)/c)|^2.

It equals the normalized noiseless energy-SRP response for the supplied
frequencies and weights. The true direction has gamma = 1. For fixed competing
directions at least 20 degrees from the true direction, the differentiable
loss is mean_j temperature * logsumexp_v(gamma_j/temperature), with
temperature = 0.02. This upper-approximates the largest sampled competitor
response, with bias at most temperature * log(candidate_count). It can exceed
1 due to smoothing. The reported unsmoothed maxima remain in [0,1]. It is
neither a calibrated posterior nor a failure rate. The 20-degree exclusion
can include a broad main-beam shoulder; it is not proof of a distinct lobe.
Its coordinate derivative is also analytical and finite-difference checked.

This demonstration uses a prespecified 80-call balanced prefix, a fixed
5-degree hemisphere grid and 25 Hz energy-weighted spectral quadrature for
ambiguity. The remaining signal-bin energy is retained, not pruned. The
35 recorded comparisons against full FFT response at sampled directions
have a maximum absolute response discrepancy around 0.000067. This checks
frequency quadrature only; it does not certify the direction grid, rare-event
coverage or the surrogate's statistical relevance. Local losses use the
full 1,280 calls and their exact frequency moments.

Why it is not convex in the 24 positions:

* Even the local loss depends on the quadratic position map G = Q'Q and its
  inverse projections. Convexity of trace(inverse information) in the
  information matrix does not survive an arbitrary position parameterization.
* Competing responses are sums of periodic phase terms. For a simple example,
  four microphones at x = 0 and four at x = d, with an appropriate true/false
  direction pair, give gamma(d) = cos^2(pi d/lambda). It is zero at d = lambda/2
  and 3lambda/2, but one at their midpoint d = lambda: a direct violation of
  the convexity inequality. This illustrates the propagation model, not a
  mechanically feasible eight-board layout.
* Minimum microphone/board spacing, collision avoidance and routing around
  obstacles introduce additional nonconvex constraints.

The local losses are convex functions of G itself: each T'GT is an affine
matrix map, and trace of its inverse is convex on the positive-definite domain.
With fixed calls, the positive coefficients are constants. Thus one can
optimize a 3-by-3 information/scatter matrix over a convex relaxation of the
geometric constraints. Realizing that matrix with eight physically admissible
boards is a separate task. Crucially, G captures only second spatial moments:
arrays with identical G can have different competing lobes. A convex local
matrix relaxation cannot certify the full acoustic design.

There is also a useful convex relaxation when candidate microphone sites are fixed
and continuous measurement weights are optimized. The augmented Fisher
information (including common timing/waveform nuisance parameters) is affine
in those weights. Appropriate information-matrix criteria can then be convex.
Choosing exactly eight sites is discrete, and freely moving the sites is the
original nonconvex problem. A centered scatter matrix with a changing weighted
centroid should not simply be asserted to be affine in the weights.

For continuous coordinate optimization, use constrained multistart gradient
optimization or an evolutionary search followed by gradient refinement,
checking the existing board/cable constraints at each accepted geometry.
Use a Pareto comparison or a specified ambiguity constraint; there is no
universally justified coefficient for adding a radians-squared loss to a
dimensionless coherence score. Acoustic losses are invariant to common
translation, so centroid fixing can remove three flat dimensions if compatible
with the absolute placement constraints. Fixed controller ports still require
checking the absolute physical pose. Do not silently remove global rotation:
a finite direction dataset and the mechanical geometry need not be rotation
invariant. Multiple starts and a fresh evaluation set are necessary; no global
optimum guarantee follows from this method.

To reproduce with the existing NumPy/Matplotlib installation:

    OPENBLAS_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s analysis/analytical-array-loss -p 'test_*.py' -v
    OPENBLAS_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1 python3 analysis/analytical-array-loss/evaluate.py
    MPLCONFIGDIR=/tmp/analytical-array-mpl OPENBLAS_NUM_THREADS=1 PYTHONDONTWRITEBYTECODE=1 python3 analysis/analytical-array-loss/report.py

The local evaluator accepts positions as an 8-by-3 array or a flattened
24-vector. To use the frozen dataset:

    import json
    import numpy as np
    from loss import local_loss, ambiguity_loss, hemisphere_grid
    report = json.load(open('results/assessment.json'))
    calls = report['calls']
    p = np.array(report['layouts']['current-split']['positions_mm']).ravel()
    value, gradient, per_call = local_loss(p, calls, -10, model='srp-local')
    # value: rad^2; gradient: rad^2 per mm, same flattened order as p.

General references supporting the choice and limitations of information-based
design (their noise and source models differ from our fixed synthetic calls):

* [Yang and Scheuing, CRB and optimum sensor arrays for TDOA localization](https://www.iss.uni-stuttgart.de/forschung/publikationen/yang_icassp2005.pdf).
* [Wang et al., comparison of CRB and Barankin array-design criteria](https://jianhua-wang-ens.github.io/assets/pdf/SP-2024-antenna-placement.pdf), illustrating why local CRB design alone can fail below the estimation threshold.
* [Boyd and Vandenberghe, Convex Optimization](https://stanford.edu/~boyd/cvxbook/bv_cvxbook.pdf), section 7.5, for fixed-candidate experimental design and its continuous-weight relaxation.
