#!/usr/bin/env python3
"""Reproducible ideal far-field narrowband ambiguity assessment (NumPy only)."""
from __future__ import annotations
import argparse
from collections import deque
import csv
import hashlib
import json
import math
from pathlib import Path
import time
import numpy as np


def load_geometry(path):
    path = Path(path)
    if path.suffix.lower() == '.csv':
        with path.open(newline='') as f:
            rows = list(csv.DictReader(f))
        keys = ('port_x_mm', 'port_y_mm', 'port_z_mm') if rows and 'port_x_mm' in rows[0] else ('x_mm', 'y_mm', 'z_mm')
        value = [[float(row[k]) for k in keys] for row in rows]
    else:
        value = json.loads(path.read_text())
        if isinstance(value, dict):
            value = value['positions_mm']
    return validate_positions(value)


def validate_positions(value):
    positions = np.asarray(value, dtype=float)
    if positions.ndim != 2 or positions.shape[1] != 3 or len(positions) < 2:
        raise ValueError('Expected at least two microphones, shape N x 3, in millimetres')
    if not np.isfinite(positions).all():
        raise ValueError('Coordinates must be finite')
    return positions


def unit_direction(azimuth_deg, elevation_deg):
    az, el = np.deg2rad(azimuth_deg), np.deg2rad(elevation_deg)
    return np.stack(np.broadcast_arrays(np.cos(el)*np.cos(az), np.cos(el)*np.sin(az), np.sin(el)), axis=-1)


def direction_angles(vector):
    return {'azimuth_deg': float(np.rad2deg(np.arctan2(vector[1], vector[0])) % 360),
            'elevation_deg': float(np.rad2deg(np.arcsin(np.clip(vector[2], -1, 1))))}


def angle_deg(a, b):
    return np.rad2deg(np.arccos(np.clip(np.asarray(a) @ np.asarray(b).T, -1, 1)))


def power_response(positions_mm, source, steering, frequency_hz, speed_m_s=343.):
    positions = validate_positions(positions_mm)
    positions = (positions - positions.mean(axis=0)) / 1000
    if frequency_hz <= 0 or speed_m_s <= 0:
        raise ValueError('Frequency and sound speed must be positive')
    phase = (np.asarray(steering) - source) @ positions.T * (2*np.pi*frequency_hz/speed_m_s)
    return np.abs(np.exp(1j*phase).mean(axis=-1))**2


def db(power):
    return float(10*np.log10(max(float(power), 1e-15)))


