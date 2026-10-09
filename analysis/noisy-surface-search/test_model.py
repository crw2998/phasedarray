import unittest
import numpy as np
from model import Surface, realization, cache_curves, grid, starting_layouts, sim

class TestSurface(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.s,cls.f,cls.noise,rms,cls.meta=realization(531101,0,0)
        cls.amplitude=rms*10**(.75)
        cls.surface=Surface(cache_curves(cls.s,cls.noise)[None],
                  [cls.meta['source']],[cls.amplitude])
        cls.positions=np.array(starting_layouts()[0]['positions_mm'])

    def test_noisy_scores_match_full_frequency(self):
        p=(self.positions-self.positions.mean(axis=0))/1000
        u=np.array(self.meta['source']);v=np.r_[grid(16),u[None]]
        channels=self.s[None]*np.exp(2j*np.pi*self.f*(p@u/sim.SPEED)[:,None])+self.noise*self.amplitude
        search=sim.CorrelationSearch(self.positions)
        exact=sim.direct_scores(search,channels,v)/(32*np.sum(np.abs(self.s)**2))
        scores,_=self.surface.scores(self.positions,v)
        np.testing.assert_allclose(scores,exact,atol=.00035,rtol=.001)

    def test_all_coordinate_score_and_loss_gradients(self):
        v=grid(96);x=self.positions.ravel().copy()
        scores,jac=self.surface.scores(x,v)
        value,grad,_=self.surface.evaluate(x,v,.03,1.)
        for j in range(24):
            a=x.copy();b=x.copy();a[j]+=.0002;b[j]-=.0002
            numeric=(self.surface.scores(a,v)[0]-self.surface.scores(b,v)[0])/.0004
            np.testing.assert_allclose(jac[:,j],numeric,atol=2e-7,rtol=2e-5)
            numeric=(self.surface.evaluate(a,v,.03,1.)[0]-self.surface.evaluate(b,v,.03,1.)[0])/.0004
            np.testing.assert_allclose(grad[j],numeric,atol=3e-7,rtol=2e-5)

    def test_native_loss_matches_numpy_and_translation(self):
        v=grid(256);scores,jac=self.surface.scores(self.positions,v)
        theta=np.arccos(np.clip(v@np.array(self.meta['source']),-1,1))
        for t in [.01,.03,.1]:
            weights=np.exp((scores-scores.max())/t);weights/=weights.sum()
            cost=theta**2+1.*(theta>=np.deg2rad(20))
            value,grad,cases=self.surface.evaluate(self.positions,v,t,1.)
            np.testing.assert_allclose(value,weights@cost,atol=2e-13)
            np.testing.assert_allclose(grad,(weights*(cost-value))@jac/t,atol=2e-12)
            np.testing.assert_allclose(cases[0,1],weights[theta>=np.deg2rad(20)].sum(),atol=1e-13)
            shifted=self.surface.evaluate(self.positions+[10,-5,3],v,t,1.)
            np.testing.assert_allclose(value,shifted[0],atol=2e-12)
            np.testing.assert_allclose(grad.reshape(8,3).sum(axis=0),0,atol=2e-12)

    def test_domain_rejected(self):
        for temperature in [0,-1,np.nan]:
            with self.assertRaises(ValueError):self.surface.evaluate(self.positions,grid(16),temperature)
        with self.assertRaises(ValueError):self.surface.evaluate(self.positions*100,grid(16),.03)

    def test_all_call_types_and_second_noise_match_direct_scores(self):
        p=(self.positions-self.positions.mean(axis=0))/1000
        for ti in range(5):
            s,f,noise,rms,meta=realization(531109,1,ti,1)
            u=np.array(meta['source']);amplitude=rms*10**(.9)
            surface=Surface(cache_curves(s,noise)[None],[u],[amplitude])
            v=np.r_[grid(24),u[None]]
            channels=s[None]*np.exp(2j*np.pi*f*(p@u/sim.SPEED)[:,None])+noise*amplitude
            exact=sim.direct_scores(sim.CorrelationSearch(self.positions),channels,v)/(32*np.sum(np.abs(s)**2))
            np.testing.assert_allclose(surface.scores(self.positions,v)[0],exact,atol=.00045,rtol=.001)

if __name__=='__main__':unittest.main()
