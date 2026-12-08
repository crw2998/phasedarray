"""Convergence audit, paired comparisons and human-readable outputs."""
import csv
import hashlib
import json
from pathlib import Path
import numpy as np
from simulate import HERE, IDS, TYPES, SNRS, FS, SPEED, make_call, unit_direction, summary, result_binding

LABELS = dict(zip(IDS, ['180 mm ring', '154 mm split banks', '111 mm compact']))
COLORS = dict(zip(IDS, ['#da562d', '#206bc4', '#279465']))


def bootstrap_draws(labels, rng, replicates=1000):
    labels = np.asarray(labels)
    # Hold the user-specified mixture fixed instead of resampling its prevalence.
    parts = []
    for kind in np.unique(labels):
        indices = np.flatnonzero(labels == kind)
        parts.append(indices[rng.integers(0, len(indices), size=(replicates, len(indices)))])
    return np.concatenate(parts, axis=1)


def validate_inputs(report):
    for geometry in IDS:
        current = json.loads((HERE.parent/'geometry-search/results'/f'{geometry}.json').read_text())
        if current['positions_mm'] != report['settings']['geometry_positions_mm'][geometry]:
            raise ValueError(f'Stale geometry result: {geometry}')
    if report['settings']['sample_rate_hz'] != FS or report['settings']['sound_speed_m_s'] != SPEED:
        raise ValueError('Sample rate or sound speed changed')
    ids = set()
    for seed in report['settings']['seeds']:
        for kind in TYPES:
            options = [c for c in report['calls'] if c['seed'] == seed and c['type'] == kind]
            if not options: raise ValueError('Missing call class')
            ids.add(options[0]['id']); ids.add(options[-1]['id'])
    for saved in report['calls']:
        if saved['id'] not in ids: continue
        seed, sample, ti = map(int, saved['id'].split('-'))
        rng = np.random.default_rng(np.random.SeedSequence([seed, sample, ti]))
        _, _, _, generated, _ = make_call(saved['type'], rng)
        for key, value in generated.items():
            if isinstance(value, (str, bool)):
                if saved[key] != value: raise ValueError(f'Call definition changed: {key}')
            elif not np.allclose(saved[key], value, atol=1e-8, rtol=1e-12):
                raise ValueError(f'Call definition changed: {key}')
        direction = unit_direction(rng.uniform(0, 360), np.rad2deg(np.arcsin(rng.random())))
        np.testing.assert_allclose(saved['source'], direction, atol=1e-12)


