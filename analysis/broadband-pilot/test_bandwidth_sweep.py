import unittest
import numpy as np
from bandwidth_sweep import SpectralSearch, unit_direction
from narrowband import power_response


class BroadbandKernelTests(unittest.TestCase):
    def setUp(self):
        self.positions = np.array([[0, 0, 0], [17, 2, 4], [-4, 19, 7], [9, -23, 2]])
        self.source = unit_direction(127, 34)
        self.views = unit_direction(np.arange(0, 360, 30), 25)

    def test_zero_bandwidth_is_narrowband(self):
        search = SpectralSearch(self.positions, [[1, 7345, 0]])
        np.testing.assert_allclose(search.vector_response(self.source, self.views),
            power_response(self.positions, self.source, self.views, 7345), atol=1e-14)

    def test_uniform_band_agrees_with_frequency_integral(self):
        search = SpectralSearch(self.positions, [[1, 7500, 5000]])
        frequencies = np.linspace(5000, 10000, 2001)
        numerical = np.array([np.trapezoid([power_response(self.positions, self.source, v, f) for f in frequencies], frequencies)/5000 for v in self.views])
        np.testing.assert_allclose(search.vector_response(self.source, self.views), numerical, atol=2e-7)
        self.assertAlmostEqual(float(search.vector_response(self.source, self.source)), 1.)

    def test_mixture_uses_energy_weights(self):
        search = SpectralSearch(self.positions, [[9, 7500, 0], [1, 5000, 0]])
        expected = .9*power_response(self.positions, self.source, self.views, 7500)+.1*power_response(self.positions, self.source, self.views, 5000)
        np.testing.assert_allclose(search.vector_response(self.source, self.views), expected, atol=1e-14)


if __name__ == '__main__': unittest.main()
