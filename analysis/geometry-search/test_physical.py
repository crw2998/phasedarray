"""Analytical checks of the conservative packaging screen (not mechanical qualification)."""
import unittest
import numpy as np
from physical import *

class PackagingTests(unittest.TestCase):
    def test_axis_boxes_touch_requires_clearance(self):
        a=axis_box('a',[0,10],[0,10],[0,10])
        self.assertFalse(separated(a,axis_box('b',[10,20],[0,10],[0,10])))
        self.assertTrue(separated(a,axis_box('b',[11,20],[0,10],[0,10])))
        self.assertTrue(separated(a,axis_box('b',[0,10],[0,10],[11,20])))
    def test_rotated_separating_axes(self):
        a=body('a',rectangle([[0,30],[0,34]],[0,0,0],45),0,1)
        self.assertFalse(separated(a,body('b',a['xy']+[1,0],0,1)))
        self.assertTrue(separated(a,body('b',a['xy']+[100,0],0,1)))
    def test_pose_and_downward_thickness(self):
        p=np.array([50,10,20]); self.assertTrue(np.allclose(transform_xy([14.68,23],p,90),p[:2]))
        m,d=mouth(p,90); self.assertTrue(np.allclose(m,[27.5,7.88,13])); self.assertTrue(np.allclose(d,[-1,0,0],atol=1e-12))
        bs=module_bodies(p,90,0)
        self.assertTrue(np.allclose(bs[0]['z'],[18.4,20])); self.assertTrue(np.allclose(bs[2]['z'],[4.4,18.4]))
    def test_segment_face_and_corner_clearance(self):
        b=axis_box('x',[0,10],[0,10],[0,10])
        self.assertTrue(segment_hits([-10,5,5],[20,5,5],b))
        self.assertTrue(segment_hits([-10,12,5],[20,12,5],b))
        self.assertFalse(segment_hits([-10,14,5],[20,14,5],b))
        self.assertFalse(segment_hits([-10,5,15],[20,5,15],b))
    def test_upward_port_blockage(self):
        b=axis_box('x',[-1,1],[-1,1],[5,7])
        self.assertTrue(acoustic_blocked([0,0,0],b)); self.assertFalse(acoustic_blocked([0,0,10],b))
        self.assertFalse(acoustic_blocked([10,0,0],b))
    def test_integer_controller_and_input_validation(self):
        c={'positions_mm':[[side*20,y,0] for side in (1,-1) for y in (-48,-16,16,48)],'module_yaw_deg':[-90]*4+[90]*4,'controller_bottom_face_xyz_mm':[0,0,-26]}
        self.assertIsInstance(check_geometry(c)['feasible'],bool)
        with self.assertRaises(ValueError): check_geometry({**c,'module_yaw_deg':[0]*7})
        with self.assertRaises(ValueError): check_geometry({**c,'positions_mm':[[float('nan'),0,0]]*8})
    def test_body_overlap_rejected(self):
        c={'positions_mm':[[0,0,0]]*8,'module_yaw_deg':[0]*8}
        self.assertFalse(check_geometry(c)['feasible'])
        self.assertTrue(any('body_overlap' in s for s in check_geometry(c)['reasons']))

if __name__=='__main__': unittest.main()