class HemisphereSearch:
    """Regular angular mesh, periodic azimuth, exact area weights, local refinement."""
    def __init__(self, positions_mm, grid_deg=3., speed_m_s=343., refine_top=16):
        self.positions_mm = validate_positions(positions_mm)
        self.positions_m = (self.positions_mm-self.positions_mm.mean(axis=0))/1000
        if not 0.25 <= grid_deg <= 15:
            raise ValueError('grid_deg must be 0.25..15')
        if speed_m_s <= 0 or refine_top < 1:
            raise ValueError('Sound speed and refinement count must be positive')
        self.speed = speed_m_s
        self.refine_top = refine_top
        self.naz = math.ceil(360/grid_deg)
        self.nel = math.ceil(90/grid_deg)+1
        self.az = np.arange(self.naz)*360/self.naz
        self.el = np.linspace(0, 90, self.nel)
        self.grid = unit_direction(self.az[None, :], self.el[:, None])
        self.flat = self.grid.reshape(-1, 3)
        self.projected = self.flat @ self.positions_m.T
        edges = np.r_[0, (self.el[:-1]+self.el[1:])/2, 90]
        self.weights = (np.diff(np.sin(np.deg2rad(edges)))*2*np.pi/self.naz)[:, None]*np.ones((1, self.naz))
        self.step = max(360/self.naz, 90/(self.nel-1))

    def response(self, source, frequency):
        phase = (self.projected - source @ self.positions_m.T)*(2*np.pi*frequency/self.speed)
        return np.abs(np.exp(1j*phase).mean(axis=1))**2

    def refine(self, source, frequency, start):
        """Eight-direction tangent pattern search, projected onto upper hemisphere."""
        point = np.array(start, dtype=float)
        best = float(power_response(self.positions_mm, source, point, frequency, self.speed))
        step = np.deg2rad(self.step)
        iterations = 0
        while step > np.deg2rad(.0125) and iterations < 192:
            iterations += 1
            axis = np.array([0., 0., 1.]) if abs(point[2]) < .9 else np.array([1., 0., 0.])
            a = np.cross(point, axis); a /= np.linalg.norm(a)
            b = np.cross(point, a)
            phases = np.arange(8)*np.pi/4
            tangents = np.cos(phases)[:, None]*a+np.sin(phases)[:, None]*b
            candidates = np.cos(step)*point+np.sin(step)*tangents
            candidates[:, 2] = np.maximum(candidates[:, 2], 0)
            candidates /= np.linalg.norm(candidates, axis=1)[:, None]
            powers = power_response(self.positions_mm, source, candidates, frequency, self.speed)
            index = int(np.argmax(powers))
            if powers[index] > best+1e-12:
                point, best = candidates[index], float(powers[index])
            else:
                step /= 2
        return point, best

    def nearest_index(self, direction):
        angles = direction_angles(direction)
        row = int(round(angles['elevation_deg']/90*(self.nel-1)))
        col = int(round(angles['azimuth_deg']/360*self.naz)) % self.naz
        return row, col

    def component(self, mask, source):
        """Four-neighbor connected half-power region; north pole is one vertex."""
        row, col = self.nearest_index(source)
        seen = np.zeros_like(mask, dtype=bool)
        if not mask[row, col]:
            # Coarse grids can miss a narrow source peak; flag it, do not invent width.
            return seen
        queue = deque([(row, col)]); seen[row, col] = True
        while queue:
            r, c = queue.popleft()
            neighbors = [(r, (c-1)%self.naz), (r, (c+1)%self.naz)]
            if r: neighbors.append((r-1, c))
            if r+1 < self.nel: neighbors.append((r+1, c))
            for rr, cc in neighbors:
                if mask[rr, cc] and not seen[rr, cc]:
                    seen[rr, cc] = True; queue.append((rr, cc))
        return seen

    def local_maxima(self, powers):
        values = powers.reshape(self.nel, self.naz)
        mask = np.ones_like(values, dtype=bool)
        strict = np.zeros_like(values, dtype=bool)
        for dr in (-1, 0, 1):
            for dc in (-1, 0, 1):
                if dr == dc == 0: continue
                neighbor = np.roll(values, dc, axis=1)
                neighbor = np.concatenate([neighbor[:1], neighbor[:-1]], axis=0) if dr == -1 else np.concatenate([neighbor[1:], neighbor[-1:]], axis=0) if dr == 1 else neighbor
                mask &= values >= neighbor-1e-13
                strict |= values > neighbor+1e-13
        mask &= strict
        # Zenith is ONE physical vertex, adjacent to the entire previous ring.
        # Testing azimuth-local copies admits artificial pole maxima.
        pole = values[-1, 0]
        mask[-1] = False
        if pole >= values[-2].max()-1e-13 and np.any(pole > values[-2]+1e-13):
            mask[-1, 0] = True
        return np.flatnonzero(mask.ravel())

    def assess(self, source, frequency, exclusion_angles=(10., 20., 30.)):
        source = np.asarray(source, dtype=float)
        if source.shape != (3,) or abs(np.linalg.norm(source)-1) > 1e-8 or source[2] < -1e-10:
            raise ValueError('Source must be a unit vector in upper hemisphere')
        if frequency <= 0: raise ValueError('Frequency must be positive')
        powers = self.response(source, frequency)
        half = powers.reshape(self.nel, self.naz) >= .5
        main = self.component(half, source)
        distances = angle_deg(self.flat, source)
        area = float(self.weights[main].sum())
        radius = float(distances[main.ravel()].max()) if main.any() else None
        equivalent_diameter = float(2*np.rad2deg(np.arccos(np.clip(1-area/(2*np.pi), -1, 1))))
        indexes = self.local_maxima(powers)
        indexes = indexes[np.argsort(powers[indexes])[::-1]]
        competing = []
        merged_peaks = []
        used = []
        for index in indexes:
            if len(used) >= self.refine_top: break
            if main.ravel()[index]:
                if float(distances[index]) > self.step*2:
                    merged_peaks.append({'db': db(powers[index]), 'separation_deg': float(distances[index]), 'direction': direction_angles(self.flat[index])})
                continue
            point, value = self.refine(source, frequency, self.flat[index])
            row, col = self.nearest_index(point)
            if main[row, col] or float(angle_deg(point, source)) < .1: continue
            if any(float(angle_deg(point, old)) < .15 for old in used): continue
            used.append(point)
            competing.append((value, point))
        competing.sort(key=lambda item: item[0], reverse=True)
        competitor = competing[0] if competing else None
        distant = {}
        for exclusion in exclusion_angles:
            allowed = distances >= exclusion
            value = float(powers[allowed].max()) if allowed.any() else 0.
            # Include refined local maxima, but retain grid extrema on exclusion boundary.
            for refined, point in competing:
                if float(angle_deg(point, source)) >= exclusion: value = max(value, refined)
            distant[str(int(exclusion))] = db(value)
        return {'frequency_hz': float(frequency), **direction_angles(source),
                'competitor_db': db(competitor[0]) if competitor else None,
                'competitor_separation_deg': float(angle_deg(competitor[1], source)) if competitor else None,
                'competitor_direction': direction_angles(competitor[1]) if competitor else None,
                'connected_half_power_area_sr': area,
                'connected_half_power_hemisphere_fraction': area/(2*np.pi),
                'main_lobe_equivalent_diameter_deg': equivalent_diameter,
                'main_lobe_max_radius_deg': radius,
                'main_lobe_grid_resolved': bool(main.any()),
                'half_power_disconnected_area_sr': float(self.weights[half & ~main].sum()),
                'merged_half_power_local_peaks_grid': merged_peaks,
                'distant_max_db': distant,
                'local_maxima_found': int(len(indexes)), 'local_maxima_refined': len(used)}


