"""Qualify the implementation-only memoization change against frozen trainer."""
import json
from pathlib import Path
import tempfile
import unittest
import numpy as np
import train
import train_fast
from test_population import TestFactoredPopulation

class TestTraining(unittest.TestCase):
    def test_exact_memoization_does_not_change_optimizer_outcome(self):
        TestFactoredPopulation.setUpClass();surface=TestFactoredPopulation.population.subset([0,3,6,9])
        c=train.reference();seed={k:c[k] for k in train.FIELDS};seed.update(id='equivalence',start_id='current-split')
        settings={'directions':[128],'maxiter':[6]}
        original_out=train.OUT;fast_out=train_fast.OUT
        try:
            with tempfile.TemporaryDirectory() as temp:
                train.OUT=Path(temp)/'original';train_fast.OUT=Path(temp)/'fast'
                for directory in [train.OUT,train_fast.OUT]:
                    directory.mkdir();(directory/'plan.json').write_text(json.dumps({'equivalence_test':True}))
                a=train.optimize(seed,surface,'broad',settings)
                b=train_fast.optimize(seed,surface,'broad',settings)
                np.testing.assert_array_equal(a['positions_mm'],b['positions_mm'])
                np.testing.assert_array_equal(a['stages'][0]['retained_per_snr_loss_rad2'],b['stages'][0]['retained_per_snr_loss_rad2'])
                self.assertEqual(a['stages'][0]['solver_iterations'],b['stages'][0]['solver_iterations'])
                self.assertLessEqual(b['stages'][0]['evaluations'],a['stages'][0]['evaluations'])
                for x,y in zip(a['trace'],b['trace']):self.assertEqual(x,y)
        finally:train.OUT=original_out;train_fast.OUT=fast_out

if __name__=='__main__':unittest.main()
