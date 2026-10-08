"""Verify saved losses, gradients, fixed dataset, provenance and CSV content."""
import csv
import hashlib
import json
from collections import Counter
from pathlib import Path
import numpy as np
from loss import local_loss

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
OUT = HERE/'results'


def main():
    data = json.loads((OUT/'assessment.json').read_text())
    for name, expected in data['source_sha256'].items():
        assert hashlib.sha256((ROOT/name).read_bytes()).hexdigest() == expected, name
    prior = json.loads((ROOT/'analysis/full-width-search/results/final.json').read_text())
    source_calls = {c['id']: c for c in prior['calls']}
    calls = data['calls']
    ids = {c['id'] for c in calls}
    assert len(calls) == len(ids) == data['settings']['fixed_local_calls'] == 1280
    assert set(Counter(c['type'] for c in calls).values()) == {256}
    for c in calls:
        old = source_calls[c['id']]
        assert c['source'] == old['source']
        assert c['duration_s'] == old['duration_s']
        assert c['type'] == old['type']
        assert np.isclose(sum(c['energy_weights']), 1, rtol=0, atol=1e-12)
        second = np.dot(c['energy_weights'], np.square(c['frequencies_hz']))
        residual = c['frequency_second_moment_hz2'] - second
        assert -1e-7 <= residual <= 25**2/4 + 1e-7
    csv_rows = list(csv.DictReader((OUT/'summary.csv').open()))
    assert len(csv_rows) == len(data['layouts'])*4
    lookup = {(r['layout'], int(r['snr_db'])): r for r in csv_rows}
    for name, layout in data['layouts'].items():
        assert layout['positions_mm'] == prior['settings']['geometry_positions_mm'][name]
        for snr in data['settings']['snr_db']:
            record = layout['local'][str(snr)]
            for model, value_key, gradient_key in [
                    ('crb', 'mean_crb_rad2', 'gradient_rad2_per_mm'),
                    ('srp-local', 'mean_srp_local_rad2', 'srp_local_gradient_rad2_per_mm')]:
                value, gradient, _ = local_loss(layout['positions_mm'], calls, snr, model=model)
                np.testing.assert_allclose(value, record[value_key], rtol=1e-12, atol=0)
                np.testing.assert_allclose(gradient, record[gradient_key], rtol=1e-12, atol=1e-15)
            errors = [r['error_deg'] for r in prior['scenarios'] if r['geometry'] == name
                      and r['snr_db'] == snr and r['call_id'] in ids]
            assert len(errors) == record['matched_empirical_samples'] == len(calls)
            np.testing.assert_allclose(np.sqrt(np.mean(np.square(errors))),
                                       record['previous_empirical_rms_deg'], rtol=1e-12)
            np.testing.assert_allclose(np.quantile(errors, .95), record['previous_empirical_p95_deg'], rtol=1e-12)
            row = lookup[(name, snr)]
            for key, value in record.items():
                if 'gradient' not in key:
                    assert np.isclose(float(row[key]), value, rtol=1e-12, atol=0), (name, snr, key)
    assert len(data['frequency_quadrature_audit']) == 35
    result = {'passed': True, 'fixed_calls': len(calls), 'layouts': len(data['layouts']),
              'recomputed_analytical_loss_and_gradient_pairs': len(data['layouts'])*4*2,
              'matched_empirical_groups': len(data['layouts'])*4,
              'maximum_sampled_frequency_quadrature_error': max(
                  a['maximum_absolute_response_error'] for a in data['frequency_quadrature_audit'])}
    (OUT/'validation.json').write_text(json.dumps(result, indent=2)+'\n')
    print(json.dumps(result))


if __name__ == '__main__':
    main()
