"""Physics, gradients, singularities and nonconvexity checks."""
import unittest
import numpy as np
from loss import ambiguity_loss, coherence, hemisphere_grid, local_loss


class LossTests(unittest.TestCase):
    def setUp(self):
        self.p = np.array([[65,-45,17],[23,-20,8],[55,16,2],[26,49,28],
                           [-20,-54,31],[-23,-22,25],[-47,18,3],[-54,53,25]], float)
        self.calls = [{'source': [0,0,1], 'duration_s': .2, 'observation_duration_s': .208,
                      'frequency_second_moment_hz2': 6000**2,
                      'frequencies_hz': [5000.,7000.], 'energy_weights': [.5,.5]},
                      {'source': [1,0,0], 'duration_s': .4, 'observation_duration_s': .408,
                       'frequency_second_moment_hz2': 3500**2,
                       'frequencies_hz': [3000.,4000.], 'energy_weights': [.4,.6]}]

    def check_gradient(self, fn):
        value, gradient, _ = fn(self.p)
        numerical = []
        for i in range(24):
            delta = np.zeros(24); delta[i] = 1e-3
            numerical.append((fn(self.p.ravel()+delta)[0] - fn(self.p.ravel()-delta)[0]) / 2e-3)
        np.testing.assert_allclose(gradient, numerical, rtol=2e-6, atol=2e-10)
        np.testing.assert_allclose(gradient.reshape(8,3).sum(axis=0), 0, atol=1e-14)
        return value

    def test_local_gradient_invariance_and_scaling(self):
        fn = lambda p: local_loss(p, self.calls)
        value = self.check_gradient(fn)
        self.assertAlmostEqual(fn(self.p + [123,456,-89])[0], value)
        self.assertAlmostEqual(fn(2*self.p)[0], value/4)
        self.assertAlmostEqual(local_loss(self.p, self.calls, 0)[0], value/10)
        reversed_calls = [{**c, 'source': (-np.array(c['source'])).tolist()} for c in self.calls]
        self.assertAlmostEqual(local_loss(self.p, reversed_calls)[0], value)

    def test_singular_and_invalid_inputs(self):
        self.assertTrue(np.isinf(local_loss(np.zeros(24), self.calls)[0]))
        planar = self.p.copy(); planar[:,2] = 0
        self.assertTrue(np.isinf(local_loss(planar, self.calls)[0]))
        with self.assertRaises(ValueError):
            local_loss(self.p, [])
        with self.assertRaises(ValueError):
            local_loss(np.zeros(23), self.calls)

    def test_srp_local_gradient_and_high_snr_limit(self):
        self.check_gradient(lambda p: local_loss(p, self.calls, model='srp-local'))
        crb = local_loss(self.p, self.calls, 80)[0]
        srp = local_loss(self.p, self.calls, 80, model='srp-local')[0]
        self.assertLess(abs(srp/crb - 1), 1e-7)
        self.assertGreater(local_loss(self.p, self.calls, -15, model='srp-local')[0],
                           local_loss(self.p, self.calls, -15)[0])

    def test_coherence_true_direction_gradient_and_translation(self):
        c = self.calls[0]
        candidates = np.array([c['source'], [1,0,0], [0,1,0]])
        score, gradient = coherence(self.p, c['source'], candidates, c['frequencies_hz'], c['energy_weights'], True)
        self.assertAlmostEqual(score[0], 1)
        np.testing.assert_allclose(gradient[0], 0)
        shifted = coherence(self.p+[200,0,90], c['source'], candidates, c['frequencies_hz'], c['energy_weights'])
        np.testing.assert_allclose(score, shifted, atol=1e-13)

    def test_ambiguity_gradient(self):
        fn = lambda p: ambiguity_loss(p, self.calls, hemisphere_grid(15))
        self.check_gradient(fn)
        _, _, hard = fn(self.p)
        self.assertTrue(np.all((hard >= 0) & (hard <= 1+1e-12)))

    def test_explicit_nonconvex_coherence(self):
        # Four mics at x=0, four at x=d. At f=3430, wavelength=100 mm.
        # Source z vs competing x gives gamma(d)=cos^2(pi*d/100).
        def response(d):
            p = np.zeros((8,3)); p[4:,0] = d
            return coherence(p, [0,0,1], [[1,0,0]], [3430], [1])[0]
        self.assertLess(response(50), 1e-25)
        self.assertLess(response(150), 1e-25)
        self.assertAlmostEqual(response(100), 1)
        # Midpoint loss exceeds the average of endpoint losses: violates convexity.
        self.assertGreater(response(100), (response(50)+response(150))/2)


if __name__ == '__main__':
    unittest.main()