def convergence(report):
    rows = report['scenarios']
    seeds = report['settings']['seeds']
    groups = []
    for geometry in IDS:
        for snr in SNRS:
            n = report['settings'].get('samples_per_type_per_seed_by_snr', {}).get(str(snr), report['settings']['samples_per_type_per_seed'])
            if n < 4: return {'passed': False, 'reason': 'too few samples for a convergence audit'}
            for kind in ['mixture']+TYPES:
                selected = [r for r in rows if r['geometry'] == geometry and r['snr_db'] == snr
                            and (kind == 'mixture' or r['type'] == kind)]
                expected = n*len(seeds)*(5 if kind == 'mixture' else 1)
                if len(selected) != expected:
                    return {'passed': False, 'reason': 'incomplete population', 'expected_group': expected,
                            'actual_group': len(selected)}
                whole = summary(selected)
                prior = summary([r for r in selected if r['sample'] < n//2])
                separate = [summary([r for r in selected if r['seed'] == s]) for s in seeds]
                # A descriptive stability audit, not a distribution-free bound.
                p95 = whole['error_deg']['p95']
                prior_delta = abs(p95-prior['error_deg']['p95'])
                seed_delta = max(s['error_deg']['p95'] for s in separate)-min(s['error_deg']['p95'] for s in separate)
                p95_limit = max(2. if kind == 'mixture' else 4., p95*(.10 if kind == 'mixture' else .20))
                fractions = whole['large_error']['20']
                previous_fraction = prior['large_error']['20']['fraction']
                seed_rate_span = max(s['large_error']['20']['fraction'] for s in separate)-min(s['large_error']['20']['fraction'] for s in separate)
                half_width = np.diff(fractions['wilson_95_interval'])[0]/2
                passed = (prior_delta <= p95_limit and seed_delta <= p95_limit
                          and abs(fractions['fraction']-previous_fraction) <= (.03 if kind == 'mixture' else .07)
                          and seed_rate_span <= (.07 if kind == 'mixture' else .15)
                          and half_width <= (.04 if kind == 'mixture' else .065))
                groups.append({'geometry': geometry, 'snr_db': snr, 'type': kind, 'samples': len(selected),
                    'passed': bool(passed), 'p95_delta_vs_half_population_deg': prior_delta,
                    'rate_checks_passed': bool(abs(fractions['fraction']-previous_fraction) <= (.03 if kind == 'mixture' else .07)
                        and seed_rate_span <= (.07 if kind == 'mixture' else .15)
                        and half_width <= (.04 if kind == 'mixture' else .065)),
                    'p95_independent_seed_span_deg': seed_delta, 'p95_tolerance_deg': p95_limit,
                    'large_error_fraction_change': abs(fractions['fraction']-previous_fraction),
                    'large_error_seed_span': seed_rate_span, 'large_error_wilson_half_width': float(half_width)})
    numerical = report['numerical_checks']
    numerical_passed = (len(numerical) >= 60 and all(q['relative_direct_objective_deficit'] < .001
                       and q['compression_and_interpolation_relative_error'] < .001
                       and q['fine_bearing_change_deg'] < .5 for q in numerical))
    return {'passed': all(g['passed'] for g in groups) and numerical_passed,
            'rate_checks_passed': all(g['rate_checks_passed'] for g in groups),
            'population_groups_passed': sum(g['passed'] for g in groups),
            'population_groups_total': len(groups), 'numerical_checks_passed': numerical_passed,
            'description': 'Independent seed agreement, half-to-full population change, Wilson uncertainty and finer search agreement.',
            'criteria': {'mixture': {'p95_deg': 'max(2, 10% p95)', 'rate_change': .03, 'rate_seed_span': .07, 'wilson_half_width': .04},
                         'per_type': {'p95_deg': 'max(4, 20% p95)', 'rate_change': .07, 'rate_seed_span': .15, 'wilson_half_width': .065}},
            'groups': groups}


def paired_comparisons(report):
    results = []
    for snr in SNRS:
        for kind in ['mixture']+TYPES:
            selected = [r for r in report['scenarios'] if r['snr_db'] == snr and (kind == 'mixture' or r['type'] == kind)]
            mapping = {(r['call_id'], r['geometry']): r['error_deg'] for r in selected}
            ids = sorted({r['call_id'] for r in selected})
            for other in IDS[1:]:
                a = np.array([mapping[(i, IDS[0])] for i in ids])
                b = np.array([mapping[(i, other)] for i in ids])
                # Paired bootstrap across call IDs, never independently per array.
                rng = np.random.default_rng(75243)
                labels = {r['call_id']: r['type'] for r in selected}
                draws = bootstrap_draws([labels[i] for i in ids], rng)
                delta = (a >= 20).astype(float)-(b >= 20)
                means = delta[draws].mean(axis=1)
                results.append({'snr_db': snr, 'type': kind, 'reference': IDS[0], 'alternative': other,
                    'samples': len(ids), 'mean_error_difference_deg_ring_minus_alternative': float(np.mean(a-b)),
                    'large_error_rate_difference_ring_minus_alternative': float(delta.mean()),
                    'paired_bootstrap_95_interval_rate_difference': np.quantile(means, [.025, .975]).tolist(),
                    'fraction_ring_lower_error': float(np.mean(a < b))})
    return results


def svg_plot(report):
    w, h = 1060, 610
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">',
             '<rect width="100%" height="100%" fill="#fff"/>',
             '<g font-family="sans-serif" fill="#243444">',
             '<text x="40" y="32" font-size="22">One-bird call mixture: whole-event localization</text>',
             '<text x="40" y="56" font-size="13">Equal-weight synthetic calls; independent microphone noise; exact geometry; upper hemisphere</text>']
    for panel, key in enumerate(['p95', 'rate']):
        x0, y0, pw, ph = 65+panel*510, 105, 420, 350
        title = '95th-percentile angular error (log scale)' if key == 'p95' else 'Calls with angular error ≥20°'
        parts.append(f'<text x="{x0}" y="{y0-20}" font-size="16">{title}</text>')
        def xx(snr): return x0+(snr+20)/30*pw
        def yy(value):
            return y0+ph*(1-(np.log10(max(value, .01))+2)/np.log10(18000)) if key == 'p95' else y0+ph*(1-value/.5)
        ticks = [.01, .1, 1, 10, 100] if key == 'p95' else [0, .1, .2, .3, .4, .5]
        for tick in ticks:
            y = yy(tick)
            label = str(tick)+'°' if key == 'p95' else f'{tick:.0%}'
            parts.append(f'<path d="M{x0},{y:.2f} h{pw}" stroke="#ddd"/><text x="{x0-8}" y="{y+4:.2f}" font-size="12" text-anchor="end">{label}</text>')
        for snr in SNRS:
            parts.append(f'<text x="{xx(snr):.2f}" y="{y0+ph+23}" text-anchor="middle" font-size="12">{snr:g}</text>')
        parts.append(f'<text x="{x0+pw/2}" y="{y0+ph+48}" text-anchor="middle" font-size="13">Per-microphone in-band SNR (dB)</text>')
        for geometry in IDS:
            pts = []
            for snr in SNRS:
                data = report['summaries'][geometry][str(snr)]['mixture']
                value = data['error_deg']['p95'] if key == 'p95' else data['large_error']['20']['fraction']
                x, y = xx(snr), yy(value)
                pts.append(f'{x:.2f},{y:.2f}')
                parts.append(f'<circle cx="{x:.2f}" cy="{y:.2f}" r="4" fill="{COLORS[geometry]}"/>')
                if key == 'rate':
                    ci = data['large_error']['20']['wilson_95_interval']
                    parts.append(f'<path d="M{x:.2f},{yy(ci[0]):.2f} V{yy(ci[1]):.2f}" stroke="{COLORS[geometry]}"/>')
                else:
                    ci = data['error_deg']['p95_bootstrap_95_interval']
                    parts.append(f'<path d="M{x:.2f},{yy(ci[0]):.2f} V{yy(ci[1]):.2f}" stroke="{COLORS[geometry]}"/>')
            parts.append(f'<polyline points="{" ".join(pts)}" fill="none" stroke="{COLORS[geometry]}" stroke-width="2"/>')
    for i, geometry in enumerate(IDS):
        x = 65+i*320
        parts.append(f'<rect x="{x}" y="536" width="18" height="5" fill="{COLORS[geometry]}"/><text x="{x+26}" y="543" font-size="14">{LABELS[geometry]}</text>')
    parts.append('<text x="40" y="565" font-size="12">Whiskers: 95% bootstrap intervals for p95; 95% Wilson intervals for large-error rates.</text>')
    parts.append('<text x="40" y="586" font-size="12">Beam width is not angular error. ≥20° is a large-error threshold, not an automatic diagnosis of a false lobe.</text></g></svg>')
    return ''.join(parts)


def main():
    report = json.loads((HERE/'results.json').read_text())
    validate_inputs(report)
    audit = convergence(report)
    dense = json.loads((HERE/'search-audit.json').read_text())
    if dense.get('population_binding_sha256') != result_binding(report):
        raise ValueError('Dense search audit is stale; run audit_search.py again')
    audit['dense_search_audit_passed'] = dense['passed']
    audit['passed'] &= dense['passed']
    report['convergence'] = audit
    report['population_convergence_established'] = audit['passed']
    report['paired_comparisons'] = paired_comparisons(report)
    # Show uncertainty when the p95 falls near a gap between true/false directions.
    for geometry in IDS:
        for snr in SNRS:
            for kind in ['mixture']+TYPES:
                selected = [r for r in report['scenarios'] if r['geometry'] == geometry
                    and r['snr_db'] == snr and (kind == 'mixture' or r['type'] == kind)]
                errors = np.array([r['error_deg'] for r in selected])
                rng = np.random.default_rng(75244)
                draws = bootstrap_draws([r['type'] for r in selected], rng)
                ci = np.quantile(np.quantile(errors[draws], .95, axis=1), [.025, .975]).tolist()
                data = report['summaries'][geometry][str(snr)]
                group = data['mixture'] if kind == 'mixture' else data['types'][kind]
                for metric in group['large_error'].values():
                    metric['wilson_95_interval'] = [max(0., min(1., x)) for x in metric['wilson_95_interval']]
                group['error_deg']['p95_bootstrap_95_interval'] = ci
    report['bootstrap_settings'] = {'replicates': 1000, 'paired_comparison_seed': 75243,
                                    'quantile_interval_seed': 75244, 'stratified_by_call_type': True}
    report['analysis_input_sha256'] = {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(HERE.glob('*.py'))}
    report['geometry_input_sha256'] = {g: hashlib.sha256((HERE.parent/'geometry-search/results'/f'{g}.json').read_bytes()).hexdigest() for g in IDS}
    (HERE/'results.json').write_text(json.dumps(report, indent=2, allow_nan=False)+'\n')
    (HERE/'comparison.svg').write_text(svg_plot(report))
    with (HERE/'summary.csv').open('w', newline='') as f:
        writer = csv.writer(f, lineterminator='\n')
        writer.writerow(['geometry', 'snr_db', 'call_type', 'samples', 'error_p50_deg', 'error_p95_deg', 'error_p99_deg', 'error_p95_bootstrap_low', 'error_p95_bootstrap_high', 'error_ge_20deg_fraction', 'wilson_95_low', 'wilson_95_high'])
        for g in IDS:
            for snr in SNRS:
                data = report['summaries'][g][str(snr)]
                for kind in ['mixture']+TYPES:
                    d = data['mixture'] if kind == 'mixture' else data['types'][kind]
                    writer.writerow([g, snr, kind, d['samples'], *[d['error_deg'][p] for p in ['p50', 'p95', 'p99']],
                                     *d['error_deg']['p95_bootstrap_95_interval'], d['large_error']['20']['fraction'], *d['large_error']['20']['wilson_95_interval']])
    print('convergence', audit['passed'], audit.get('population_groups_passed'), '/', audit.get('population_groups_total'))
    for g in audit.get('groups', []):
        if not g['passed']: print('UNSTABLE', g)


if __name__ == '__main__': main()
