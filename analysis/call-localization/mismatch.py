"""Illustrative calibration sensitivity, separate from the population audit.

These tolerances are hypothetical, not measured hardware specifications.
Fixed 0 dB SNR; same calls/directions/noise across conditions and arrays.
"""
import json
import time
import numpy as np
from simulate import HERE, TYPES, FS, SPEED, make_call, load_geometries, unit_direction, angle_deg, summary


def main():
    conditions = ['ideal', 'position-0.25mm', 'channel-0.5dB-1us', 'sound-speed-341-345', 'combined']
    rows = []
    start = time.perf_counter()
    geometries = load_geometries()
    for seed in [41573, 91801]:
        for sample in range(20):
            for ti, kind in enumerate(TYPES):
                rng = np.random.default_rng(np.random.SeedSequence([seed, sample, ti]))
                spec, f, mask, meta, _ = make_call(kind, rng)
                source = unit_direction(rng.uniform(0, 360), np.rad2deg(np.arcsin(rng.random())))
                nfft = (len(spec)-1)*2
                record_length = meta['active_samples']+384
                noise = np.fft.rfft(rng.normal(size=(8, record_length)), nfft)*mask
                noise /= np.sqrt(np.sum(np.fft.irfft(noise, nfft)**2, axis=1)/record_length)[:, None]
                signal_rms = np.sqrt(np.sum(np.fft.irfft(spec, nfft)**2)/meta['active_samples'])
                # Independent perturbation RNG keeps the data/noise identical to main study.
                errors = np.random.default_rng(np.random.SeedSequence([seed, sample, ti, 69213]))
                position_error = errors.normal(0, .25/1000, (8, 3))
                delays = errors.normal(0, 1e-6, 8)
                gains = 10**(errors.normal(0, .5, 8)/20)
                true_speed = float(errors.uniform(341, 345))
                for name, search in geometries.items():
                    for condition in conditions:
                        positions = search.positions_m+position_error if condition in ['position-0.25mm', 'combined'] else search.positions_m
                        speed = true_speed if condition in ['sound-speed-341-345', 'combined'] else SPEED
                        tau = positions@source/speed
                        if condition in ['channel-0.5dB-1us', 'combined']:
                            tau += delays
                            g = gains
                        else: g = np.ones(8)
                        channels = spec[None]*g[:, None]*np.exp(2j*np.pi*f*tau[:, None])+noise*signal_rms
                        search.set_channels(channels)
                        estimate, _, _ = search.estimate()
                        rows.append({'geometry': name, 'condition': condition, 'call_id': f'{seed}-{sample}-{ti}',
                                     'type': kind, 'error_deg': float(angle_deg(estimate, source))})
                if (sample*5+ti+1) % 25 == 0:
                    print('mismatch seed', seed, 'calls', sample*5+ti+1, 'elapsed', round(time.perf_counter()-start, 1), flush=True)
    data = {'snr_db': 0., 'calls': 200, 'seeds': [41573, 91801],
            'assumptions': ['Position errors independently Gaussian, sigma 0.25 mm per axis per microphone.',
                'Channel gains Gaussian in dB, sigma 0.5 dB; channel constant time offsets sigma 1 us.',
                'True speed of sound uniform 341--345 m/s; estimator fixed at 343 m/s.',
                'Perturbations redrawn per trial, hypothetical independent assembled-unit tolerances.',
                'Signal gain only is perturbed; electronic noise remains defined at the input channel.',
                'Sensitivity demonstration; no population convergence claim.'],
            'summaries': {name: {condition: summary([r for r in rows if r['geometry'] == name and r['condition'] == condition])
                                for condition in conditions} for name in geometries}, 'scenarios': rows,
            'elapsed_seconds': time.perf_counter()-start}
    (HERE/'mismatch-results.json').write_text(json.dumps(data, indent=2, allow_nan=False)+'\n')
    print('mismatch saved', flush=True)


if __name__ == '__main__': main()