def sample_scenarios(samples=256, seed=1, fmin=3000., fmax=10000.):
    """Area-uniform hemisphere, stratified uniform band, plus endpoint probes."""
    if samples < 8 or not 0 < fmin < fmax:
        raise ValueError('Require >=8 samples and 0 < fmin < fmax')
    rng = np.random.default_rng(seed)
    az = rng.uniform(0, 360, samples)
    el = np.rad2deg(np.arcsin(rng.uniform(0, 1, samples)))
    frequencies = fmin+(np.arange(samples)+rng.random(samples))/samples*(fmax-fmin)
    rng.shuffle(frequencies)
    result = [{'source': u.tolist(), 'frequency_hz': float(f), 'kind': 'random'} for u, f in zip(unit_direction(az, el), frequencies)]
    # Deterministic endpoints incl horizon/zenith. Excluded from population statistics.
    for f in (fmin, fmax):
        for azimuth, elevation in ((0, 0), (45, 15), (123, 45), (270, 75), (0, 90)):
            result.append({'source': unit_direction(azimuth, elevation).tolist(), 'frequency_hz': f, 'kind': 'endpoint'})
    return result


def wilson(successes, count):
    if not count: return None
    z = 1.96; p = successes/count
    center = (p+z*z/(2*count))/(1+z*z/count)
    half = z*math.sqrt(p*(1-p)/count+z*z/(4*count*count))/(1+z*z/count)
    return [center-half, center+half]


def metric_summary(values):
    values = np.asarray(values, dtype=float)
    if not len(values): return None
    return {'p50': float(np.median(values)), 'p95': float(np.quantile(values, .95)), 'worst': float(values.max())}


