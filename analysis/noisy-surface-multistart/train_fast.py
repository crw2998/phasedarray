"""Performance-qualified trainer: same objective, four-entry exact memo cache.

Original frozen train.py is preserved for source provenance and equivalence
testing. This copy records its execution digest for every stage.
"""
import argparse
import json
import time
from pathlib import Path
import numpy as np
from scipy.optimize import minimize,linear_sum_assignment
from population import OUT,ROOT,save,digest,prepare,grid,Corridor,physical_screen,pilot_model
from protocol import starts,freeze,WEIGHTS

FIELDS=['positions_mm','module_yaw_deg','controller_bottom_face_xyz_mm']

def reference():return pilot_model.starting_layouts()[0]
def read(path):return json.loads(path.read_text())

def normalize(surface,directions,temperature=.03,tail=1.):
    return np.maximum(surface.evaluate(reference()['positions_mm'],directions,temperature,tail)[0],1e-7)

def repair(x,corridor):
    """Geometry-only projection; avoids rejecting a good iterate for micron slack.

    Corridors are convex intersections of halfspaces and cable balls. This is
    not an acoustic optimizer and does not use new call outcomes.
    """
    if corridor.margins(x).min()>=-1e-8 and corridor.balls(x).min()>=1e-8:return x,0.
    target=x.copy();origin=corridor.x0
    constraints=[{'type':'ineq','fun':lambda y:corridor.margins(origin+y),
                  'jac':lambda y:corridor.a},
                 {'type':'ineq','fun':lambda y:corridor.balls(origin+y)-1e-8,
                  'jac':lambda y:corridor.ball_jacobian(origin+y)}]
    result=minimize(lambda y:.5*np.sum((origin+y-target)**2),target-origin,
        jac=lambda y:origin+y-target,constraints=constraints,method='SLSQP',
        options={'maxiter':60,'ftol':1e-13,'disp':False})
    proposed=origin+result.x
    if corridor.margins(proposed).min()<-1e-7 or corridor.balls(proposed).min()<0:return None,None
    return proposed,float(np.linalg.norm(proposed-target))

