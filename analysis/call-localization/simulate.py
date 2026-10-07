"""Synthetic, single-bird waveform DOA comparison. NumPy only, 48 kHz PCM.

Equal type mixture, common random calls/noise/directions across geometries.
Estimator sees channel waveforms, not source direction, waveform or occupied bins.
Whole-event conventional energy SRP; positive delays mean microphones nearer bird.
"""
import argparse
import hashlib
import json
import sys
import time
from pathlib import Path
import numpy as np

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'narrowband-array'))
from narrowband import HemisphereSearch, angle_deg, unit_direction, wilson

FS = 48000
SPEED = 343.
TYPES = ['double-upsweep', 'single-upsweep', 'sibilant', 'thrush-upsweep', 'thrush-steady']
IDS = ['fixture-v2-baseline', 'split-irregular-banks-0047', 'staggered-interleaved-0257']
SNRS = [-20., -15., -10., -5., 0., 10.]
CALL_MODEL_ID = 'one-bird-five-type-v1-2026-10-07'


def make_call(kind, rng):
    """One bird. Sin-squared envelope; unit active-call RMS before band filtering."""
    duration = float(rng.uniform(.25, .7) if kind.startswith('thrush') else rng.uniform(.05, .3))
    count = round(duration*FS)
    t = np.arange(count)/FS
    duration = count/FS
    phase = float(rng.uniform(0, 2*np.pi))
    meta = {'type': kind, 'duration_s': duration}
    tracks = []
    if kind in ('single-upsweep', 'double-upsweep'):
        rises = rng.uniform(750, 1250, 2 if kind == 'double-upsweep' else 1)
        starts = [float(rng.uniform(5500, 8000-rise)) for rise in rises]
        # Two independent same-bird voices, equal active energy; overlap is allowed.
        signal = np.zeros(count)
        for j, (f0, rise) in enumerate(zip(starts, rises)):
            phi = phase if j == 0 else rng.uniform(0, 2*np.pi)
            signal += np.sin(2*np.pi*(f0*t + .5*rise/duration*t*t)+phi)
            tracks.append(f0+rise*t/duration)
        meta.update(start_hz=starts, rise_hz=rises.tolist(), simultaneous=True)
    elif kind == 'sibilant':
        separation = float(rng.uniform(562.5, 937.5))
        center = float(rng.uniform(5000+separation/2, 10000-separation/2))
        rate = float(rng.uniform(30, 150))
        modulation_phase = float(rng.uniform(0, 2*np.pi))
        signal = np.sin(2*np.pi*center*t-separation/(2*rate)*np.cos(2*np.pi*rate*t+modulation_phase)+phase)
        tracks.append(center+separation/2*np.sin(2*np.pi*rate*t+modulation_phase))
        meta.update(center_hz=center, separation_hz=separation, quiver_hz=rate)
    elif kind == 'thrush-upsweep':
        # Keep the requested 2.5--4 kHz bounds; up to 25% shorter than full rise.
        rise = float(rng.uniform(1125, 1500))
        f0 = float(rng.uniform(2500, 4000-rise))
        signal = np.sin(2*np.pi*(f0*t+.5*rise/duration*t*t)+phase)
        tracks.append(f0+rise*t/duration)
        meta.update(start_hz=[f0], rise_hz=[rise])
    elif kind == 'thrush-steady':
        f0 = float(rng.uniform(3000, 4000))
        signal = np.sin(2*np.pi*f0*t+phase)
        tracks.append(np.full(count, f0))
        meta.update(center_hz=f0)
    else:
        raise ValueError(kind)
    signal *= np.sin(np.pi*(np.arange(count)+.5)/count)**2
    signal /= np.sqrt(np.mean(signal**2))
    # Padding prevents circular fractional delay wrapping across event boundaries.
    guard = 192
    record = np.pad(signal, (guard, guard))
    nfft = 1 << (len(record)-1).bit_length()
    spectrum = np.fft.rfft(record, nfft)
    frequencies = np.fft.rfftfreq(nfft, 1/FS)
    mask = (frequencies >= 2000) & (frequencies <= 10500)
    spectrum *= mask
    meta.update(analysis_band_hz=[2000, 10500], active_samples=count,
                spectral_energy_q05_q95_hz=np.interp([.05, .95], np.cumsum(np.abs(spectrum)**2)/np.sum(np.abs(spectrum)**2), frequencies).tolist())
    return spectrum, frequencies, mask, meta, tracks


