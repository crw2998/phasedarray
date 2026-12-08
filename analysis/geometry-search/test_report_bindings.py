"""Reject valid-looking cached results after their actual inputs change."""
import copy,hashlib,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
import numpy as np
from inputs_fingerprint import solid_input_fingerprint,HARDWARE_PATH
from make_report import validate_acoustic_assessment,validate_solid_assessment

class ResultBindingTests(unittest.TestCase):
    def setUp(self):
        points=[[10*i,2*i,i] for i in range(8)]
        self.c={'id':'test','positions_mm':points,'module_yaw_deg':[0]*8,'controller_bottom_face_xyz_mm':[0,0,-26]}
        self.c['final_assessment']={'geometry':{'positions_mm':copy.deepcopy(points),'sha256_float64_le':hashlib.sha256(np.asarray(points,dtype='<f8').tobytes()).hexdigest()}}
        self.route={'cables':[{'controller_port':str(i),'polyline_xyz_mm':[[0,0,0],[1,0,0],[1,1,0],[2,1,0]],'route_screen_mm':80} for i in range(8)]}
        self.oracle={'passed':True,'input_fingerprint_sha256':solid_input_fingerprint(self.c,self.route)}
    def test_acoustic_coordinates_and_digest(self):
        validate_acoustic_assessment(self.c)
        edited=copy.deepcopy(self.c);edited['positions_mm'][0][0]=.1
        with self.assertRaisesRegex(ValueError,'coordinates are stale'):validate_acoustic_assessment(edited)
        edited=copy.deepcopy(self.c);edited['final_assessment']['geometry']['sha256_float64_le']='0'*64
        with self.assertRaisesRegex(ValueError,'digest is invalid'):validate_acoustic_assessment(edited)
    def test_pose_or_route_edit_invalidates_solid_pass(self):
        validate_solid_assessment(self.c,self.route,self.oracle)
        edited=copy.deepcopy(self.c);edited['positions_mm'][0][0]=.1
        with self.assertRaisesRegex(ValueError,'stale'):validate_solid_assessment(edited,self.route,self.oracle)
        edited=copy.deepcopy(self.c);edited['module_yaw_deg'][0]=.1
        with self.assertRaisesRegex(ValueError,'stale'):validate_solid_assessment(edited,self.route,self.oracle)
        route=copy.deepcopy(self.route);route['cables'][0]['polyline_xyz_mm'][1][2]=.1
        with self.assertRaisesRegex(ValueError,'stale'):validate_solid_assessment(self.c,route,self.oracle)
    def test_missing_failed_and_unfingerprinted_report(self):
        for report in (None,{'passed':False}, {'passed':True}):
            with self.assertRaises(ValueError):validate_solid_assessment(self.c,self.route,report)
    def test_changed_hardware_constraints_invalidate_pass(self):
        hardware=json.loads(HARDWARE_PATH.read_text());hardware['cables']['strict_screen_cable_radius_mm']=3.1
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'constraints.json';path.write_text(json.dumps(hardware))
            with patch('inputs_fingerprint.HARDWARE_PATH',path):
                with self.assertRaisesRegex(ValueError,'stale'):validate_solid_assessment(self.c,self.route,self.oracle)

if __name__=='__main__':unittest.main()
