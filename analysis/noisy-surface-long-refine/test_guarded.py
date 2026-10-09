"""Strict-geometry regression for closed-boundary optimizer rejection."""
import unittest
import numpy as np
from scipy.optimize import minimize
from guarded import GuardedCorridor,repair,physical_screen,OUT,read
from experiment import freeze

class TestGuardedClearance(unittest.TestCase):
    def test_recorded_boundary_failures_repair_without_relaxing_physical_checks(self):
        plan=freeze();seed=plan['starts'][7];c=GuardedCorridor(seed)
        diagnostic=read(OUT/'clearance-diagnostic.json')
        rejected=0
        for sample in diagnostic['checks']:
            p=np.array(sample['raw_positions_mm']).ravel()
            original=physical_screen({**seed,'positions_mm':p.reshape(8,3).tolist()})
            rejected+=not original['feasible']
            safe,correction=repair(p,c)
            self.assertIsNotNone(safe)
            self.assertLess(correction,.001)
            self.assertTrue(physical_screen({**seed,'positions_mm':safe.reshape(8,3).tolist()})['feasible'])
            self.assertGreaterEqual(c.raw.margins(safe).min(),1e-4-1e-8)
            self.assertGreaterEqual(c.raw.balls(safe).min(),1e-4-1e-8)
            self.assertTrue(np.all(safe>=np.tile([-112.,-78.,0.],8)-1e-8))
            self.assertTrue(np.all(safe<=np.tile([112.,78.,32.],8)+1e-8))
        self.assertGreaterEqual(rejected,4)

    def test_projection_is_idempotent_on_strictly_guarded_point(self):
        seed=freeze()['starts'][7];c=GuardedCorridor(seed)
        raw=np.array(read(OUT/'clearance-diagnostic.json')['checks'][0]['raw_positions_mm']).ravel()
        safe,_=repair(raw,c);again,distance=repair(safe,c)
        np.testing.assert_array_equal(again,safe);self.assertEqual(distance,0.)

    def test_random_boundary_moves_across_all_candidate_families(self):
        rng=np.random.default_rng(4453)
        for seed in freeze()['starts']:
            summary_path=OUT/'candidates'/(seed['id']+'.json')
            if summary_path.exists():seed={**seed,**read(OUT/read(summary_path)['path'])}
            c=GuardedCorridor(seed);p=c.x0;g=rng.normal(size=24)
            lower=np.maximum(-10,np.tile([-112.,-78.,0.],8)-p)
            upper=np.minimum(10,np.tile([112.,78.,32.],8)-p)
            constraints=[{'type':'ineq','fun':lambda y:c.raw.margins(p+y),'jac':lambda y:c.a},
                {'type':'ineq','fun':lambda y:c.raw.balls(p+y),'jac':lambda y:c.ball_jacobian(p+y)}]
            trial=minimize(lambda y:g@y,np.zeros(24),jac=lambda y:g,constraints=constraints,
                bounds=list(zip(lower,upper)),method='SLSQP',options={'maxiter':100,'ftol':1e-10})
            safe,distance=repair(p+trial.x,c)
            self.assertIsNotNone(safe,seed['id'])
            result=physical_screen({**seed,'positions_mm':safe.reshape(8,3).tolist()})
            self.assertTrue(result['feasible'],(seed['id'],result['reasons']))

if __name__=='__main__':unittest.main()
