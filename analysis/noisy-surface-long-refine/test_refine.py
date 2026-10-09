"""Verify copied trainer behavior at matched tolerances before expensive work."""
import json
from pathlib import Path
import tempfile
import unittest
import numpy as np
import experiment
import refine
import train_fast as prior
from test_population import TestFactoredPopulation

class TestContinuation(unittest.TestCase):
    def test_matches_qualified_trainer_at_same_tolerance(self):
        TestFactoredPopulation.setUpClass()
        surface=TestFactoredPopulation.population.subset([0,3,6,9])
        c=prior.reference();seed={k:c[k] for k in prior.FIELDS};seed.update(id='qualification',start_id='current-split')
        settings={'directions':[128],'maxiter':[8]}
        old_out,new_out=prior.OUT,refine.OUT;original_minimize=prior.minimize
        def same_tolerance(*args,**kwargs):
            options=kwargs.get('options',{})
            if options.get('ftol')==2e-6:kwargs['options']={**options,'ftol':2e-7}
            return original_minimize(*args,**kwargs)
        try:
            with tempfile.TemporaryDirectory() as temp:
                prior.OUT=Path(temp)/'prior';refine.OUT=Path(temp)/'new';prior.minimize=same_tolerance
                for directory in [prior.OUT,refine.OUT]:
                    directory.mkdir();(directory/'plan.json').write_text(json.dumps({'qualification':True}))
                a=prior.optimize(seed,surface,'round-0',settings);b=refine.optimize(seed,surface,'round-0',settings)
                np.testing.assert_array_equal(a['positions_mm'],b['positions_mm'])
                self.assertEqual(a['trace'],b['trace'])
                for key in ['retained_objective','solver_success','solver_iterations','evaluations']:
                    self.assertEqual(a['stages'][0][key],b['stages'][0][key])
        finally:prior.OUT=old_out;refine.OUT=new_out;prior.minimize=original_minimize

    def test_origins_are_distinct_and_feasible(self):
        seeds=experiment.seeds();self.assertEqual(len(seeds),8)
        self.assertEqual(len({s['origin_sha256'] for s in seeds}),8)
        self.assertEqual(sum(s['family']=='independent-global-random' for s in seeds),2)
        for s in seeds:self.assertTrue(experiment.physical_screen(s)['feasible'])

if __name__=='__main__':unittest.main()
