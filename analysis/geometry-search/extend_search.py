#!/usr/bin/env python3
"""Independent extra side-wired nested elliptical family; strict physical screens."""
import json,sys,time
from pathlib import Path
import numpy as np
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'narrowband-array'))
from narrowband import screen_geometry,sample_scenarios
from physical import check_geometry
SEED=87273

def main():
    rng=np.random.default_rng(SEED); base=np.array([[-16,52],[18,50],[57,17],[55,-19],[18,-51],[-16,-52],[-58,-18],[-56,18]],float)
    common=sample_scenarios(32,98317);rows=[];allplacements=[];start=time.time()
    for i in range(350):
        scale=rng.uniform(.87,1.14);p=base*scale+rng.uniform(-6,6,(8,2));z=rng.uniform(2,31,8)
        z[:2]=rng.uniform(9,28,2)
        pos=np.column_stack([p,z]);yaw=-np.sign(p[:,0])*90+rng.uniform(-8,8,8)
        c={'id':f'side-wired-nested-{i:04d}','family':'side-wired-nested','positions_mm':np.round(pos,4).tolist(),'module_yaw_deg':np.round(yaw,4).tolist(),'controller_bottom_face_xyz_mm':[0,0,-26]}
        phy=check_geometry(c);allplacements.append({**c,'physical':phy})
        if phy['feasible'] and len(rows)<24:
            s=screen_geometry(c['positions_mm'],scenarios=common,grid_deg=6,refine_top=4);s.pop('scenarios');rows.append({**c,'physical':phy,'screen':s})
    rows.sort(key=lambda x:x['screen']['summary']['competing_peak_db']['p95']+.015*max(0,x['screen']['summary']['main_lobe_equivalent_diameter_deg']['p95']-35))
    chosen=[]
    for c in rows[:5]:
        s=screen_geometry(c['positions_mm'],scenarios=sample_scenarios(96,27519),grid_deg=4,refine_top=8);s.pop('scenarios');c['validation_screen']=s;chosen.append(c)
        (HERE/'results'/(c['id']+'.json')).write_text(json.dumps(c,indent=2)+'\n')
        print(c['id'],s['summary']['competing_peak_db'],'width',s['summary']['main_lobe_equivalent_diameter_deg']['p95'],'radius',s['summary']['main_lobe_max_radius_deg']['p95'],'route',c['physical']['route_max_mm'],flush=True)
    result={'seed':SEED,'attempted':350,'feasible':sum(p['physical']['feasible'] for p in allplacements),'screened':len(rows),'stage1_scenario_seed':98317,'stage2_scenario_seed':27519,'screening':rows,'shortlist':chosen,'all_placements':allplacements,'elapsed_seconds':time.time()-start}
    (HERE/'results'/'nested-screening.json').write_text(json.dumps(result,indent=2)+'\n')
    print('done',result['feasible'],result['screened'],result['elapsed_seconds'],flush=True)
if __name__=='__main__':main()
