#!/usr/bin/env python3
"""Height-conditioned mutations of previously screened point/board poses."""
import json,sys,time
from pathlib import Path
import numpy as np
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'narrowband-array'))
from narrowband import screen_geometry,sample_scenarios
from physical import check_geometry

def main():
    rng=np.random.default_rng(18347); common=sample_scenarios(32,98317);rows=[];allplacements=[];start=time.time()
    bases=[json.loads((HERE/'results'/f'{name}.json').read_text()) for name in ('split-irregular-banks-0047','staggered-interleaved-0257')]
    for i in range(180):
        base=bases[i%2];p=np.array(base['positions_mm']);p[:,:2]+=rng.uniform(-3,3,(8,2));p[:,2]=rng.uniform(0,47,8);p[rng.integers(8),2]=0
        yaw=np.array(base['module_yaw_deg'])+rng.uniform(-3,3,8)
        c={'id':f'tall-irregular-{i:04d}','family':'tall-irregular','base_id':base['id'],'positions_mm':np.round(p,4).tolist(),'module_yaw_deg':np.round(yaw,4).tolist(),'controller_bottom_face_xyz_mm':[0,0,float(np.round(rng.uniform(-22,-18),4))]}
        phy=check_geometry(c);allplacements.append({**c,'physical':phy})
        if phy['feasible'] and len(rows)<28:
            s=screen_geometry(c['positions_mm'],scenarios=common,grid_deg=6,refine_top=4);s.pop('scenarios');rows.append({**c,'physical':phy,'screen':s})
    rows.sort(key=lambda x:x['screen']['summary']['competing_peak_db']['p95']+.015*max(0,x['screen']['summary']['main_lobe_equivalent_diameter_deg']['p95']-35))
    for c in rows[:5]:
        s=screen_geometry(c['positions_mm'],scenarios=sample_scenarios(96,27519),grid_deg=4,refine_top=8);s.pop('scenarios');c['validation_screen']=s
        (HERE/'results'/(c['id']+'.json')).write_text(json.dumps(c,indent=2)+'\n')
        print(c['id'],s['summary']['competing_peak_db'],'width',s['summary']['main_lobe_equivalent_diameter_deg']['p95'],'radius',s['summary']['main_lobe_max_radius_deg']['p95'],'route',c['physical']['route_max_mm'],flush=True)
    result={'seed':18347,'attempted':180,'feasible':sum(p['physical']['feasible'] for p in allplacements),'screened':len(rows),'stage1_scenario_seed':98317,'stage2_scenario_seed':27519,'screening':rows,'shortlist':rows[:5],'all_placements':allplacements,'elapsed_seconds':time.time()-start}
    (HERE/'results'/'height-screening.json').write_text(json.dumps(result,indent=2)+'\n')
    print('done',result['feasible'],result['screened'],result['elapsed_seconds'],flush=True)
if __name__=='__main__':main()
