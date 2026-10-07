#!/usr/bin/env python3
"""Reproducible constrained, staged geometry exploration, with honest screen provenance."""
import argparse,csv,json,sys,time
from pathlib import Path
import numpy as np
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parent/'narrowband-array'))
from narrowband import screen_geometry,sample_scenarios,load_geometry
from physical import check_geometry

SEED=74031
FAMILIES=('wide-inward-banks','wide-outward-banks','compact-outward-banks','split-irregular-banks','reduced-irregular-ring','staggered-interleaved')


def candidate(rng,family,index):
    if family=='reduced-irregular-ring':
        theta=np.arange(8)*45+rng.uniform(-15,15,8)
        radius=rng.uniform(48,77,8)
        p=np.column_stack([radius*np.cos(np.deg2rad(theta)),radius*np.sin(np.deg2rad(theta)),rng.uniform(0,26,8)])
        yaws=(theta+90+rng.uniform(-9,9,8)).tolist()
    else:
        right=np.array([1]*4+[-1]*4)
        yy=np.tile(np.array([-49.,-17.,17.,51.]),2)+rng.uniform(-5,5,8)
        if family=='wide-inward-banks':
            xx=rng.uniform(52,78,8); yaw=right*90+rng.uniform(-7,7,8)
        elif family=='wide-outward-banks':
            xx=rng.uniform(36,64,8); yaw=-right*90+rng.uniform(-9,9,8)
        elif family=='compact-outward-banks':
            xx=rng.uniform(12,31,8); yaw=-right*90+rng.uniform(-7,7,8)
        elif family=='split-irregular-banks':
            xx=rng.uniform(15,69,8); yaw=-right*90+rng.uniform(-12,12,8)
        else:
            xx=rng.uniform(10,33,8); yy+=np.array([5,-5,5,-5,-5,5,-5,5]); yaw=-right*90+rng.uniform(-8,8,8)
        zz=rng.uniform(0,31,8)
        p=np.column_stack([right*xx,yy,zz]); yaws=yaw.tolist()
    # Controller Z and translation are screened with the same actual port model.
    ctrl=[float(rng.uniform(-3,3)),float(rng.uniform(-4,4)),float(rng.uniform(-28,-22))]
    return {'id':f'{family}-{index:04d}','family':family,'positions_mm':np.round(p,4).tolist(),
            'module_yaw_deg':np.round(yaws,4).tolist(),'controller_bottom_face_xyz_mm':np.round(ctrl,4).tolist()}


def score(summary):
    p95=summary['competing_peak_db']['p95']
    # For selection only: keep independent width Pareto finalists too.
    return p95+.015*max(0,summary['main_lobe_equivalent_diameter_deg']['p95']-35)


def pareto(rows):
    result=[]
    for row in rows:
        a=row['screen']['summary']; av=(a['competing_peak_db']['p95'],a['main_lobe_equivalent_diameter_deg']['p95'])
        if not any(all(x<=y for x,y in zip((b['screen']['summary']['competing_peak_db']['p95'],b['screen']['summary']['main_lobe_equivalent_diameter_deg']['p95']),av)) and any(x<y for x,y in zip((b['screen']['summary']['competing_peak_db']['p95'],b['screen']['summary']['main_lobe_equivalent_diameter_deg']['p95']),av)) for b in rows if b is not row): result.append(row)
    return result