def optimize(seed,surface,phase,settings,temperature=.03,tail=1.):
    path=OUT/phase/(seed['id']+'.json')
    if path.exists():return read(path)
    checkpoint=path.with_name(seed['id']+'-checkpoint.json')
    began=time.perf_counter();p=np.array(seed['positions_mm']).ravel();stages=[];trace=[]
    if checkpoint.exists():
        resume=read(checkpoint);p=np.array(resume['positions_mm']).ravel();stages=resume['stages'];trace=resume['trace']
    for stage,(n,maxiter) in enumerate(zip(settings['directions'],settings['maxiter'])):
        if stage<len(stages):continue
        current={**seed,'positions_mm':p.reshape(8,3).tolist()};corridor=Corridor(current)
        directions=grid(n);denom=normalize(surface,directions,temperature,tail)
        initial=surface.evaluate(p,directions,temperature,tail);initial_scalar=float(WEIGHTS@(initial[0]/denom))
        best=(initial_scalar,p.copy(),initial);origin=p.copy();memo={};evals=0;iteration=0
        def evaluate_x(x):
            nonlocal evals
            key=np.ascontiguousarray(x,dtype=np.float64).tobytes()
            if key not in memo:
                v=surface.evaluate(x,directions,temperature,tail)
                memo[key]=(float(WEIGHTS@(v[0]/denom)),(WEIGHTS/denom)@v[1],v);evals+=1
                if len(memo)>4:del memo[next(iter(memo))]
            return memo[key]
        def callback(y):
            nonlocal best,iteration
            x=origin+10*np.asarray(y);raw=evaluate_x(x)
            actual,corr=repair(x,corridor)
            accepted=False
            if actual is not None:
                candidate={**seed,'positions_mm':actual.reshape(8,3).tolist()}
                if physical_screen(candidate)['feasible']:
                    v=evaluate_x(actual)
                    if v[0]<best[0]:best=(v[0],actual.copy(),v[2]);accepted=True
            trace.append({'phase':phase,'stage':stage,'iteration':iteration,'objective':raw[0],
              'per_snr_loss_rad2':raw[2][0].tolist(),'per_snr_tail_mass':raw[2][2][:,:,1].mean(axis=0).tolist(),
              'linear_margin_mm':float(corridor.margins(x).min()),'cable_margin_mm':float(corridor.balls(x).min()),
              'projection_distance_mm':corr,'accepted_as_best':accepted})
            iteration+=1
            if iteration%5==0:
                save(checkpoint,{'positions_mm':best[1].reshape(8,3).tolist(),'stages':stages,'trace':trace,
                      'interrupted_stage_note':'Completed stages retained; interrupted stage restarts from its best feasible checkpoint.'})
                print(phase,seed['id'],'stage',stage,'iter',iteration,'best',round(best[0],6),flush=True)
        lower=np.maximum(-10,np.tile([-112.,-78.,0.],8)-origin)/10
        upper=np.minimum(10,np.tile([112.,78.,32.],8)-origin)/10
        constraints=[{'type':'ineq','fun':lambda y:corridor.margins(origin+10*y),'jac':lambda y:10*corridor.a},
          {'type':'ineq','fun':lambda y:corridor.balls(origin+10*y),'jac':lambda y:10*corridor.ball_jacobian(origin+10*y)}]
        result=minimize(lambda y:evaluate_x(origin+10*y)[0],np.zeros(24),
          jac=lambda y:10*evaluate_x(origin+10*y)[1],method='SLSQP',constraints=constraints,
          bounds=list(zip(lower,upper)),callback=callback,options={'maxiter':maxiter,'ftol':2e-6,'disp':False})
        callback(result.x);p=best[1]
        stages.append({'stage':stage,'directions':n,'unique_calls':len(surface.indices)//2,
          'initial_objective':initial_scalar,'retained_objective':best[0],
          'initial_per_snr_loss_rad2':initial[0].tolist(),'retained_per_snr_loss_rad2':best[2][0].tolist(),
          'reference_denominators_rad2':denom.tolist(),'solver_success':bool(result.success),
          'execution_sha256':digest(Path(__file__)), 'solver_message':str(result.message),'solver_iterations':int(result.nit),'evaluations':evals})
        save(checkpoint,{'positions_mm':p.reshape(8,3).tolist(),'stages':stages,'trace':trace})
    value={**{k:seed[k] for k in FIELDS},'id':seed['id'],'start_id':seed.get('start_id',seed['id']),
      'family':seed.get('family','hyperparameter-refinement'),'positions_mm':p.reshape(8,3).tolist(),
      'execution_sha256':digest(Path(__file__)), 'phase':phase,'temperature':temperature,'tail_penalty_rad2':tail,'stages':stages,'trace':trace,
      'physical':physical_screen({**seed,'positions_mm':p.reshape(8,3).tolist()}),
      'elapsed_seconds':time.perf_counter()-began,'parent_phase':seed.get('phase','unoptimized'),
      'parent_sha256':digest(OUT/seed['phase']/(seed['id']+'.json')) if 'phase' in seed else None,
      'maximum_displacement_mm':float(np.max(np.linalg.norm(p.reshape(8,3)-seed['positions_mm'],axis=1))),
      'source_plan_sha256':digest(OUT/'plan.json')}
    assert value['physical']['feasible'];save(path,value)
    if checkpoint.exists():checkpoint.unlink()
    print('finished',phase,seed['id'],'seconds',round(value['elapsed_seconds'],1),flush=True)
    return value

def configs(phase):
    plan=read(OUT/'plan.json')
    if phase=='broad':return [(c,.03,1.) for c in plan['starts']]
    if phase=='refine':return [(read(OUT/'broad'/(n+'.json')),.03,1.) for n in read(OUT/'promotion.json')['selected']]
    if phase=='fine':return [(read(OUT/'refine'/(n+'.json')),.03,1.) for n in read(OUT/'fine-selection.json')['selected']]
    if phase=='hyper':
        names=read(OUT/'hyper-starts.json')['selected'];result=[]
        for i,name in enumerate(names):
            parent=read(OUT/'fine'/(name+'.json'))
            for j,c in enumerate(plan['stages']['hyper']['variants']):
                seed={**{k:parent[k] for k in FIELDS},'id':f'hyper-{i}-{j}',
                      'start_id':name,'family':'hyperparameter-refinement'}
                result.append((seed,c['temperature'],c['tail_penalty_rad2']))
        return result
    if phase=='hyper_fine':
        return [(c,c['temperature'],c['tail_penalty_rad2']) for c in
                [read(OUT/'hyper'/(n+'.json')) for n in read(OUT/'hyper-selection.json')['selected']]]
    raise ValueError(phase)

