#!/usr/bin/env python3
"""Final independent-seed, adaptive checks for explicitly selected candidate IDs."""
import argparse,csv,json,sys,time
from pathlib import Path
import numpy as np
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'narrowband-array'))
from narrowband import assess_until_stable,assess_geometry
from physical import check_geometry

def main():
    ap=argparse.ArgumentParser();ap.add_argument('ids',nargs='+');ap.add_argument('--min-samples',type=int,default=512);ap.add_argument('--max-samples',type=int,default=2048);ap.add_argument('--grid-deg',type=float,default=3);args=ap.parse_args()
    for name in args.ids:
        path=HERE/'results'/f'{name}.json';c=json.loads(path.read_text())
        assessments=HERE/'results'/'assessments';assessments.mkdir(exist_ok=True)
        if 'final_assessment' in c:
            old=c['final_assessment']; settings=old['settings']; (assessments/f"{name}-n{settings['samples_per_seed']}-grid{settings['grid_deg']:g}.json").write_text(json.dumps(old,indent=2)+'\n')
        physical=check_geometry(c)
        c['physical_final']=physical
        if c.get('family')=='existing-ring':
            baseline150=check_geometry(c,max_route_mm=150)
            (HERE/'results'/'fixture-v2-baseline-cables150.json').write_text(json.dumps(baseline150,indent=2)+'\n')
        if not physical['feasible'] and c.get('family')!='existing-ring':
            path.write_text(json.dumps(c,indent=2)+'\n'); print('REJECT tightened physical screen',name,physical['reasons'],flush=True);continue
        path.write_text(json.dumps(c,indent=2)+'\n')
        if physical['feasible']: (HERE/'results'/f'{name}-cables.json').write_text(json.dumps(physical,indent=2)+'\n')
        start=time.time(); print('Assessing',name,'route',physical.get('route_max_mm','baseline outside strict screen'),flush=True)
        result=assess_until_stable(c['positions_mm'],min_samples=args.min_samples,max_samples=args.max_samples,seeds=(60917,91033),grid_deg=args.grid_deg,refine_top=16,search_check_samples=28,include_scenarios=False)
        if not result['search_convergence']['stable'] and args.grid_deg>1.5:
            print('Refining mesh',name,result['search_convergence']['stable'],flush=True)
            result=assess_until_stable(c['positions_mm'],min_samples=args.min_samples,max_samples=args.max_samples,seeds=(60917,91033),grid_deg=args.grid_deg/2,refine_top=24,search_check_samples=28,include_scenarios=False)
        c['final_assessment']=result;path.write_text(json.dumps(c,indent=2)+'\n')
        settings=result['settings'];(assessments/f"{name}-n{settings['samples_per_seed']}-grid{settings['grid_deg']:g}.json").write_text(json.dumps(result,indent=2)+'\n')
        with (HERE/'results'/f'{name}-coordinates.csv').open('w',newline='') as f:
            writer=csv.writer(f,lineterminator='\n');writer.writerow(['station','controller_port','port_x_mm','port_y_mm','port_z_mm','module_yaw_deg','controller_bottom_x_mm','controller_bottom_y_mm','controller_bottom_z_mm','cable_route_screen_mm'])
            for i,(p,y) in enumerate(zip(c['positions_mm'],c['module_yaw_deg'])):
                cable=physical.get('cables',[{}]*8)[i];writer.writerow([i+1,cable.get('controller_port',''),*p,y,*c['controller_bottom_face_xyz_mm'],cable.get('route_screen_mm','')])
        print('DONE',name,result['summary']['competing_peak_db'],'width',result['summary']['main_lobe_equivalent_diameter_deg']['p95'],'radius',result['summary']['main_lobe_max_radius_deg']['p95'],'stop',result['sequential_stopping']['reason'],'elapsed',time.time()-start,flush=True)

if __name__=='__main__':main()
