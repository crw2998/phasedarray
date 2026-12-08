"""Deterministic, differentiable array losses for fixed calls and directions.

Coordinates are acoustic centres in mm, supplied as (8,3) or a 24-vector.
The CRB is a local bound, not an estimate of wrong-lobe probability.
"""
import numpy as np

SPEED = 343.0
BANDWIDTH = 8500.0  # Existing 2--10.5 kHz analysis band.


def positions(vector):
    p = np.asarray(vector, dtype=float)
    if p.size != 24 or not np.all(np.isfinite(p)):
        raise ValueError('Supply eight finite XYZ acoustic centres in mm')
    return p.reshape(8, 3)


def tangent_basis(source):
    u = np.asarray(source, dtype=float)
    if u.shape != (3,) or not np.isclose(np.linalg.norm(u), 1):
        raise ValueError('Source must be a unit vector')
    axis = np.eye(3)[np.argmin(np.abs(u))]
    a = np.cross(u, axis)
    a /= np.linalg.norm(a)
    return np.column_stack((a, np.cross(u, a)))


def information_scale(duration_s, frequency_second_moment_hz2, snr_db,
                      bandwidth_hz=BANDWIDTH, speed=SPEED):
    """White in-band noise, active-call RMS SNR; unknown common waveform.

    Real two-sided noise PSD = noise_variance / (2 * bandwidth).
    J = kappa T' G T, with G in metres squared.
    """
    if duration_s <= 0 or frequency_second_moment_hz2 <= 0 or bandwidth_hz <= 0:
        raise ValueError('Duration, frequency moment and bandwidth must be positive')
    return (8 * np.pi**2 * bandwidth_hz * duration_s * 10**(snr_db / 10)
            * frequency_second_moment_hz2 / speed**2)


def local_loss(vector, calls, snr_db=-10.0, model='crb'):
    """Mean tangent-plane local variance trace in rad^2 and gradient per mm.

    Each call supplies source, duration_s and frequency_second_moment_hz2.
    Equal row weighting; the caller controls the call/direction prior.
    A singular tangent information matrix has infinite loss, never a pseudoinverse.
    model='srp-local' includes SRP noise-noise gradient variance, using the
    specified observation duration and an ideal independent-frequency model.
    This is a local asymptotic approximation, not a lower bound or global MSE.
    """
    if not calls:
        raise ValueError('A nonempty fixed dataset is required')
    if model not in ('crb', 'srp-local'):
        raise ValueError('Choose crb or srp-local')
    p = positions(vector)
    q = (p - p.mean(axis=0)) / 1000.0
    g = q.T @ q
    values, gradient = [], np.zeros((8, 3))
    for call in calls:
        t = tangent_basis(call['source'])
        b = t.T @ g @ t
        eigen = np.linalg.eigvalsh(b)
        if eigen[0] <= max(eigen[-1], 1e-30) * 1e-12:
            return float('inf'), np.full(24, np.nan), np.full(len(calls), np.inf)
        inv = np.linalg.inv(b)
        kappa = information_scale(call['duration_s'], call['frequency_second_moment_hz2'], snr_db)
        multiplier = 1.0
        if model == 'srp-local':
            record = call['observation_duration_s']
            if record < call['duration_s']:
                raise ValueError('Observation duration must include the call')
            band_second_moment = (10500.0**3 - 2000.0**3) / (3 * BANDWIDTH)
            multiplier += (record / call['duration_s'] * band_second_moment
                           / (8 * 10**(snr_db / 10) * call['frequency_second_moment_hz2']))
        values.append(multiplier * np.trace(inv) / kappa)
        gradient += -2 * multiplier * q @ t @ inv @ inv @ t.T / (kappa * 1000)
    return float(np.mean(values)), (gradient / len(calls)).ravel(), np.asarray(values)


def hemisphere_grid(step_deg=5.0):
    if step_deg <= 0 or step_deg > 90:
        raise ValueError('Grid spacing must be in (0,90] degrees')
    az, el = np.meshgrid(np.arange(0, 360, step_deg), np.arange(0, 90, step_deg))
    az, el = np.deg2rad(az.ravel()), np.deg2rad(el.ravel())
    return np.vstack((np.column_stack((np.cos(el)*np.cos(az), np.cos(el)*np.sin(az), np.sin(el))),
                      [0, 0, 1]))


def coherence(vector, source, candidates, frequencies_hz, energy_weights, gradient=False):
    """Spectrum-weighted noiseless normalized energy-SRP response, and d/d mm.

    Exact for the supplied frequency quadrature, equal mic gains and far field.
    Candidate directions and weights must be held fixed during optimization.
    """
    p = positions(vector) / 1000
    u = np.asarray(source, dtype=float)
    v = np.asarray(candidates, dtype=float)
    f, w = np.asarray(frequencies_hz), np.asarray(energy_weights)
    if (v.ndim != 2 or v.shape[1] != 3 or u.shape != (3,)
            or not np.isclose(np.linalg.norm(u), 1)
            or not np.allclose(np.linalg.norm(v, axis=1), 1)
            or f.ndim != 1 or w.shape != f.shape or not len(f)
            or not np.all(np.isfinite(f)) or np.any(f < 0)
            or not np.all(np.isfinite(w)) or np.any(w < 0) or w.sum() <= 0):
        raise ValueError('Invalid directions, frequencies or spectral weights')
    w = w / w.sum()
    delta = u - v
    k = 2 * np.pi * f / SPEED
    z = np.exp(1j * (delta @ p.T)[:, :, None] * k[None, None, :])
    a = z.mean(axis=1)
    score = np.abs(a)**2 @ w
    if not gradient:
        return score
    coefficient = (-2/8 * np.imag(a.conj()[:, None, :] * z)
                   * k[None, None, :] * w[None, None, :]).sum(axis=-1)
    grad = coefficient[:, :, None] * delta[:, None, :] / 1000
    return score, grad


def ambiguity_loss(vector, calls, candidates, exclusion_deg=20.0, temperature=0.02):
    """Smooth upper approximation to each call's worst >=20-degree competitor.

    Mean temperature*logsumexp(score/temperature), plus coordinate gradient.
    It is NOT a failure probability. Unnormalised logsumexp upper-bounds max;
    its bias is at most temperature*log(number of eligible directions).
    """
    if not calls or not 0 < exclusion_deg < 180 or temperature <= 0:
        raise ValueError('Invalid dataset, angular exclusion or temperature')
    values, hard, gradient = [], [], np.zeros((8, 3))
    for call in calls:
        source = np.asarray(call['source'])
        eligible = np.asarray(candidates)[np.asarray(candidates) @ source <= np.cos(np.deg2rad(exclusion_deg))]
        if not len(eligible):
            raise ValueError('No competing directions outside exclusion cone')
        score, grad = coherence(vector, source, eligible, call['frequencies_hz'], call['energy_weights'], True)
        top = score.max()
        weights = np.exp((score - top) / temperature)
        values.append(top + temperature * np.log(weights.sum()))
        gradient += np.einsum('j,jik->ik', weights / weights.sum(), grad)
        hard.append(top)
    return float(np.mean(values)), (gradient / len(calls)).ravel(), np.asarray(hard)