def summarize(rows):
    if not rows: return {'samples': 0}
    competitor = [r['competitor_db'] if r['competitor_db'] is not None else -150. for r in rows]
    result = {'samples': len(rows), 'competing_peak_db': metric_summary(competitor),
              'no_competing_local_maximum_found': sum(r['competitor_db'] is None for r in rows),
              'main_lobe_equivalent_diameter_deg': metric_summary([r['main_lobe_equivalent_diameter_deg'] for r in rows]),
              'main_lobe_max_radius_deg': metric_summary([r['main_lobe_max_radius_deg'] for r in rows if r['main_lobe_max_radius_deg'] is not None]),
              'half_power_hemisphere_fraction': metric_summary([r['connected_half_power_hemisphere_fraction'] for r in rows]),
              'unresolved_main_lobe_samples': sum(not r['main_lobe_grid_resolved'] for r in rows),
              'distant_max_db': {str(a): metric_summary([r['distant_max_db'][str(a)] for r in rows]) for a in (10, 20, 30)}}
    result['competing_peak_exceedance'] = {}
    for limit in (-1, -3, -6):
        count = sum(v >= limit for v in competitor)
        result['competing_peak_exceedance'][str(limit)] = {'fraction': count/len(rows), 'count': count, 'wilson_95_interval': wilson(count, len(rows))}
    result['worst_scenario'] = max(rows, key=lambda r: -150 if r['competitor_db'] is None else r['competitor_db'])
    result['merged_half_power_peak_samples'] = sum(bool(r['merged_half_power_local_peaks_grid']) for r in rows)
    return result


