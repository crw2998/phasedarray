"""Check matched resampling and zero-event uncertainty used for winner claims."""
import importlib.util
import unittest
import numpy as np
from experiment import HERE

spec=importlib.util.spec_from_file_location('continuation_report',HERE/'report.py')
report=importlib.util.module_from_spec(spec);spec.loader.exec_module(report)

class TestStatistics(unittest.TestCase):
    def test_primary_bootstrap_preserves_matching_at_both_signal_levels(self):
        labels=np.repeat(np.arange(5),10);base=np.linspace(1.,10.,50)
        e={'reference':{s:base*(1 if s==-10 else 3) for s in report.SNRS}}
        e['alternative']={s:.9*x for s,x in e['reference'].items()}
        b=report.bootstrap(e,labels,100,321)
        scores=np.sqrt(b['alternative'][-10.]['p95_deg']/b['reference'][-10.]['p95_deg']*
                       b['alternative'][-15.]['p95_deg']/b['reference'][-15.]['p95_deg'])
        np.testing.assert_allclose(scores,.9,rtol=1e-14)

    def test_no_discordances_do_not_imply_zero_uncertainty(self):
        interval,count,method=report.paired_rate_interval(np.zeros(6000),np.zeros(6000),np.zeros(100),20)
        self.assertEqual(count,0);self.assertLess(interval[0],0);self.assertGreater(interval[1],0)
        self.assertAlmostEqual(interval[1],1-.05**(1/6000))

if __name__=='__main__':unittest.main()
