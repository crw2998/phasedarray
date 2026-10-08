"""Freeze existing calls, evaluate analytical losses, compare previous simulations."""
import argparse
import csv
import hashlib
import json
import sys
import time
from pathlib import Path
import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(HERE.parent / 'call-localization'))
from simulate import FS, TYPES, make_call, unit_direction
from loss import ambiguity_loss, coherence, hemisphere_grid, local_loss


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def freeze_calls(rows, samples_per_type_seed, frequency_bin_hz=25.0):
    """Reconstruct the same prior calls; no randomness during loss evaluation."""
    calls = []
    for row in rows:
        seed, sample, ti = map(int, row['id'].split('-'))
        if sample >= samples_per_type_seed:
            continue
        rng = np.random.default_rng(np.random.SeedSequence([seed, sample, ti]))
        spec, freq, mask, meta, _ = make_call(TYPES[ti], rng)
        source = unit_direction(rng.uniform(0, 360), np.rad2deg(np.arcsin(rng.random())))
        if not np.allclose(source, row['source'], rtol=0, atol=1e-14):
            raise ValueError('Fixed source reconstruction differs')
        if meta['active_samples'] != row['active_samples'] or not np.array_equal(meta['spectral_energy_q05_q95_hz'], row['spectral_energy_q05_q95_hz']):
            raise ValueError('Fixed call reconstruction differs')
        energy = np.abs(spec[mask])**2
        freq = freq[mask]
        second = float(np.sum(energy * freq**2) / energy.sum())
        bins = np.floor(freq / frequency_bin_hz).astype(int)
        weights = np.bincount(bins, weights=energy)
        centers = np.bincount(bins, weights=energy * freq)
        valid = weights > 0
        # Preserve every occupied bin; no signal-band pruning.
        calls.append({'id': row['id'], 'type': row['type'], 'source': source.tolist(),
                      'duration_s': meta['duration_s'], 'frequency_second_moment_hz2': second,
                      'observation_duration_s': (meta['active_samples'] + 384) / FS,
                      'frequencies_hz': (centers[valid] / weights[valid]).tolist(),
                      'energy_weights': (weights[valid] / weights.sum()).tolist(),
                      'full_frequencies_hz': freq, 'full_energy_weights': energy / energy.sum()})
    return calls


def main():
    started = time.perf_counter()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--local-samples-per-type-seed', type=int, default=128)
    parser.add_argument('--ambiguity-samples-per-type-seed', type=int, default=8)
    args = parser.parse_args()
    if not 1 <= args.ambiguity_samples_per_type_seed <= args.local_samples_per_type_seed <= 128:
        parser.error('Require 1 <= ambiguity samples <= local samples <= 128')
    source = ROOT / 'analysis/full-width-search/results/final.json'
    previous = json.loads(source.read_text())
    calls = freeze_calls(previous['calls'], args.local_samples_per_type_seed)
    ambiguous = [x for x in calls if int(x['id'].split('-')[1]) < args.ambiguity_samples_per_type_seed]
    grid = hemisphere_grid(5)
    report = {'settings': {'fixed_local_calls': len(calls), 'fixed_ambiguity_calls': len(ambiguous),
              'direction_grid_deg': 5, 'frequency_bin_hz': 25, 'exclusion_deg': 20,
              'temperature': .02, 'snr_db': [-20, -15, -10, 0],
              'noise_model': 'Independent mic Gaussian noise; ideal flat real two-sided PSD, 2--10.5 kHz',
              'local_loss': 'Mean tangent-plane CRB trace; radians squared',
              'srp_local_loss': 'Mean local SRP variance trace, including noise-noise term; radians squared',
              'ambiguity_loss': 'Mean logsumexp of energy-weighted competitor coherence; not error probability'},
              'source_sha256': {str(p.relative_to(ROOT)): digest(p) for p in [source, HERE/'loss.py', Path(__file__).resolve(), HERE.parent/'call-localization/simulate.py']},
              'calls': [{k:v for k,v in c.items() if not k.startswith('full_')} for c in calls],
              'layouts': {}, 'frequency_quadrature_audit': []}
    rows = []
    for name, p in previous['settings']['geometry_positions_mm'].items():
        print('evaluating', name, flush=True)
        q = np.asarray(p) - np.mean(p, axis=0)
        eigen = np.linalg.eigvalsh(q.T @ q)
        entry = {'positions_mm': p, 'scatter_eigenvalues_mm2': eigen.tolist(), 'local': {}}
        for snr in report['settings']['snr_db']:
            value, gradient, individual = local_loss(p, calls, snr)
            srp_value, srp_gradient, _ = local_loss(p, calls, snr, model='srp-local')
            ids = {c['id'] for c in calls}
            measured = [r['error_deg'] for r in previous['scenarios'] if r['geometry'] == name
                        and r['snr_db'] == snr and r['call_id'] in ids]
            record = {'mean_crb_rad2': value, 'rms_crb_deg': float(np.rad2deg(np.sqrt(value))),
                      'gradient_rad2_per_mm': gradient.tolist(),
                      'mean_srp_local_rad2': srp_value,
                      'rms_srp_local_deg': float(np.rad2deg(np.sqrt(srp_value))),
                      'srp_local_gradient_rad2_per_mm': srp_gradient.tolist(),
                      'previous_empirical_rms_deg': float(np.sqrt(np.mean(np.square(measured)))),
                      'previous_empirical_p95_deg': float(np.quantile(measured, .95)),
                      'matched_empirical_samples': len(measured)}
            entry['local'][str(snr)] = record
            rows.append({'layout': name, 'snr_db': snr, **{k:v for k,v in record.items() if 'gradient' not in k}})
        smooth, gradient, hard = ambiguity_loss(p, ambiguous, grid)
        entry['ambiguity'] = {'smooth_loss': smooth, 'gradient_per_mm': gradient.tolist(),
                              'mean_max_coherence': float(hard.mean()), 'p95_max_coherence': float(np.quantile(hard, .95)),
                              'sample_count': len(hard)}
        report['layouts'][name] = entry
        # Compare quadrature with the exact full FFT at fixed directions.
        for call in ambiguous[:5]:
            approx = coherence(p, call['source'], grid[::30], call['frequencies_hz'], call['energy_weights'])
            exact = coherence(p, call['source'], grid[::30], call['full_frequencies_hz'], call['full_energy_weights'])
            report['frequency_quadrature_audit'].append({'layout': name, 'call_id': call['id'],
                       'maximum_absolute_response_error': float(np.max(np.abs(exact - approx)))})
    report['limitations'] = [
        'CRB is a local small-error bound under stated noise assumptions, not total SRP error or p95.',
        'Local SRP variance is an asymptotic analytical approximation; it omits wrong-lobe selections and hemisphere boundary effects.',
        'Noise PSD idealization does not exactly reproduce finite-record noise normalization and padding in the previous simulation.',
        'The coarse fixed-direction ambiguity grid is a surrogate; no convergence or wrong-lobe probability claim.',
        '25 Hz frequency quadrature approximates the exact waveform response; audit records its numerical error.',
        'The local loss averages equal calls; ambiguity uses a smaller prespecified equal-type prefix.',
        'No geometry optimization or updated manufacturing/fixture qualification performed.']
    report['elapsed_seconds'] = time.perf_counter() - started
    out = HERE/'results'
    out.mkdir(exist_ok=True)
    (out/'assessment.json').write_text(json.dumps(report, indent=2, allow_nan=False)+'\n')
    with (out/'summary.csv').open('w') as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader(); writer.writerows(rows)
    print('saved', out, flush=True)


if __name__ == '__main__':
    main()