def main():
    ap=argparse.ArgumentParser(); ap.add_argument('--attempts-per-family',type=int,default=100); ap.add_argument('--screen-per-family',type=int,default=20); args=ap.parse_args()
    out=HERE/'results'; out.mkdir(exist_ok=True)
    rng=np.random.default_rng(SEED); scenarios=sample_scenarios(32,98317)
    rows=[]; rejected={}; allplacements=[]; start=time.time()
    for family in FAMILIES:
        feasible=[]; reasons={}
        for i in range(args.attempts_per_family):
            c=candidate(rng,family,i); physical=check_geometry(c,cable_radius=2.5,connector_radius=2.5,check_cable_acoustic=False)
            allplacements.append({**c,'physical':physical})
            if physical['feasible']: feasible.append({**c,'physical':physical})
            else:
                for reason in physical['reasons']:
                    key=reason.split(':')[0]; reasons[key]=reasons.get(key,0)+1
        rejected[family]={'attempted':args.attempts_per_family,'physically_feasible':len(feasible),'rejection_reason_counts':reasons}
        # Randomly selected first-stage physically feasible candidates; not biased
        # toward tiny cable distance or aperture alone.
        for c in feasible[:args.screen_per_family]:
            s=screen_geometry(c['positions_mm'],scenarios=scenarios,grid_deg=6,refine_top=4)
            s.pop('scenarios'); row={**c,'screen':s}; row['selection_score']=score(s['summary']); rows.append(row)
        print(f'{family}: feasible={len(feasible)} screened={min(len(feasible),args.screen_per_family)} elapsed={time.time()-start:.1f}s',flush=True)
        (out/'screening-checkpoint.json').write_text(json.dumps({'completed_family':family,'families':rejected,'screening':rows,'rng_state':rng.bit_generator.state})+'\n')
        (out/'all-placements.json').write_text(json.dumps(allplacements)+'\n')
    baseline_p=load_geometry(HERE.parent/'narrowband-array'/'examples'/'fixture-v2-baseline.json')
    theta=np.degrees(np.arctan2(baseline_p[:,1],baseline_p[:,0]))
    b={'id':'fixture-v2-baseline','family':'existing-ring','positions_mm':baseline_p.tolist(),'module_yaw_deg':(theta+90).tolist(),'controller_bottom_face_xyz_mm':[0,0,-26]}
    b['physical']=check_geometry(b,cable_radius=2.5,connector_radius=2.5,check_cable_acoustic=False); b['screen']=screen_geometry(baseline_p,scenarios=scenarios,grid_deg=6,refine_top=4); b['screen'].pop('scenarios'); b['selection_score']=score(b['screen']['summary']); rows.append(b)
    (out/'fixture-v2-baseline.json').write_text(json.dumps(b,indent=2)+'\n')
    shortlist=pareto([r for r in rows if r['physical']['feasible']])
    # Include best weighted candidate plus best alias score in each useful family.
    chosen={r['id']:r for r in shortlist}
    for family in FAMILIES:
        familyrows=[r for r in rows if r['family']==family]
        if familyrows:
            best=min(familyrows,key=lambda r:r['selection_score']); chosen[best['id']]=best
    for c in chosen.values():
        # Independent common scenarios for second screening phase.
        c['validation_screen']=screen_geometry(c['positions_mm'],scenarios=sample_scenarios(96,27519),grid_deg=4,refine_top=8)
        c['validation_screen'].pop('scenarios')
        print('validation',c['id'],c['validation_screen']['summary']['competing_peak_db'],'width',c['validation_screen']['summary']['main_lobe_equivalent_diameter_deg']['p95'],flush=True)
    result={'initial_cable_radius_mm':2.5,'initial_connector_departure_radius_mm':2.5,'initial_check_cable_acoustic':False,'search_seed':SEED,'stage1_scenario_seed':98317,'stage1_random_samples':32,'stage1_grid_deg':6,'stage2_scenario_seed':27519,'stage2_random_samples':96,'stage2_grid_deg':4,'families':rejected,'screening':rows,'shortlist':list(chosen.values()),'elapsed_seconds':time.time()-start}
    (out/'screening.json').write_text(json.dumps(result,indent=2)+'\n')
    (out/'all-placements.json').write_text(json.dumps(allplacements,indent=2)+'\n')
    for c in chosen.values():
        (out/(c['id']+'.json')).write_text(json.dumps(c,indent=2)+'\n')
    print('done',len(rows),'screens',len(chosen),'shortlist',time.time()-start,flush=True)

if __name__=='__main__':main()
