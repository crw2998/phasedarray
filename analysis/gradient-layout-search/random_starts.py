"""Thirty independently constructed random layouts plus 24 randomized perturbations.

Global random layouts draw every acoustic XYZ and every board yaw afresh. A
constructive rejection sampler conditions on packaging and cable feasibility;
this is not uniform sampling of the set of feasible arrays. No acoustic score
is used to generate or accept these starting layouts.
"""
import json
import math
import sys
from pathlib import Path
import numpy as np
from core import HERE, ROOT, OUT, save, digest
from corridor import physical_screen
from physical import (module_bodies, controller_bodies, antenna_body, separated,
                      acoustic_blocked, mouth, segment_hits, axis_box, HARDWARE, PORTS)

RANDOM_SEED=431207
BASE_IDS=['current-split','x-stretch-140-mixed-jacks','wide-irregular-ellipse',
          'wide-irregular-corners','random-ellipse-0041','random-ellipse-0001']


def partial_feasible(positions,yaws,pose):
    """Same conservative checks as physical.py, with fewer than eight boards."""
    n=len(positions)
    modules=[module_bodies(p,y,i) for i,(p,y) in enumerate(zip(positions,yaws))]
    cb=controller_bodies(pose);antenna=antenna_body(pose)
    columns=[axis_box(f'port{i}',[p[0]-1.5,p[0]+1.5],[p[1]-1.5,p[1]+1.5],[p[2]+.01,p[2]+500]) for i,p in enumerate(positions)]
    for i in range(n):
        xy=modules[i][0]['xy']
        if abs(xy[:,0]).max()>112 or abs(xy[:,1]).max()>78:return False
        for a in modules[i]:
            if any(not separated(a,b) for b in cb+[antenna]):return False
            for j in range(i+1,n):
                if any(not separated(a,b) for b in modules[j]):return False
        for j in range(n):
            if j!=i and any(acoustic_blocked(positions[i],b) for b in modules[j]):return False
        if any(acoustic_blocked(positions[i],b) for b in cb):return False
    options=[]
    for i,(p,yaw) in enumerate(zip(positions,yaws)):
        mm,md=mouth(p,yaw);me=mm+20*md;choices=[]
        for pi,port in enumerate(PORTS):
            cm=np.array([*HARDWARE['controller']['port_mouths_xy'][port],-7.])+pose
            ce=cm+20*np.array([*HARDWARE['controller']['port_departure_directions_xy'][port],0])
            if 60+np.linalg.norm(me-ce)>145:continue
            departure=[b for j,bs in enumerate(modules) if j!=i for b in bs]+cb+[antenna]
            if any(segment_hits(mm,me,b,6) for b in departure):continue
            controller=[b for bs in modules for b in bs]+[antenna]
            if any(segment_hits(cm,ce,b,6) for b in controller):continue
            central=[b for bs in modules for b in bs]+cb+[antenna]
            if any(segment_hits(ce,me,b,3) for b in central):continue
            if any(segment_hits(a,b,column,r) for a,b,r in [(cm,ce,6),(ce,me,3),(mm,me,6)] for column in columns):continue
            choices.append(pi)
        if not choices:return False
        options.append(choices)
    states={0}
    for choices in options:
        states={mask|(1<<pi) for mask in states for pi in choices if not mask&(1<<pi)}
        if not states:return False
    return True


def random_layout(rng,pose,index):
    positions=[];yaws=[];draws=0;backtracks=0;failures=0
    while len(positions)<8:
        # All three coordinates and the orientation are sampled without a
        # reference layout, bank template, ring or prescribed microphone order.
        p=np.array([rng.uniform(-100,100),rng.uniform(-63,63),rng.uniform(0,32)])
        yaw=float(rng.uniform(-180,180));draws+=1
        if partial_feasible(positions+[p],yaws+[yaw],pose):
            positions.append(p);yaws.append(yaw);failures=0
        else:failures+=1
        if failures>=160:
            positions=positions[:-2];yaws=yaws[:-2];failures=0;backtracks+=1
        if draws>20000:raise RuntimeError('Random constructive sampler exceeded its draw limit')
    order=rng.permutation(8)
    candidate={'id':f'global-random-{index:02d}','family':'independent-global-random',
               'positions_mm':np.array(positions)[order].tolist(),'module_yaw_deg':np.array(yaws)[order].tolist(),
               'controller_bottom_face_xyz_mm':pose.tolist(),'random_draws':draws,'backtracks':backtracks,
               'sampling':'AllXYZ independent global draws and independent uniform yaw; constructive geometric rejection and randomized channel labels; no acoustic scoring.'}
    candidate['physical']=physical_screen(candidate)
    if not candidate['physical']['feasible']:raise RuntimeError('Partial/full packaging check disagreement')
    return candidate


def main():
    catalog=json.loads((ROOT/'analysis/full-width-search/results/catalog.json').read_text())
    mapping={c['id']:c for c in catalog['candidates']};base=[mapping[i] for i in BASE_IDS]
    pose=np.array(base[0]['controller_bottom_face_xyz_mm']);rng=np.random.default_rng(RANDOM_SEED)
    output=OUT/'starts-60.json'
    if output.exists():
        old=json.loads(output.read_text())
        if old['seed']!=RANDOM_SEED:raise ValueError('Changed random generation seed')
        candidates=old['candidates']
        # Replay the stream from scratch for resumability; generation is cheap
        # compared with optimizer work and all accept/reject choices are fixed.
        if len(candidates)==60:return
    candidates=base.copy()
    for original in base:
        for scale in [4.,8.,12.,16.]:
            for draw in range(20000):
                p=np.array(original['positions_mm'])+rng.uniform(-scale,scale,(8,3))
                if p[:,2].min()<0 or p[:,2].max()>32:continue
                candidate={**original,'id':f'perturb-{original["id"]}-{int(scale):02d}',
                           'family':'randomized-reference-perturbation','positions_mm':p.tolist(),
                           'perturbation_half_width_mm':scale,'perturbation_draws':draw+1}
                result=physical_screen(candidate)
                if result['feasible']:
                    candidate['physical']=result;candidates.append(candidate);break
            else:raise RuntimeError('Could not generate feasible perturbation')
    print('generated24 feasible perturbations',flush=True)
    for i in range(30):
        candidate=random_layout(rng,pose,i);candidates.append(candidate)
        print(candidate['id'],'draws',candidate['random_draws'],'backtracks',candidate['backtracks'],flush=True)
        save(output,{'seed':RANDOM_SEED,'candidates':candidates,'total_target':60,
             'global_random_target':30,'generator_sha256':digest(Path(__file__).resolve()),
             'reference_catalog_sha256':digest(ROOT/'analysis/full-width-search/results/catalog.json'),
             'no_acoustic_selection':True})
    assert len(candidates)==60
    assert sum(c.get('family')=='independent-global-random' for c in candidates)==30
    print('all60 starting layouts generated',flush=True)


if __name__=='__main__':main()