def compressed_cross_spectrum(channels, target=4096):
    """Triangular frequency deposition onto short FFT grid, not frame averaging.

    Every full-event bin contributes its complex cross power. The binning error
    is O((2*pi*frequency_spacing*max_delay)^2), audited against direct steering.
    """
    nfft = (channels.shape[1]-1)*2
    a, b = np.triu_indices(channels.shape[0], 1)
    full = channels[a]*channels[b].conj()
    coordinate = np.arange(full.shape[1])*target/nfft
    low = np.floor(coordinate).astype(int)
    high = np.minimum(low+1, target//2)
    weight = coordinate-low
    out = np.empty((len(a), target//2+1), complex)
    for k, values in enumerate(full):
        out[k] = (np.bincount(low, weights=(values*(1-weight)).real, minlength=target//2+1)
                  + np.bincount(high, weights=(values*weight).real, minlength=target//2+1)
                  + 1j*np.bincount(low, weights=(values*(1-weight)).imag, minlength=target//2+1)
                  + 1j*np.bincount(high, weights=(values*weight).imag, minlength=target//2+1))
    return out


class CorrelationSearch(HemisphereSearch):
    def __init__(self, positions, grid_deg=3., refine_top=12, target=4096, upsample=8):
        super().__init__(positions, grid_deg, SPEED, refine_top)
        a, b = np.triu_indices(len(positions), 1)
        self.pairs = (self.positions_m[a]-self.positions_m[b])/self.speed
        self.target, self.upsample = target, upsample
        self.scale = FS*upsample
        self.lags = -self.flat @ self.pairs.T*self.scale
        self.lookup_indices = np.arange(len(a))

    def set_channels(self, channels):
        cross = compressed_cross_spectrum(channels, self.target)
        # PSD endpoints are zero (analysis band excludes DC and Nyquist).
        self.correlation = np.fft.irfft(cross, n=self.target*self.upsample)*self.upsample
        self.correlation_count = self.correlation.shape[-1]

    def lag_scores(self, lags):
        low = np.floor(lags).astype(int)
        frac = lags-low
        c = self.correlation
        p0 = c[self.lookup_indices, (low-1) % self.correlation_count]
        p1 = c[self.lookup_indices, low % self.correlation_count]
        p2 = c[self.lookup_indices, (low+1) % self.correlation_count]
        p3 = c[self.lookup_indices, (low+2) % self.correlation_count]
        values = p1+.5*frac*(p2-p0+frac*(2*p0-5*p1+4*p2-p3+frac*(3*(p1-p2)+p3-p0)))
        return values.sum(axis=-1)

    def vector_scores(self, directions):
        return self.lag_scores(-np.asarray(directions) @ self.pairs.T*self.scale)

    def estimate(self):
        scores = self.lag_scores(self.lags)
        maxima = self.local_maxima(scores)
        maxima = np.unique(np.r_[maxima, scores.argmax()])
        indices = maxima[np.argsort(scores[maxima])[::-1]][:self.refine_top]
        points, best = self.refine_points(self.flat[indices])
        index = int(best.argmax())
        return points[index], float(best[index]), int(len(maxima))

    def refine_points(self, starts):
        points = np.atleast_2d(starts).copy()
        best = self.vector_scores(points)
        steps = np.full(len(points), np.deg2rad(self.step))
        phases = np.arange(8)*np.pi/4
        # Refine all candidate maxima simultaneously; no true-direction seed.
        for _ in range(192):
            active = np.flatnonzero(steps > np.deg2rad(.0125))
            if not len(active): break
            p = points[active]
            axes = np.tile([0., 0., 1.], (len(p), 1))
            axes[np.abs(p[:, 2]) >= .9] = [1., 0., 0.]
            e1 = np.cross(p, axes); e1 /= np.linalg.norm(e1, axis=1)[:, None]
            e2 = np.cross(p, e1)
            tangents = np.cos(phases)[None, :, None]*e1[:, None]+np.sin(phases)[None, :, None]*e2[:, None]
            step = steps[active, None, None]
            candidates = np.cos(step)*p[:, None]+np.sin(step)*tangents
            candidates[:, :, 2] = np.maximum(candidates[:, :, 2], 0)
            candidates /= np.linalg.norm(candidates, axis=-1)[:, :, None]
            values = self.vector_scores(candidates)
            winner = values.argmax(axis=1)
            selected = values[np.arange(len(active)), winner]
            better = selected > best[active]+1e-10*max(float(np.max(np.abs(best))), 1.)
            points[active[better]] = candidates[np.arange(len(active))[better], winner[better]]
            best[active[better]] = selected[better]
            steps[active[~better]] /= 2
        return points, best


def direct_scores(search, channels, directions):
    """Independent full-frequency beam energy, without frequency compression/GCC."""
    frequencies = np.fft.rfftfreq((channels.shape[1]-1)*2, 1/FS)
    scores = []
    a, b = np.triu_indices(len(channels), 1)
    for v in np.atleast_2d(directions):
        phase = np.exp(-2j*np.pi*frequencies[None, :]*(search.positions_m@v/search.speed)[:, None])
        aligned = channels*phase
        # Cross power only, same convention as GCC. Diagonal energy is constant.
        scores.append(np.real((aligned[a]*aligned[b].conj()).sum()))
    return np.array(scores)


def load_geometries(grid=3., target=4096, upsample=8):
    geometries = {}
    for name in IDS:
        path = HERE.parent/'geometry-search/results'/f'{name}.json'
        data = json.loads(path.read_text())
        geometries[name] = CorrelationSearch(data['positions_mm'], grid, target=target, upsample=upsample)
    return geometries


def summary(rows):
    errors = np.array([r['error_deg'] for r in rows])
    return {'samples': len(rows), 'error_deg': dict(zip(['p50', 'p95', 'p99', 'maximum'],
            map(float, [*np.quantile(errors, [.5, .95, .99]), errors.max()]))),
            'large_error': {str(t): {'count': int((errors >= t).sum()), 'fraction': float((errors >= t).mean()),
                'wilson_95_interval': [max(0., min(1., x)) for x in wilson(int((errors >= t).sum()), len(errors))]} for t in [10, 20, 45]}}


def result_binding(report):
    payload = {'calls': report['calls'], 'scenarios': report['scenarios'],
               'positions': report['settings']['geometry_positions_mm'],
               'sample_rate': report['settings']['sample_rate_hz'], 'speed': report['settings']['sound_speed_m_s']}
    return hashlib.sha256(json.dumps(payload, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def run(samples_per_type_seed, output, seeds=(41573, 91801), snrs=SNRS, resume=False, only_snrs=None):
    geometries = load_geometries()
    rows, calls, checks = [], [], []
    previous_elapsed = 0.
    targets = {str(s): samples_per_type_seed for s in snrs}
    requested_snrs = snrs if only_snrs is None else only_snrs
    if any(s not in snrs for s in requested_snrs): raise ValueError('Unknown requested SNR')
    if only_snrs is not None and not resume: raise ValueError('Selective extension requires --resume')
    if only_snrs is not None and not output.exists(): raise ValueError('Selective extension requires an existing study')
    if resume and output.exists():
        previous = json.loads(output.read_text())
        expected_positions = {k: v.positions_mm.tolist() for k, v in geometries.items()}
        if (previous['settings']['geometry_positions_mm'] != expected_positions
                or previous['settings']['snr_db'] != snrs or previous['settings']['seeds'] != list(seeds)
                or previous['settings'].get('call_model_id', CALL_MODEL_ID) != CALL_MODEL_ID):
            raise ValueError('Resume settings differ')
        rows, calls, checks = previous['scenarios'], previous['calls'], previous['numerical_checks']
        prior_targets = previous['settings'].get('samples_per_type_per_seed_by_snr',
            {str(s): previous['settings']['samples_per_type_per_seed'] for s in snrs})
        if any(samples_per_type_seed < prior_targets[str(s)] for s in requested_snrs):
            raise ValueError('Cannot shrink a resumed population')
        previous_elapsed = previous['elapsed_seconds']
        if only_snrs is not None:
            targets = prior_targets.copy()
            targets.update({str(s): samples_per_type_seed for s in requested_snrs})
    completed = {(r['call_id'], r['geometry'], r['snr_db']) for r in rows}
    recorded_calls = {c['id'] for c in calls}
    start = time.perf_counter()
    for seed in seeds:
        for sample in range(samples_per_type_seed):
            for ti, kind in enumerate(TYPES):
                call_id = f'{seed}-{sample}-{ti}'
                if all((call_id, name, s) in completed for name in geometries for s in requested_snrs): continue
                # Index-specific streams keep scenarios fixed across sample doublings.
                rng = np.random.default_rng(np.random.SeedSequence([seed, sample, ti]))
                spectrum, frequencies, mask, meta, _ = make_call(kind, rng)
                source = unit_direction(rng.uniform(0, 360), np.rad2deg(np.arcsin(rng.random())))
                meta.update(id=call_id, seed=seed, source=source.tolist())
                if call_id not in recorded_calls:
                    calls.append(meta)
                    recorded_calls.add(call_id)
                nfft = (len(spectrum)-1)*2
                # Independent mic noise, common realization across geometry/SNR.
                record_length = meta['active_samples']+384
                noise = rng.normal(size=(8, record_length))
                noise_spectrum = np.fft.rfft(noise, nfft)*mask
                noise_rms = np.sqrt(np.sum(np.fft.irfft(noise_spectrum, nfft)**2, axis=1)/record_length)
                noise_spectrum /= noise_rms[:, None]
                active_signal_rms = np.sqrt(np.sum(np.fft.irfft(spectrum, nfft)**2)/meta['active_samples'])
                for name, search in geometries.items():
                    if all((call_id, name, s) in completed for s in requested_snrs): continue
                    delays = search.positions_m@source/SPEED
                    signal = spectrum[None, :]*np.exp(2j*np.pi*delays[:, None]*frequencies)
                    for snr in requested_snrs:
                        if (call_id, name, snr) in completed: continue
                        channels = signal+noise_spectrum*active_signal_rms*10**(-snr/20)
                        search.set_channels(channels)
                        estimate, score, peaks = search.estimate()
                        rows.append({'call_id': call_id, 'type': kind, 'seed': seed, 'sample': sample,
                                     'geometry': name, 'snr_db': snr, 'estimated_direction': estimate.tolist(),
                                     'error_deg': float(angle_deg(estimate, source)), 'local_maxima': peaks})
                        # Search/interpolation audit separated from population metrics.
                        if sample in (0, 1) and seed == seeds[0] and snr in (-20., 0.):
                            fine = CorrelationSearch(search.positions_mm, 1.5, 24, target=8192, upsample=16)
                            fine.set_channels(channels)
                            fv, fs, _ = fine.estimate()
                            direct = direct_scores(search, channels, [estimate, fv, source])
                            coarse_direct, fine_direct = direct[:2]
                            deficit = max(0., float(fine_direct-coarse_direct))/max(abs(float(direct.max())), 1.)
                            probes = np.r_[np.array([estimate, fv, source]), unit_direction(np.arange(0, 360, 30), 35)]
                            exact = direct_scores(search, channels, probes)
                            approx = search.vector_scores(probes)*search.target/2
                            fractional_error = float(np.max(np.abs(exact-approx))/max(np.max(np.abs(exact)), 1.))
                            checks.append({'call_id': call_id, 'geometry': name, 'snr_db': snr,
                                'fine_bearing_change_deg': float(angle_deg(estimate, fv)),
                                'relative_direct_objective_deficit': deficit,
                                'compression_and_interpolation_relative_error': fractional_error})
                if (sample*5+ti+1) % 25 == 0:
                    print('seed', seed, 'calls', sample*5+ti+1, 'elapsed', round(time.perf_counter()-start, 1), flush=True)
                    report = make_report(rows, calls, checks, geometries, samples_per_type_seed, seeds, snrs, start-previous_elapsed, targets)
                    output.write_text(json.dumps(report, indent=2, allow_nan=False)+'\n')
        # Checkpoint after each seed: preserve reviewable progress.
        report = make_report(rows, calls, checks, geometries, samples_per_type_seed, seeds, snrs, start-previous_elapsed, targets)
        output.write_text(json.dumps(report, indent=2, allow_nan=False)+'\n')
    return report


def make_report(rows, calls, checks, geometries, count, seeds, snrs, start, targets=None):
    summaries = {}
    for name in geometries:
        summaries[name] = {}
        for snr in snrs:
            subset = [r for r in rows if r['geometry'] == name and r['snr_db'] == snr]
            summaries[name][str(snr)] = {'mixture': summary(subset),
                'types': {kind: summary([r for r in subset if r['type'] == kind]) for kind in TYPES},
                'seeds': {str(seed): summary([r for r in subset if r['seed'] == seed]) for seed in seeds
                          if any(r['seed'] == seed for r in subset)}}
    return {'settings': {'sample_rate_hz': FS, 'sound_speed_m_s': SPEED, 'seeds': list(seeds),
            'call_model_id': CALL_MODEL_ID,
            'samples_per_type_per_seed': count, 'type_weights': dict.fromkeys(TYPES, .2), 'snr_db': snrs,
            'samples_per_type_per_seed_by_snr': targets or {str(s): count for s in snrs},
            'snr_definition': 'active-call signal RMS / per-mic analysis-band noise RMS, in dB',
            'estimator': 'whole-event conventional energy SRP, 2--10.5 kHz fixed analysis band',
            'grid_deg': 3., 'refine_top': 12, 'compressed_frequency_grid': 4096, 'gcc_upsampling': 8,
            'geometry_positions_mm': {k: v.positions_mm.tolist() for k, v in geometries.items()}},
            'numerical_checks': checks, 'summaries': summaries, 'calls': calls, 'scenarios': rows,
            'population_convergence_established': False, 'elapsed_seconds': time.perf_counter()-start,
            'limitations': ['Synthetic specified call mixture, not measured call prevalence or source levels.',
                'Far-field static source, exact geometry, speed of sound, channel phase and gain.',
                'Known event boundaries; no detector errors; whole-call accumulation, not one short window.',
                'Independent band-limited Gaussian microphone noise; no coherent environment noise or reflections.',
                'No motion, air absorption, fixture scattering, microphone directivity, wind or amplitude dropouts.',
                'An error threshold counts angular error, not proof of selection of a distinct false lobe.',
                'No claim of rare-event rate zero or guaranteed worst-case performance.']}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--samples-per-type-seed', type=int, default=64)
    p.add_argument('--output', type=Path, default=HERE/'results.json')
    p.add_argument('--resume', action='store_true')
    p.add_argument('--only-snrs', nargs='+', type=float,
                   help='Extend selected SNR levels of an existing study, preserving other levels')
    args = p.parse_args()
    if args.samples_per_type_seed < 1: p.error('positive sample count required')
    report = run(args.samples_per_type_seed, args.output, resume=args.resume, only_snrs=args.only_snrs)
    print('saved', args.output, 'elapsed', report['elapsed_seconds'], flush=True)


if __name__ == '__main__': main()
