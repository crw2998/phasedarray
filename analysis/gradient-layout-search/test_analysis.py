"""Check the matched bootstrap used to accept or reject a fresh-call result."""
import unittest
import tempfile
from pathlib import Path
import numpy as np
from analyze import draws, metrics, paired_rate_interval
from artifacts import read,write
from gates import within_weak_margin


class PairedAnalysisTests(unittest.TestCase):
    def test_zero_observed_discordances_do_not_imply_zero_risk(self):
        interval,method,count=paired_rate_interval(np.zeros(100),np.zeros(100),np.zeros(200))
        self.assertEqual(count,0);self.assertIn('unseen',method)
        self.assertAlmostEqual(interval[1],1-.05**.01,places=14)
        self.assertGreater(interval[1],0);self.assertEqual(interval[0],-interval[1])

    def test_training_gate_includes_the_exact_half_percentage_boundary(self):
        self.assertTrue(within_weak_margin(8,5,600))
        self.assertTrue(within_weak_margin(5,8,600))
        self.assertFalse(within_weak_margin(9,5,600))

    def test_checkpoint_bytes_are_reproducible(self):
        with tempfile.TemporaryDirectory() as directory:
            path=Path(directory)/'population.json.gz';value={'calls':[1,2],'metric':.25}
            write(path,value);first=path.read_bytes()
            write(path,value)
            self.assertEqual(first,path.read_bytes());self.assertEqual(value,read(path))

    def test_every_draw_preserves_the_requested_call_mixture(self):
        labels=np.repeat(np.arange(5),20)
        index=draws(labels,200)
        self.assertEqual(index.shape,(200,100))
        for kind in range(5):self.assertTrue(np.all((labels[index]==kind).sum(axis=1)==20))

    def test_identical_layouts_have_zero_paired_difference(self):
        errors=np.linspace(0,40,100);index=draws(np.repeat(np.arange(5),20),200)
        a=metrics(errors,index);b=metrics(errors.copy(),index)
        for key in a:np.testing.assert_array_equal(a[key]-b[key],np.zeros(200))

    def test_known_p95_shift_is_recovered_with_the_same_calls(self):
        errors=np.linspace(0,40,100);index=draws(np.repeat(np.arange(5),20),200)
        a=metrics(errors,index);b=metrics(errors+.25,index)
        np.testing.assert_allclose(b['p95_deg']-a['p95_deg'],.25,atol=1e-13,rtol=0)


if __name__=='__main__':unittest.main()
