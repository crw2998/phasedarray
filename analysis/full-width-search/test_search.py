import json
from pathlib import Path
import tempfile
import unittest
import numpy as np
import search


class WiderLayoutChecks(unittest.TestCase):
    def test_board_envelope_checks_connector_orientation(self):
        base=search.hand_picked()[0]
        p=np.array(base['positions_mm']);p[:,0]+=np.sign(p[:,0])*30
        c=search.candidate('too-wide','test',p,base['module_yaw_deg'],'')
        # Acoustic points alone fit, but outward PCB/jack envelopes do not.
        self.assertLess(np.abs(p[:,0]).max(),112)
        r=search.physical_screen(c)
        self.assertFalse(r['feasible'])
        self.assertIn('outside_frame_board_envelope',r['reasons'])

    def test_wider_delay_ranges_match_direct_frequency_steering(self):
        geometry=next(c for c in search.hand_picked() if c['id']=='wide-inward-banks')
        rng=np.random.default_rng(33251)
        spec,f,mask,meta,_=search.sim.make_call('double-upsweep',rng)
        direction=search.sim.unit_direction(219.3,12.4)
        s=search.sim.CorrelationSearch(geometry['positions_mm'])
        channels=spec[None]*np.exp(2j*np.pi*f*(s.positions_m@direction/search.sim.SPEED)[:,None])
        channels+=np.fft.rfft(rng.normal(size=(8,(len(f)-1)*2)))*mask
        s.set_channels(channels)
        probes=search.sim.unit_direction(np.arange(0,360,15),25)
        exact=search.sim.direct_scores(s,channels,probes)
        approx=s.vector_scores(probes)*s.target/2
        self.assertLess(np.max(np.abs(exact-approx))/np.max(np.abs(exact)),.001)

    def test_changed_experiment_refuses_resume(self):
        with tempfile.TemporaryDirectory() as temp:
            old=search.OUT;search.OUT=Path(temp)
            try:
                search.save(search.OUT/'catalog.json',{'source_sha256':search.bindings(),'candidates':[search.hand_picked()[0]]})
                path=search.OUT/'final.json'
                search.save(path,{'experiment_binding':{'catalog_sha256':'stale'}})
                with self.assertRaisesRegex(ValueError,'binding changed'):
                    search.run_study(['current-split'],path,1,search.FINAL_SEEDS,search.FINAL_SNRS,resume=True)
            finally:search.OUT=old


if __name__=='__main__':unittest.main()
