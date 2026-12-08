"""Compare the streaming dense evaluator with the frozen NumPy implementation."""
import json
import unittest
import numpy as np
from core import FixedLoss,OUT,ROOT,hemisphere_grid
from native import maxima


class DenseImplementationTests(unittest.TestCase):
    def test_invalid_cache_and_lag_domains_raise_before_unsafe_access(self):
        calls=json.loads((OUT/'training-calls.json').read_text())['calls'][:1]
        kernels=np.load(OUT/'training-kernels.npz')['kernels'][:1]
        loss=FixedLoss(calls,kernels);p=np.zeros((8,3));directions=-loss.sources
        p[0]=loss.sources[0]*1e6
        with self.assertRaisesRegex(ValueError,'cache-lag domain'):maxima(loss,p,directions)
        p[:]=0;p[0,0]=np.nan
        with self.assertRaisesRegex(ValueError,'Nonfinite'):maxima(loss,p,directions)
        loss.kernels=kernels[:,:-1];p[:]=0
        with self.assertRaisesRegex(ValueError,'cache shape'):maxima(loss,p,directions)

    def test_grid_and_per_call_competitors_match_numpy(self):
        calls=json.loads((OUT/'training-calls.json').read_text())['calls'][:15]
        kernels=np.load(OUT/'training-kernels.npz')['kernels'][:15]
        loss=FixedLoss(calls,kernels);grid=hemisphere_grid(5)
        catalog=json.loads((ROOT/'analysis/full-width-search/results/catalog.json').read_text())['candidates']
        global_starts=json.loads((OUT/'starts-60.json').read_text())['candidates'][-3:]
        for c in [catalog[0],*global_starts]:
            full=loss.responses(c['positions_mm'],grid)
            allowed=loss.sources@grid.T<=np.cos(np.deg2rad(20))+1e-12
            expected=np.where(allowed,full,-1e4).max(axis=1)
            np.testing.assert_allclose(maxima(loss,c['positions_mm'],grid),expected,atol=2e-12,rtol=0)
            per_call=np.broadcast_to(grid[::9],(len(calls),len(grid[::9]),3))
            full=loss.responses(c['positions_mm'],per_call)
            allowed=np.einsum('nd,nkd->nk',loss.sources,per_call)<=np.cos(np.deg2rad(20))+1e-12
            expected=np.where(allowed,full,-1e4).max(axis=1)
            np.testing.assert_allclose(maxima(loss,c['positions_mm'],per_call),expected,atol=2e-12,rtol=0)


if __name__=='__main__':unittest.main()
