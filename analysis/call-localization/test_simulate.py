import unittest
import copy
import tempfile
from pathlib import Path
import numpy as np
from simulate import (FS, TYPES, CorrelationSearch, direct_scores,
                      load_geometries, make_call, unit_direction, angle_deg, run, result_binding)
from analyze import validate_inputs


class WaveformPhysicsTests(unittest.TestCase):
    def test_call_bounds_and_durations(self):
        rng = np.random.default_rng(31)
        for kind in TYPES:
            for _ in range(10):
                spectrum, f, mask, meta, tracks = make_call(kind, rng)
                lo, hi = (.25, .7) if kind.startswith('thrush') else (.05, .3)
                self.assertGreaterEqual(meta['duration_s'], lo-1/FS)
                self.assertLessEqual(meta['duration_s'], hi+1/FS)
                bounds = (2500, 4000) if kind == 'thrush-upsweep' else (3000, 4000) if kind == 'thrush-steady' else (5500, 8000) if 'upsweep' in kind else (5000, 10000)
                for track in tracks:
                    self.assertGreaterEqual(track.min(), bounds[0])
                    self.assertLessEqual(track.max(), bounds[1])
                self.assertEqual(len(tracks), 2 if kind == 'double-upsweep' else 1)
                self.assertTrue(np.all(spectrum[~mask] == 0))

    def test_delay_sign_and_noiseless_localization(self):
        # This checks complete finite signals, arbitrary direction and all arrays.
        rng = np.random.default_rng(13)
        spec, f, _, _, _ = make_call('single-upsweep', rng)
        source = unit_direction(127.3, 41.7)
        for search in load_geometries().values():
            channels = spec[None]*np.exp(2j*np.pi*f*(search.positions_m@source/343)[:, None])
            search.set_channels(channels)
            result, _, _ = search.estimate()
            self.assertLess(float(angle_deg(result, source)), .1)

    def test_compression_matches_full_frequency_steering(self):
        rng = np.random.default_rng(83)
        search = next(iter(load_geometries().values()))
        spec, f, mask, _, _ = make_call('thrush-steady', rng)
        source = unit_direction(24.9, 17.2)
        noise = np.fft.rfft(rng.normal(size=(8, (len(f)-1)*2)))*mask
        channels = spec[None]*np.exp(2j*np.pi*f*(search.positions_m@source/343)[:, None])+noise
        directions = unit_direction(np.arange(0, 360, 15), 25)
        search.set_channels(channels)
        approx = search.vector_scores(directions)*search.target/2
        exact = direct_scores(search, channels, directions)
        self.assertLess(np.max(np.abs(exact-approx))/np.max(np.abs(exact)), .001)

    def test_channel_permutation_and_translation(self):
        rng = np.random.default_rng(12)
        search = next(iter(load_geometries().values()))
        spec, f, _, _, _ = make_call('double-upsweep', rng)
        source = unit_direction(234, 63)
        channels = spec[None]*np.exp(2j*np.pi*f*(search.positions_m@source/343)[:, None])
        directions = unit_direction(np.arange(0, 360, 30), 35)
        search.set_channels(channels)
        expected = search.vector_scores(directions)
        permutation = rng.permutation(8)
        other = CorrelationSearch(search.positions_mm[permutation]+[253, -189, 97])
        other.set_channels(channels[permutation])
        np.testing.assert_allclose(other.vector_scores(directions), expected, rtol=1e-10, atol=1e-7)

    def test_selective_resume_preserves_paired_trials(self):
        # Adaptive weak-SNR extensions must reproduce independent fresh runs.
        with tempfile.TemporaryDirectory() as directory:
            out = Path(directory)/'incremental.json'
            fresh = run(2, Path(directory)/'fresh.json', seeds=(137,), snrs=[-10., -5.])
            run(1, out, seeds=(137,), snrs=[-10., -5.])
            extended = run(2, out, seeds=(137,), snrs=[-10., -5.], resume=True, only_snrs=[-10.])
            index = {(r['call_id'], r['geometry'], r['snr_db']): r['error_deg'] for r in fresh['scenarios']}
            keys = [(r['call_id'], r['geometry'], r['snr_db']) for r in extended['scenarios']]
            self.assertEqual(len(set(keys)), len(keys))
            self.assertEqual(len({c['id'] for c in extended['calls']}), len(extended['calls']))
            self.assertEqual(extended['settings']['samples_per_type_per_seed_by_snr'], {'-10.0': 2, '-5.0': 1})
            for row, key in zip(extended['scenarios'], keys):
                self.assertAlmostEqual(row['error_deg'], index[key], places=10)

    def test_stale_geometry_waveforms_and_audit_are_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            report = run(1, Path(directory)/'result.json', seeds=(137,), snrs=[-5.])
        validate_inputs(report)
        bad_geometry = copy.deepcopy(report)
        next(iter(bad_geometry['settings']['geometry_positions_mm'].values()))[0][0] += 1.
        with self.assertRaisesRegex(ValueError, 'Stale geometry'):
            validate_inputs(bad_geometry)
        bad_waveform = copy.deepcopy(report)
        bad_waveform['calls'][0]['duration_s'] += .05
        with self.assertRaisesRegex(ValueError, 'Call definition changed'):
            validate_inputs(bad_waveform)
        bad_scenario = copy.deepcopy(report)
        bad_scenario['scenarios'][0]['estimated_direction'][0] += .01
        self.assertNotEqual(result_binding(report), result_binding(bad_scenario))


if __name__ == '__main__': unittest.main()
