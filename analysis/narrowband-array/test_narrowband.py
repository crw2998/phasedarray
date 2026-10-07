import unittest
import numpy as np
from narrowband import (HemisphereSearch, assess_geometry, load_geometry,
                        power_response, sample_scenarios, unit_direction,
                        validate_positions)


class PhysicsTests(unittest.TestCase):
    def setUp(self):
        self.positions = np.array([[0,0,0], [31,4,8], [-8,43,13], [19,-27,0.]])
        self.source = unit_direction(23, 41)
        self.steering = unit_direction(np.arange(0,360,7), np.arange(0,360,7)%85)

    def test_translation_permutation(self):
        expected = power_response(self.positions, self.source, self.steering, 7342)
        np.testing.assert_allclose(expected, power_response(self.positions+[918,-82,13], self.source, self.steering, 7342), atol=2e-14)
        np.testing.assert_allclose(expected, power_response(self.positions[[3,1,0,2]], self.source, self.steering, 7342), atol=2e-14)

    def test_rotation(self):
        theta = .391
        rotation = np.array([[np.cos(theta), -np.sin(theta),0], [np.sin(theta), np.cos(theta),0], [0,0,1]])
        np.testing.assert_allclose(power_response(self.positions, self.source, self.steering, 7891), power_response(self.positions@rotation.T, self.source@rotation.T, self.steering@rotation.T, 7891), atol=2e-14)

    def test_exact_source_and_duplicate_channels(self):
        self.assertAlmostEqual(float(power_response(self.positions, self.source, self.source, 10000)),1.)
        np.testing.assert_allclose(power_response(self.positions, self.source, self.steering, 3000), power_response(np.repeat(self.positions,2,axis=0),self.source,self.steering,3000), atol=2e-14)

    def test_known_ula_alias(self):
        # x-axis pitch one wavelength: x direction cosines 0 and 1 are identical.
        positions = np.c_[np.arange(8)*34.3, np.zeros((8,2))]
        self.assertAlmostEqual(float(power_response(positions, unit_direction(90,0), unit_direction(0,0),10000)),1.)
        self.assertLess(float(power_response(positions, unit_direction(90,0), np.array([.5,np.sqrt(.75),0]),10000)),1e-20)

    def test_planar_mirror_ambiguity(self):
        positions = self.positions.copy(); positions[:,2] = 0
        source = unit_direction(27,43); mirror = source*np.array([1,1,-1])
        self.assertAlmostEqual(float(power_response(positions, source, mirror, 8123)),1.)

    def test_validation(self):
        for bad in ([[1,2]], [[1,2,3]], [[1,2,3],[4,np.nan,6]]):
            with self.assertRaises(ValueError): validate_positions(bad)
        with self.assertRaises(ValueError): sample_scenarios(2)
        with self.assertRaises(ValueError): HemisphereSearch(self.positions,0)

    def test_random_area_uniform_and_frequency(self):
        rows = sample_scenarios(10000,723)
        sources = np.array([r['source'] for r in rows if r['kind']=='random'])
        self.assertLess(abs(sources[:,2].mean()-.5),.01)
        self.assertLess(abs(sources[:,0].mean()),.02)
        frequencies = sorted(r['frequency_hz'] for r in rows if r['kind']=='random')
        strata = np.floor((np.array(frequencies)-3000)/7000*10000).astype(int)
        np.testing.assert_array_equal(strata,np.arange(10000))
        self.assertEqual(rows,sample_scenarios(10000,723))


class SearchTests(unittest.TestCase):
    def test_pole_is_one_vertex_with_all_ring_neighbors(self):
        positions = np.array([[0,0,0],[10,0,0],[0,10,0],[0,0,10]])
        search = HemisphereSearch(positions,3)
        powers = search.response(unit_direction(0,20),10000)
        maxima = search.local_maxima(powers)
        self.assertFalse(np.any(maxima >= (search.nel-1)*search.naz))
        powers = search.response(unit_direction(0,90),10000)
        maxima = search.local_maxima(powers)
        self.assertEqual(sum(maxima >= (search.nel-1)*search.naz),1)

    def test_area_and_compact_broad_beam(self):
        positions = np.array([[0,0,0],[1,0,0],[0,1,0],[0,0,1]])
        search = HemisphereSearch(positions,4)
        self.assertAlmostEqual(search.weights.sum(),2*np.pi)
        result = search.assess(unit_direction(31.7,24.3),10000)
        self.assertGreater(result['connected_half_power_hemisphere_fraction'],.99)
        self.assertGreater(result['main_lobe_equivalent_diameter_deg'],179)
        self.assertGreater(result['distant_max_db']['30'],-.2)
        self.assertTrue(result['main_lobe_grid_resolved'])

    def test_horizon_and_off_grid_refinement(self):
        positions = np.array([[0,0,0],[11,3,0],[2,13,8],[-10,2,14],[8,-12,3]])
        search = HemisphereSearch(positions,4)
        for source in (unit_direction(23.7,41.3),unit_direction(36.6,0),unit_direction(0,90)):
            point,power = search.refine(source,10000,unit_direction(24,40) if source[2]>.1 and source[2]<.9 else unit_direction(36,1) if source[2]<.1 else unit_direction(0,88))
            self.assertGreater(power,.99999)
            self.assertGreaterEqual(point[2],0)

    def test_ring_known_alias_and_search_convergence(self):
        angles = np.deg2rad(np.arange(8)*45)
        positions = np.c_[90*np.cos(angles),90*np.sin(angles),np.where(np.arange(8)%2,0,20)]
        source = unit_direction(23,45)
        coarse = HemisphereSearch(positions,3).assess(source,10000)
        fine = HemisphereSearch(positions,1.5).assess(source,10000)
        self.assertIsNotNone(coarse['competitor_db'])
        self.assertGreater(coarse['competitor_db'],-.4)
        self.assertGreater(coarse['competitor_separation_deg'],80)
        self.assertLess(abs(coarse['competitor_db']-fine['competitor_db']),.02)

    def test_undersampled_main_lobe_flag(self):
        positions = np.array([[0,0,0],[1200,0,0],[0,1200,0],[0,0,1200]])
        result = HemisphereSearch(positions,15).assess(unit_direction(7.5,7.5),10000)
        self.assertFalse(result['main_lobe_grid_resolved'])

    def test_smoke_report(self):
        positions = np.array([[0,0,0],[11,3,0],[2,13,8],[-10,2,14]])
        result = assess_geometry(positions,samples=8,seeds=(91,92),grid_deg=10,search_check_samples=2,include_scenarios=False)
        self.assertEqual(result['summary']['samples'],16)
        self.assertEqual(result['endpoint_summary']['samples'],20)
        self.assertFalse(result['monte_carlo_stability']['monte_carlo_stable'])
        self.assertNotIn('scenarios',result)


if __name__=='__main__': unittest.main()
