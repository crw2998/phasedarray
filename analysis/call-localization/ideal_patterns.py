"""Noiseless main-lobe/competitor metrics for the actual finite synthetic calls."""
import json
import time
import numpy as np
from simulate import HERE, IDS, TYPES, make_call, load_geometries, unit_direction, angle_deg


def main():
    report = json.loads((HERE/'results.json').read_text())
    rows = []
    searches = load_geometries()
    start = time.perf_counter()
    # Balanced 640-case initial population, shared with noisy study; not a fresh draw.
    selected = [m for m in report['calls'] if int(m['id'].split('-')[1]) < 64]
    for index, meta in enumerate(selected):
        seed, sample, ti = map(int, meta['id'].split('-'))
        rng = np.random.default_rng(np.random.SeedSequence([seed, sample, ti]))
        spec, f, mask, generated, _ = make_call(meta['type'], rng)
        source = unit_direction(rng.uniform(0, 360), np.rad2deg(np.arcsin(rng.random())))
        energy = float(np.sum(np.abs(spec)**2))
        for name, search in searches.items():
            channels = spec[None]*np.exp(2j*np.pi*f*(search.positions_m@source/343)[:, None])
            search.set_channels(channels)
            # Diagonal energy + pair cross-energy. Unit true-direction power.
            factor = search.target/energy/64
            powers = .125+search.lag_scores(search.lags)*factor
            true_power = float(.125+search.vector_scores(source)*factor)
            main = search.component(powers.reshape(search.nel, search.naz) >= .5, source)
            area = float(search.weights[main].sum())
            maxima = search.local_maxima(powers)
            outside = [i for i in maxima[np.argsort(powers[maxima])[::-1]] if not main.ravel()[i]][:16]
            competing = []
            if outside:
                points, values = search.refine_points(search.flat[outside])
                for point, value in zip(points, values):
                    row, col = search.nearest_index(point)
                    if not main[row, col] and float(angle_deg(point, source)) > .1:
                        competing.append((float(.125+value*factor), point))
            competing.sort(key=lambda v: v[0], reverse=True)
            competitor = competing[0] if competing else None
            rows.append({'call_id': meta['id'], 'type': meta['type'], 'geometry': name,
                'true_direction_power': true_power, 'source': source.tolist(),
                'competitor_db': float(10*np.log10(max(competitor[0], 1e-15))) if competitor else None,
                'competitor_separation_deg': float(angle_deg(source, competitor[1])) if competitor else None,
                'main_lobe_equivalent_diameter_deg': float(2*np.rad2deg(np.arccos(np.clip(1-area/(2*np.pi), -1, 1)))),
                'main_lobe_grid_resolved': bool(main.any())})
        if (index+1) % 100 == 0: print('ideal calls', index+1, flush=True)
    summaries = {}
    for name in IDS:
        summaries[name] = {}
        for kind in ['mixture']+TYPES:
            selected = [r for r in rows if r['geometry'] == name and (kind == 'mixture' or r['type'] == kind)]
            peaks = np.array([r['competitor_db'] if r['competitor_db'] is not None else -150. for r in selected])
            widths = np.array([r['main_lobe_equivalent_diameter_deg'] for r in selected])
            summaries[name][kind] = {'calls': len(selected), 'competitor_db_p50_p95_max': np.quantile(peaks, [.5, .95, 1]).tolist(),
                'diameter_deg_p50_p95_max': np.quantile(widths, [.5, .95, 1]).tolist(),
                'competitor_ge_minus1dB_fraction': float((peaks >= -1).mean()),
                'unresolved_main_lobe_count': sum(not r['main_lobe_grid_resolved'] for r in selected)}
    data = {'calls': len(rows)//3, 'grid_deg': 3., 'refined_competitors': 16,
            'population_convergence_established': False,
            'max_unit_true_power_error': max(abs(r['true_direction_power']-1) for r in rows),
            'summaries': summaries, 'scenarios': rows, 'elapsed_seconds': time.perf_counter()-start,
            'note': 'Exploratory actual-spectrum beam metrics. Strong peak rate is not failure probability; noisy study audited separately.'}
    (HERE/'ideal-patterns.json').write_text(json.dumps(data, indent=2, allow_nan=False)+'\n')


if __name__ == '__main__': main()