def band_convergence(rows, seeds, samples):
    """Descriptive per-frequency-band stability, independent of pooled criteria."""
    criteria = {'min_samples_per_seed_per_bin': 32, 'p95_change_or_seed_range_db': .6,
                'rate_change_or_seed_range': .15, 'wilson_half_width': .08,
                'width_p95_change_or_seed_range_deg': 10.}
    bins = {}
    by_seed = {seed: [r for r in rows if r['seed']==seed] for seed in seeds}
    for lo in range(3000,10000,1000):
        def in_band(row): return lo <= row['frequency_hz'] < lo+1000
        all_bin = [r for r in rows if in_band(r)]
        current = {str(seed): summarize([r for r in by_seed[seed] if in_band(r)]) for seed in seeds}
        previous = {str(seed): summarize([r for r in by_seed[seed][:samples//2] if in_band(r)]) for seed in seeds}
        available = all(current[str(seed)]['samples'] and previous[str(seed)]['samples'] for seed in seeds)
        if not available:
            bins[f'{lo}-{lo+1000}'] = {'stable': False, 'reason': 'empty_bin_or_prefix', 'per_seed': current, 'previous_prefix': previous}
            continue
        pooled = summarize(all_bin)
        p95_range = float(np.ptp([s['competing_peak_db']['p95'] for s in current.values()]))
        p95_changes = [abs(current[str(seed)]['competing_peak_db']['p95']-previous[str(seed)]['competing_peak_db']['p95']) for seed in seeds]
        width_range = float(np.ptp([s['main_lobe_equivalent_diameter_deg']['p95'] for s in current.values()]))
        width_changes = [abs(current[str(seed)]['main_lobe_equivalent_diameter_deg']['p95']-previous[str(seed)]['main_lobe_equivalent_diameter_deg']['p95']) for seed in seeds]
        rate_ranges = {str(limit): float(np.ptp([s['competing_peak_exceedance'][str(limit)]['fraction'] for s in current.values()])) for limit in (-1,-3,-6)}
        rate_changes = {str(limit): [abs(current[str(seed)]['competing_peak_exceedance'][str(limit)]['fraction']-previous[str(seed)]['competing_peak_exceedance'][str(limit)]['fraction']) for seed in seeds] for limit in (-1,-3,-6)}
        half_widths = {str(limit): (pooled['competing_peak_exceedance'][str(limit)]['wilson_95_interval'][1]-pooled['competing_peak_exceedance'][str(limit)]['wilson_95_interval'][0])/2 for limit in (-1,-3,-6)}
        stable = len(seeds)>=2 and min(s['samples'] for s in current.values())>=32 and p95_range<=.6 and max(p95_changes)<=.6 and width_range<=10 and max(width_changes)<=10 and max(rate_ranges.values())<=.15 and all(max(v)<=.15 for v in rate_changes.values()) and max(half_widths.values())<=.08
        bins[f'{lo}-{lo+1000}'] = {'stable': bool(stable), 'samples': len(all_bin), 'per_seed': current, 'previous_prefix': previous, 'p95_seed_range_db': p95_range, 'p95_last_doubling_changes_db': p95_changes, 'width_p95_seed_range_deg': width_range, 'width_p95_last_doubling_changes_deg': width_changes, 'rate_seed_ranges': rate_ranges, 'rate_last_doubling_changes': rate_changes, 'wilson_half_widths': half_widths}
    return {'stable': all(value['stable'] for value in bins.values()), 'criteria': criteria, 'bins': bins,
            'interpretation': 'Descriptive convergence within each 1 kHz bin; no guarantee for every individual frequency or rare direction.'}


def assess_geometry(positions_mm, samples=256, seeds=(1, 2), grid_deg=3., refine_top=16, speed_m_s=343., search_check_samples=12, include_scenarios=True):
    start = time.perf_counter()
    positions = validate_positions(positions_mm)
    seeds = tuple(int(seed) for seed in seeds)
    if not seeds or len(set(seeds)) != len(seeds): raise ValueError('Seeds must be nonempty and distinct')
    search = HemisphereSearch(positions, grid_deg, speed_m_s, refine_top)
    all_rows, per_seed, convergence = [], {}, {}
    for seed in seeds:
        rows = []
        for scenario in sample_scenarios(samples, seed):
            row = search.assess(scenario['source'], scenario['frequency_hz'])
            row.update(seed=seed, kind=scenario['kind'], source=scenario['source'])
            rows.append(row)
        random = [r for r in rows if r['kind'] == 'random']
        per_seed[str(seed)] = summarize(random)
        levels = []; n = min(32, samples)
        while True:
            levels.append({'n': n, 'summary': summarize(random[:n])})
            if n == samples: break
            n = min(2*n, samples)
        convergence[str(seed)] = levels
        all_rows.extend(rows)
    random = [r for r in all_rows if r['kind'] == 'random']
    summary = summarize(random)
    bands = band_convergence(random, seeds, samples)
    # Larger random prefixes have a fixed full-band stratification; prefixes are
    # random subsets of it, not independently regenerated stratified experiments.
    per_seed_p95 = [s['competing_peak_db']['p95'] for s in per_seed.values()]
    seed_range = max(per_seed_p95)-min(per_seed_p95)
    last_deltas = [abs(levels[-1]['summary']['competing_peak_db']['p95']-levels[-2]['summary']['competing_peak_db']['p95']) for levels in convergence.values() if len(levels)>1]
    rate_ranges = {str(limit): max(v['competing_peak_exceedance'][str(limit)]['fraction'] for v in per_seed.values())-min(v['competing_peak_exceedance'][str(limit)]['fraction'] for v in per_seed.values()) for limit in (-1, -3, -6)}
    width_seed_range = np.ptp([s['main_lobe_equivalent_diameter_deg']['p95'] for s in per_seed.values()])
    width_doubling_changes = [abs(levels[-1]['summary']['main_lobe_equivalent_diameter_deg']['p95']-levels[-2]['summary']['main_lobe_equivalent_diameter_deg']['p95']) for levels in convergence.values() if len(levels)>1]
    stability = {'criteria': {'p95_change_db': .3, 'seed_p95_range_db': .3, 'seed_rate_range': .05, 'wilson_half_width': .04, 'width_p95_change_deg': 5.},
                 'p95_last_doubling_deltas_db': last_deltas, 'seed_p95_range_db': seed_range, 'seed_rate_ranges': rate_ranges}
    stability['width_p95_seed_range_deg'] = float(width_seed_range)
    stability['width_p95_last_doubling_changes_deg'] = width_doubling_changes
    intervals = summary['competing_peak_exceedance'].values()
    doubling_rates = {str(limit): [abs(levels[-1]['summary']['competing_peak_exceedance'][str(limit)]['fraction']-levels[-2]['summary']['competing_peak_exceedance'][str(limit)]['fraction']) for levels in convergence.values() if len(levels)>1] for limit in (-1,-3,-6)}
    stability['last_doubling_rate_changes'] = doubling_rates
    stability['monte_carlo_stable'] = bool(len(seeds)>=2 and last_deltas and max(last_deltas)<=.3 and seed_range<=.3 and max(rate_ranges.values())<=.05 and all(max(v)<=.05 for v in doubling_rates.values()) and all((v['wilson_95_interval'][1]-v['wilson_95_interval'][0])/2<=.04 for v in intervals) and width_seed_range<=5 and max(width_doubling_changes)<=5)
    stability['stop_reason'] = 'requested_samples_complete_stability_met' if stability['monte_carlo_stable'] else 'requested_samples_complete_stability_not_met'
    search_rows = []
    if search_check_samples:
        fine = HemisphereSearch(positions, grid_deg/2, speed_m_s, refine_top*2)
        # Include population-worst samples AND fixed random ones, not just favorable examples.
        order = np.argsort([r['competitor_db'] if r['competitor_db'] is not None else -150 for r in random])[::-1]
        count = min(search_check_samples, len(random))
        selected = list(dict.fromkeys(list(order[:max(1,count//2)])+np.linspace(0, len(random)-1, count-count//2, dtype=int).tolist()))
        # Broad/merged regions need their own checks even when exterior peaks are weak.
        selected = list(dict.fromkeys(selected + [max(range(len(random)), key=lambda i: random[i]['main_lobe_equivalent_diameter_deg']), max(range(len(random)), key=lambda i: random[i]['main_lobe_max_radius_deg'] or 0)] + [i for i,r in enumerate(random) if r['merged_half_power_local_peaks_grid']][:3]))
        for index in selected:
            coarse = random[int(index)]
            refined = fine.assess(coarse['source'], coarse['frequency_hz'])
            delta = abs((-150 if refined['competitor_db'] is None else refined['competitor_db'])-(-150 if coarse['competitor_db'] is None else coarse['competitor_db']))
            area_delta = abs(refined['connected_half_power_area_sr']-coarse['connected_half_power_area_sr'])
            radius_delta = abs(refined['main_lobe_max_radius_deg']-coarse['main_lobe_max_radius_deg']) if refined['main_lobe_max_radius_deg'] is not None and coarse['main_lobe_max_radius_deg'] is not None else None
            search_rows.append({'seed': coarse['seed'], 'frequency_hz': coarse['frequency_hz'], 'source': coarse['source'], 'coarse_competitor_db': coarse['competitor_db'], 'fine_competitor_db': refined['competitor_db'], 'peak_delta_db': delta, 'main_lobe_area_delta_sr': area_delta, 'main_lobe_max_radius_delta_deg': radius_delta, 'coarse_main_lobe_max_radius_deg': coarse['main_lobe_max_radius_deg'], 'fine_main_lobe_max_radius_deg': refined['main_lobe_max_radius_deg'], 'coarse_main_lobe_resolved': coarse['main_lobe_grid_resolved'], 'fine_main_lobe_resolved': refined['main_lobe_grid_resolved']})
        # Always verify horizon and zenith at both band endpoints separately.
        for coarse in [r for r in all_rows if r['seed']==seeds[0] and r['kind']=='endpoint' and (r['elevation_deg']<.01 or r['elevation_deg']>89.99)]:
            refined = fine.assess(coarse['source'], coarse['frequency_hz'])
            radius_delta = abs(refined['main_lobe_max_radius_deg']-coarse['main_lobe_max_radius_deg']) if refined['main_lobe_max_radius_deg'] is not None and coarse['main_lobe_max_radius_deg'] is not None else None
            search_rows.append({'seed': coarse['seed'], 'kind': 'boundary_endpoint', 'frequency_hz': coarse['frequency_hz'], 'source': coarse['source'], 'coarse_competitor_db': coarse['competitor_db'], 'fine_competitor_db': refined['competitor_db'], 'peak_delta_db': abs((-150 if refined['competitor_db'] is None else refined['competitor_db'])-(-150 if coarse['competitor_db'] is None else coarse['competitor_db'])), 'main_lobe_area_delta_sr': abs(refined['connected_half_power_area_sr']-coarse['connected_half_power_area_sr']), 'main_lobe_max_radius_delta_deg': radius_delta, 'coarse_main_lobe_max_radius_deg': coarse['main_lobe_max_radius_deg'], 'fine_main_lobe_max_radius_deg': refined['main_lobe_max_radius_deg'], 'coarse_main_lobe_resolved': coarse['main_lobe_grid_resolved'], 'fine_main_lobe_resolved': refined['main_lobe_grid_resolved']})
    search_stable = bool(search_rows and max(r['peak_delta_db'] for r in search_rows)<=.15 and max(r['main_lobe_area_delta_sr'] for r in search_rows)<=.03 and all(r['main_lobe_max_radius_delta_deg'] is not None and r['main_lobe_max_radius_delta_deg']<=max(3,2*grid_deg) for r in search_rows) and all(r['coarse_main_lobe_resolved'] and r['fine_main_lobe_resolved'] for r in search_rows) and summary['unresolved_main_lobe_samples']==0)
    geometry_digest = hashlib.sha256(np.asarray(positions, dtype='<f8').tobytes()).hexdigest()
    pairs = np.linalg.norm(positions[:, None, :]-positions[None, :, :], axis=2)
    result = {'schema_version': 1, 'model': 'ideal equal-weight calibrated far-field narrowband, upper hemisphere only',
              'geometry': {'positions_mm': positions.tolist(), 'sha256_float64_le': geometry_digest, 'microphones': len(positions), 'aperture_mm': float(pairs.max()), 'minimum_spacing_mm': float(pairs[np.triu_indices(len(positions), 1)].min()), 'coordinate_rank': int(np.linalg.matrix_rank(positions-positions.mean(axis=0)))},
              'settings': {'samples_per_seed': samples, 'seeds': list(seeds), 'grid_deg': grid_deg, 'grid_points': len(search.flat), 'refine_top': refine_top, 'speed_m_s': speed_m_s, 'frequency_hz': [3000, 10000]},
              'summary': summary, 'endpoint_summary': summarize([r for r in all_rows if r['kind']=='endpoint']), 'per_seed': per_seed,
              'frequency_bins': {f'{lo}-{lo+1000}': summarize([r for r in random if lo<=r['frequency_hz']<lo+1000 or lo==9000 and r['frequency_hz']==10000]) for lo in range(3000, 10000, 1000)},
              'elevation_bins': {f'{lo}-{lo+15}': summarize([r for r in random if lo<=r['elevation_deg']<lo+15]) for lo in range(0, 90, 15)},
              'monte_carlo_prefix_convergence': convergence, 'monte_carlo_stability': stability,
              'frequency_band_stability': bands,
              'search_convergence': {'fine_grid_deg': grid_deg/2, 'checks': search_rows, 'stable': search_stable, 'tolerances': {'peak_delta_db': .15, 'main_lobe_area_delta_sr': .03, 'main_lobe_max_radius_delta_deg': max(3,2*grid_deg)}},
              'elapsed_seconds': time.perf_counter()-start,
              'limitations': ['Finite random sampling and steering meshes cannot guarantee global worst-case bounds.', 'Wilson intervals are descriptive binomial approximations; stratified frequencies are not iid.', 'Connected half-power width is a mesh estimate and may include merged aliases.', 'Distant maxima include the main-lobe skirt; do not optimize these alone.', 'No microphone directivity, diffraction, multipath, noise, synchronization or calibration error included.', 'Upper hemisphere excludes lower-hemisphere front/back ambiguity; planar layouts are not safe for full-sphere localization.']}
    if include_scenarios: result['scenarios'] = all_rows
    return result


def screen_geometry(positions_mm, scenarios=None, samples=48, seed=1234, grid_deg=5., refine_top=4, speed_m_s=343.):
    """Fast comparative screen; re-use scenarios across candidates. NOT qualification."""
    search = HemisphereSearch(positions_mm, grid_deg, speed_m_s, refine_top)
    scenarios = sample_scenarios(samples, seed) if scenarios is None else scenarios
    rows = []
    for scenario in scenarios:
        row = search.assess(scenario['source'], scenario['frequency_hz'])
        row['kind'] = scenario.get('kind', 'random'); rows.append(row)
    return {'summary': summarize([r for r in rows if r['kind']=='random']),
            'endpoint_summary': summarize([r for r in rows if r['kind']!='random']),
            'scenarios': rows, 'screen_only': True, 'grid_deg': grid_deg}


def assess_until_stable(positions_mm, min_samples=128, max_samples=2048, **kwargs):
    """Sequential doubling with explicit ceiling; only population metrics can stabilize."""
    if min_samples < 32 or max_samples < min_samples:
        raise ValueError('Require max_samples >= min_samples >= 32')
    samples = min_samples; history = []
    while True:
        result = assess_geometry(positions_mm, samples=samples, **kwargs)
        history.append({'samples_per_seed': samples,
                        'monte_carlo_stable': result['monte_carlo_stability']['monte_carlo_stable'],
                        'frequency_band_stable': result['frequency_band_stability']['stable'],
                        'search_stable': result['search_convergence']['stable'],
                        'summary': result['summary']})
        if result['monte_carlo_stability']['monte_carlo_stable'] and result['frequency_band_stability']['stable'] and result['search_convergence']['stable']:
            reason = 'pooled_population_frequency_bins_and_checked_search_metrics_stable'
            break
        if samples >= max_samples:
            reason = 'max_sample_ceiling_reached_not_all_metrics_stable'
            break
        # Unstable search requires a smaller grid, not merely more random samples.
        if not result['search_convergence']['stable']:
            reason = 'steering_search_not_stable_reduce_grid_deg_before_more_sampling'
            break
        samples = min(samples*2, max_samples)
    result['sequential_stopping'] = {'reason': reason, 'min_samples': min_samples, 'max_samples': max_samples, 'history': history}
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('geometry', help='JSON positions_mm or CSV x_mm/y_mm/z_mm (fixture port CSV accepted)')
    parser.add_argument('--samples', type=int, default=256)
    parser.add_argument('--seeds', type=int, nargs='+', default=[1, 2])
    parser.add_argument('--grid-deg', type=float, default=3)
    parser.add_argument('--refine-top', type=int, default=16)
    parser.add_argument('--speed', type=float, default=343)
    parser.add_argument('--search-check-samples', type=int, default=12)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--compact', action='store_true', help='Omit individual scenarios')
    parser.add_argument('--until-stable', action='store_true', help='Double from --samples until checked stability or ceiling')
    parser.add_argument('--max-samples', type=int, default=2048)
    args = parser.parse_args()
    options = dict(seeds=args.seeds, grid_deg=args.grid_deg, refine_top=args.refine_top, speed_m_s=args.speed, search_check_samples=args.search_check_samples, include_scenarios=not args.compact)
    result = assess_until_stable(load_geometry(args.geometry), min_samples=args.samples, max_samples=args.max_samples, **options) if args.until_stable else assess_geometry(load_geometry(args.geometry), samples=args.samples, **options)
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(result, indent=2, allow_nan=False)+'\n')
    print(json.dumps({'output': str(args.output), 'summary': result['summary'], 'monte_carlo_stability': result['monte_carlo_stability'], 'frequency_band_stable': result['frequency_band_stability']['stable'], 'search_stable': result['search_convergence']['stable'], 'elapsed_seconds': result['elapsed_seconds']}, indent=2))


if __name__ == '__main__': main()
