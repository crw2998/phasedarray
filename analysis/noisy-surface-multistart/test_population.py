import unittest
import numpy as np
from population import Population,realization,cache_curves,grid,SNRS,pilot_model

class TestFactoredPopulation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.positions=np.array(pilot_model.starting_layouts()[0]['positions_mm'])
        curves=[];sources=[];amplitudes=[]
        for ti in range(5):
            for rep in range(2):
                s,f,n,rms,meta=realization(861101,0,ti,rep)
                curves.append(cache_curves(s,n));sources.append(meta['source']);amplitudes.append(rms)
        cls.original=np.array(curves);cls.sources=np.array(sources);cls.amplitudes=np.array(amplitudes)
        cls.population=Population(cls.original.astype(np.float32),sources,amplitudes)

    def test_factor_and_storage_match_original_every_type_snr_noise(self):
        directions=grid(128)
        for t in [.02,.03,.05]:
            actual=self.population.evaluate(self.positions,directions,t,1.,batch_size=3)
            for h,snr in enumerate(SNRS):
                reference=pilot_model.Surface(self.original,self.sources,self.amplitudes*10**(-snr/20))
                loss,gradient,cases=reference.evaluate(self.positions,directions,t,1.)
                np.testing.assert_allclose(actual[0][h],loss,atol=2e-7,rtol=2e-6)
                np.testing.assert_allclose(actual[1][h],gradient,atol=2e-7,rtol=3e-5)
                np.testing.assert_allclose(actual[2][:,h],cases,atol=2e-6,rtol=3e-5)

    def test_all_24_gradients(self):
        directions=grid(96);p=self.population.subset([0,3,6])
        _,gradient,_=p.evaluate(self.positions,directions,.03,1.)
        for d in range(24):
            a=self.positions.ravel().copy();b=a.copy();a[d]+=.0002;b[d]-=.0002
            numeric=(p.evaluate(a,directions)[0]-p.evaluate(b,directions)[0])/.0004
            np.testing.assert_allclose(gradient[:,d],numeric,atol=4e-7,rtol=3e-5)

    def test_batch_and_translation_invariance(self):
        v=grid(128)
        a=self.population.evaluate(self.positions,v)
        b=self.population.evaluate(self.positions+[12,-8,4],v,batch_size=1)
        for x,y in zip(a,b):np.testing.assert_allclose(x,y,atol=5e-12)
        np.testing.assert_allclose(a[1].reshape(3,8,3).sum(axis=1),0,atol=5e-12)

    def test_invalid_domain(self):
        for t in [0,-1,np.nan]:
            with self.assertRaises(ValueError):self.population.evaluate(self.positions,grid(16),t)
        with self.assertRaises(ValueError):self.population.evaluate(self.positions*100,grid(16))

if __name__=='__main__':unittest.main()
