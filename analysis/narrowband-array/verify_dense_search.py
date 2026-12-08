#!/usr/bin/env python3
"""Check coarse peak detection against independent dense-mesh seed detection.

The phase-response function and local optimizer are deliberately shared. This
checks mesh/local-maximum/connected-component logic, not all model arithmetic.
"""
import argparse
from collections import deque
import json
from pathlib import Path
import time

import numpy as np

from narrowband import (HemisphereSearch, angle_deg, power_response,
                        sample_scenarios, unit_direction)


AZIMUTH = np.arange(360.)
ELEVATION = np.arange(91.)
DENSE_GRID = unit_direction(AZIMUTH[None, :], ELEVATION[:, None])
DENSE_VECTORS = DENSE_GRID.reshape(-1, 3)


def dense_assess(positions, source, frequency):
    refiner = HemisphereSearch(positions, 1, refine_top=32)
    values = power_response(positions, source, DENSE_VECTORS, frequency).reshape(91, 360)
    flags = np.ones_like(values, dtype=bool)
    strict = np.zeros_like(flags)
    # Independent indexed-neighbor implementation: periodic azimuth, hard
    # hemisphere boundary, and one zenith vertex adjacent to the ENTIRE ring.
    for rowstep in (-1, 0, 1):
        rowindices = np.clip(np.arange(91)+rowstep, 0, 90)
        for colstep in (-1, 0, 1):
            if rowstep == colstep == 0:
                continue
            other = values[rowindices[:, None], (np.arange(360)[None, :]+colstep) % 360]
            flags &= values >= other-1e-13
            strict |= values > other+1e-13
    flags &= strict
    pole = values[-1, 0]
    flags[-1] = False
    if pole >= values[-2].max()-1e-13 and np.any(pole > values[-2]+1e-13):
        flags[-1, 0] = True

    mask = values >= .5
    sourceaz = np.rad2deg(np.arctan2(source[1], source[0])) % 360
    sourceel = np.rad2deg(np.arcsin(np.clip(source[2], -1, 1)))
    row, col = int(round(sourceel)), int(round(sourceaz)) % 360
    seen = np.zeros_like(flags)
    queue = deque()
    if mask[row, col]:
        seen[row, col] = True
        queue.append((row, col))
    while queue:
        rr, cc = queue.popleft()
        for r, c in ((rr, (cc-1) % 360), (rr, (cc+1) % 360), (rr-1, cc), (rr+1, cc)):
            if 0 <= r <= 90 and mask[r, c] and not seen[r, c]:
                seen[r, c] = True
                queue.append((r, c))

    indexes = np.flatnonzero((flags & ~seen).ravel())
    candidates = []
    for index in indexes[np.argsort(values.ravel()[indexes])[::-1]][:32]:
        point, power = refiner.refine(source, frequency, DENSE_VECTORS[index])
        azp = np.rad2deg(np.arctan2(point[1], point[0])) % 360
        elp = np.rad2deg(np.arcsin(np.clip(point[2], -1, 1)))
        if seen[int(round(elp)), int(round(azp)) % 360] or float(angle_deg(point, source)) < .1:
            continue
        candidates.append((power, int(index), point))
    merged = int((flags & seen).sum())
    if not candidates:
        return None, None, merged, bool(seen.any())
    _, index, point = max(candidates, key=lambda item: item[0])
    return float(10*np.log10(values.ravel()[index])), point, merged, bool(seen.any())


def run_check():
    rng = np.random.default_rng(87923)
    geometries = {
        'irregular_sparse': rng.uniform([-85, -85, 0], [85, 85, 55], (8, 3)),
        'irregular_compact': rng.uniform([-18, -18, 0], [18, 18, 24], (8, 3)),
    }
    cases = []
    start = time.perf_counter()
    for name, positions in geometries.items():
        coarse = HemisphereSearch(positions, 3, refine_top=16)
        scenarios = sample_scenarios(12, 3467)[:12]
        scenarios += [
            {'source': unit_direction(0, 90), 'frequency_hz': 10000},
            {'source': unit_direction(127, 0), 'frequency_hz': 10000},
            {'source': unit_direction(241.4, 89.6), 'frequency_hz': 3000},
        ]
        for scenario in scenarios:
            source = np.asarray(scenario['source'])
            frequency = scenario['frequency_hz']
            actual = coarse.assess(source, frequency)
            expected, point, merged, resolved = dense_assess(positions, source, frequency)
            deficit = expected-actual['competitor_db'] if expected is not None and actual['competitor_db'] is not None else None
            refined = None
            if point is not None:
                # Same local optimizer: compare independent seeds, not optimizer arithmetic.
                _, value = coarse.refine(source, frequency, point)
                refined = float(10*np.log10(value))
            cases.append({
                'geometry': name, 'frequency_hz': frequency, 'source': source.tolist(),
                'coarse_competitor_db': actual['competitor_db'],
                'dense_1deg_competitor_db': expected,
                'dense_seed_refined_competitor_db': refined,
                'coarse_deficit_vs_dense_db': deficit,
                'coarse_deficit_vs_dense_refined_db': refined-actual['competitor_db'] if refined is not None and actual['competitor_db'] is not None else None,
                'dense_merged_local_maxima': merged,
                'coarse_merged_local_maxima': len(actual['merged_half_power_local_peaks_grid']),
                'dense_main_lobe_resolved': resolved,
                'coarse_main_lobe_resolved': actual['main_lobe_grid_resolved'],
            })
    deficits = [r['coarse_deficit_vs_dense_refined_db'] for r in cases if r['coarse_deficit_vs_dense_refined_db'] is not None]
    missed = [r for r in cases if r['dense_1deg_competitor_db'] is not None and r['coarse_competitor_db'] is None]
    extra = [r for r in cases if r['dense_1deg_competitor_db'] is None and r['coarse_competitor_db'] is not None]
    summary = {
        'cases': len(cases), 'max_refined_deficit_db': max(deficits),
        'max_absolute_refined_peak_difference_db': max(map(abs, deficits)),
        'missed_competitor_cases': missed, 'extra_competitor_cases': extra,
        'passed': not missed and not extra and max(map(abs, deficits)) <= .15,
    }
    return {
        'provenance': {'geometry_seed': 87923, 'scenario_seed': 3467,
                       'coarse_grid_deg': 3, 'dense_grid_deg': 1,
                       'coarse_refine_top': 16, 'dense_refine_top': 32,
                       'independent': 'Dense indexed neighbor detection and connected-component traversal',
                       'shared': 'Phase response, source sampling and local refinement'},
        'geometries': {name: p.tolist() for name, p in geometries.items()},
        'cases': cases, 'summary': summary,
        'elapsed_seconds': time.perf_counter()-start,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, default=Path(__file__).parent/'results/independent-dense-search-check.json')
    args = parser.parse_args()
    result = run_check()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, allow_nan=False)+'\n')
    print(json.dumps(result['summary'], indent=2))
    if not result['summary']['passed']:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
