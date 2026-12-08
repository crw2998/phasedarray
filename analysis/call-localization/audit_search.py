"""Reconstruct challenging population cases and independently densify search."""
import json
import numpy as np
from simulate import HERE, IDS, CorrelationSearch, make_call, direct_scores, unit_direction, angle_deg, result_binding


def main():
    report = json.loads((HERE/'results.json').read_text())
    call_map = {c['id']: c for c in report['calls']}
    selected = []
    for geometry in IDS:
        for snr in [-20., -15., -10.]:
            rows = [r for r in report['scenarios'] if r['geometry'] == geometry and r['snr_db'] == snr]
            selected += sorted(rows, key=lambda r: r['error_deg'], reverse=True)[:2]
        rows = [r for r in report['scenarios'] if r['geometry'] == geometry and r['snr_db'] == 0.]
        selected += [min(rows, key=lambda r: call_map[r['call_id']]['source'][2]),
                     max(rows, key=lambda r: r['error_deg'])]
    checks = []
    for row in selected:
        seed, sample, ti = map(int, row['call_id'].split('-'))
        meta = call_map[row['call_id']]
        rng = np.random.default_rng(np.random.SeedSequence([seed, sample, ti]))
        spec, f, mask, generated, _ = make_call(meta['type'], rng)
        source = unit_direction(rng.uniform(0, 360), np.rad2deg(np.arcsin(rng.random())))
        np.testing.assert_allclose(source, meta['source'], atol=1e-12)
        nfft = (len(spec)-1)*2
        record_length = generated['active_samples']+384
        noise = np.fft.rfft(rng.normal(size=(8, record_length)), nfft)*mask
        noise /= np.sqrt(np.sum(np.fft.irfft(noise, nfft)**2, axis=1)/record_length)[:, None]
        signal_rms = np.sqrt(np.sum(np.fft.irfft(spec, nfft)**2)/generated['active_samples'])
        search = CorrelationSearch(report['settings']['geometry_positions_mm'][row['geometry']], 1., 32, target=8192, upsample=16)
        channels = spec[None]*np.exp(2j*np.pi*f*(search.positions_m@source/343)[:, None])+noise*signal_rms*10**(-row['snr_db']/20)
        search.set_channels(channels)
        estimate, _, _ = search.estimate()
        scores = direct_scores(search, channels, [row['estimated_direction'], estimate])
        check = {'geometry': row['geometry'], 'call_id': row['call_id'], 'snr_db': row['snr_db'],
            'coarse_error_deg': row['error_deg'], 'fine_error_deg': float(angle_deg(estimate, source)),
            'fine_bearing_change_deg': float(angle_deg(estimate, row['estimated_direction'])),
            'relative_direct_objective_deficit': max(0., float(scores[1]-scores[0]))/max(float(abs(scores).max()), 1.)}
        checks.append(check)
        print(row['geometry'], row['call_id'], row['snr_db'], 'delta', round(check['fine_bearing_change_deg'], 4), flush=True)
    output = {'coarse_grid_deg': 3., 'audit_grid_deg': 1., 'audit_refine_top': 32, 'checks': checks,
              'population_binding_sha256': result_binding(report),
              'passed': all(c['fine_bearing_change_deg'] < .5 and c['relative_direct_objective_deficit'] < .001 for c in checks)}
    (HERE/'search-audit.json').write_text(json.dumps(output, indent=2, allow_nan=False)+'\n')


if __name__ == '__main__': main()