def minimum_match(a,b):
    p=np.array(a['positions_mm']);q=np.array(b['positions_mm']);d=np.sum((p[:,None]-q[None])**2,axis=2)
    i,j=linear_sum_assignment(d);return float(np.sqrt(d[i,j].mean()))

def score(phase,worker,workers):
    surface=prepare();n=2048 if phase=='broad' else 4096;directions=grid(n);denom=normalize(surface,directions)
    for candidate,t,tail in configs(phase)[worker::workers]:
        name=candidate['id'];path=OUT/(phase+'-scores')/(name+'.json')
        if path.exists():continue
        c=read(OUT/phase/(name+'.json'));v=surface.evaluate(c['positions_mm'],directions)
        save(path,{'id':name,'phase':phase,'directions':n,'candidate_sha256':digest(OUT/phase/(name+'.json')),
          'common_temperature':.03,'common_tail_penalty_rad2':1.,'unique_calls':3000,
          'losses_rad2':v[0].tolist(),'normalized_losses':(v[0]/denom).tolist(),
          'objective':float(WEIGHTS@(v[0]/denom)),'tail_mass_per_snr':v[2][:,:,1].mean(axis=0).tolist(),
          'precision_guard':bool(v[0][2]/denom[2]<=1.2)})
        print('scored',phase,name,'common objective',round(float(WEIGHTS@(v[0]/denom)),6),flush=True)

def choose(phase,count,output,random_min=0):
    candidates={c['id']:read(OUT/phase/(c['id']+'.json')) for c,t,tail in configs(phase)}
    scores={name:read(OUT/(phase+'-scores')/(name+'.json')) for name in candidates}
    ranked=sorted(candidates,key=lambda n:scores[n]['objective']);chosen=[]
    eligible=[n for n in ranked if scores[n]['precision_guard']]
    def distinct(n):return all(minimum_match(candidates[n],candidates[m])>=2 for m in chosen)
    if random_min:
        for name in eligible:
            if candidates[name]['family']=='independent-global-random' and distinct(name):chosen.append(name)
            if len(chosen)>=random_min:break
    for pool in [eligible,ranked]:
        for name in pool:
            if name not in chosen and distinct(name):chosen.append(name)
            if len(chosen)>=count:break
        if len(chosen)>=count:break
    if len(chosen)<count:
        for name in ranked:
            if name not in chosen:chosen.append(name)
            if len(chosen)>=count:break
    assert len(chosen)==count
    value={'phase':phase,'selected':chosen,'full_training_unique_calls':3000,'ranked_common_objectives':scores,
           'precision_guard_failures':[n for n in chosen if not scores[n]['precision_guard']],
           'selected_minimum_pair_matching_rms_mm':min(minimum_match(candidates[a],candidates[b])
                         for i,a in enumerate(chosen) for b in chosen[i+1:]) if count>1 else None}
    path=OUT/output
    if path.exists():assert read(path)==value
    else:save(path,value)
    print('selected',output,chosen,flush=True)

def main():
    parser=argparse.ArgumentParser();parser.add_argument('action',choices=['optimize','score','select'])
    parser.add_argument('phase',choices=['broad','refine','fine','hyper','hyper_fine'])
    parser.add_argument('--worker',type=int,default=0);parser.add_argument('--workers',type=int,default=1)
    a=parser.parse_args();freeze()
    if a.action=='score':score(a.phase,a.worker,a.workers);return
    if a.action=='select':
        settings={'broad':(8,'promotion.json',2),'refine':(4,'fine-selection.json',0),
                  'fine':(2,'hyper-starts.json',0),'hyper':(2,'hyper-selection.json',0)}
        choose(a.phase,*settings[a.phase]);return
    full=prepare();cutoff=read(OUT/'plan.json')['stages'][a.phase].get('sample_cutoff')
    if cutoff is not None:
        ids=[i for i,c in enumerate(full.cases) if c['sample']<cutoff];surface=full.subset(ids)
    else:surface=full
    for seed,t,tail in configs(a.phase)[a.worker::a.workers]:
        optimize(seed,surface,a.phase,read(OUT/'plan.json')['stages'][a.phase],t,tail)

if __name__=='__main__':main()
