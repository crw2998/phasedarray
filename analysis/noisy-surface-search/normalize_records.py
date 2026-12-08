"""Move inherited seed diagnostics under an explicit starting-layout context.

The optimizer copies its seed's metadata. An earlier seed's analytical scores
describe that starting geometry, not the new noisy-surface optimized geometry.
Keep every value, but place inherited fields in their correct context. This
does not alter positions, pilot diagnostics, physical checks or selection.
"""
import json
from model import HERE,OUT,save,digest
from pilot import variants

def main():
    keep={'id','start_index','start_id','temperature','tail_penalty_rad2','positions_mm',
          'module_yaw_deg','controller_bottom_face_xyz_mm','physical','stages','trace',
          'elapsed_seconds','maximum_microphone_displacement_mm','source_plan_sha256'}
    for config in variants():
        path=OUT/(config['id']+'.json');c=json.loads(path.read_text())
        if 'starting_layout_context' in c:continue
        prior=digest(path)
        result={k:v for k,v in c.items() if k in keep}
        result['starting_layout_context']={k:v for k,v in c.items() if k not in keep}
        result['artifact_postprocessing']={'script_sha256':digest(HERE/'normalize_records.py'),
              'original_optimizer_record_sha256':prior,
              'change':'Inherited seed diagnostics moved under starting_layout_context; positions and all new pilot diagnostics retained unchanged.'}
        save(path,result)
    print('normalized inherited seed diagnostics for 12 records',flush=True)

if __name__=='__main__':main()
