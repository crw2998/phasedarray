"""Checks for accelerated losses and the conservative placement corridor."""
import json
from pathlib import Path
import unittest
import numpy as np
from core import FixedLoss, OUT, ROOT, TRAIN_SEEDS, HOLDOUT_SEEDS
from corridor import Corridor, physical_screen
from loss import local_loss, coherence, hemisphere_grid
from simulate import make_call, TYPES


class CoreTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        data=json.loads((OUT/'training-calls.json').read_text())
        kernels=np.load(OUT/'training-kernels.npz')['kernels']
        cls.calls=data['calls'][:5]
        cls.fast=FixedLoss(cls.calls,kernels[:5])
        cls.catalog=json.loads((ROOT/'analysis/full-width-search/results/catalog.json').read_text())
        cls.seed=next(c for c in cls.catalog['candidates'] if c['id']=='current-split')
        cls.p=np.array(cls.seed['positions_mm'])

    def test_local_matches_original_and_gradient(self):
        value,grad=self.fast.local(self.p)
        original,original_grad,_=local_loss(self.p,self.calls,-10,model='srp-local')
        np.testing.assert_allclose(value,original,rtol=1e-12)
        np.testing.assert_allclose(grad,original_grad,rtol=1e-11,atol=1e-15)

    def test_cached_response_matches_full_fft(self):
        grid=hemisphere_grid(15)[::9]
        cached=self.fast.responses(self.p,grid)
        for i,c in enumerate(self.calls):
            seed,sample,ti=map(int,c['id'].split('-'))
            rng=np.random.default_rng(np.random.SeedSequence([seed,sample,ti]))
            spectrum,f,mask,_,_=make_call(TYPES[ti],rng)
            exact=coherence(self.p,c['source'],grid,f[mask],np.abs(spectrum[mask])**2)
            np.testing.assert_allclose(cached[i],exact,rtol=0,atol=1e-3)

    def test_ambiguity_gradients(self):
        directions=hemisphere_grid(20)
        values,grad,_=self.fast.ambiguity(self.p,directions)
        numerical=[]
        for i in range(24):
            delta=np.zeros(24);delta[i]=1e-4
            upper=self.fast.ambiguity(self.p.ravel()+delta,directions,gradient=False)[0]
            lower=self.fast.ambiguity(self.p.ravel()-delta,directions,gradient=False)[0]
            numerical.append((upper-lower)/2e-4)
        np.testing.assert_allclose(grad,np.array(numerical).T,rtol=2e-5,atol=2e-8)

    def test_corridor_certificates_for_all_starts(self):
        ids=['current-split','x-stretch-140-mixed-jacks','wide-irregular-ellipse',
             'wide-irregular-corners','random-ellipse-0041','random-ellipse-0001']
        for candidate in self.catalog['candidates']:
            if candidate['id'] not in ids:continue
            corridor=Corridor(candidate)
            self.assertGreaterEqual(corridor.margins(corridor.x0).min(),-1e-7)
            self.assertGreaterEqual(corridor.balls(corridor.x0).min(),-1e-7)
        corridor=Corridor(self.seed);rng=np.random.default_rng(76299);checked=0
        for _ in range(100):
            p=corridor.x0+rng.normal(0,.05,24)
            if corridor.margins(p).min()<0 or corridor.balls(p).min()<0:continue
            candidate={**self.seed,'positions_mm':p.reshape(8,3).tolist()}
            self.assertTrue(physical_screen(candidate)['feasible'])
            checked+=1
            if checked==10:break
        self.assertEqual(checked,10)

    def test_dataset_independence_and_balance(self):
        self.assertFalse(set(TRAIN_SEEDS)&set(HOLDOUT_SEEDS))
        data=json.loads((OUT/'training-calls.json').read_text())['calls']
        self.assertEqual(len(data),3000)
        self.assertEqual(len({c['id'] for c in data}),3000)
        for kind in TYPES:self.assertEqual(sum(c['type']==kind for c in data),600)

    def test_sixty_starts_and_thirty_global_random_layouts(self):
        path=OUT/'starts-60.json'
        if not path.exists():self.skipTest('Extended start catalog has not been generated yet')
        data=json.loads(path.read_text());rows=data['candidates']
        self.assertEqual(len(rows),60)
        self.assertEqual(len({c['id'] for c in rows}),60)
        random=[c for c in rows if c.get('family')=='independent-global-random']
        self.assertEqual(len(random),30)
        self.assertTrue(data['no_acoustic_selection'])
        self.assertEqual(len({tuple(np.array(c['positions_mm']).ravel()) for c in rows}),60)
        self.assertTrue(all(c['physical']['feasible'] for c in random))


if __name__=='__main__':unittest.main()
