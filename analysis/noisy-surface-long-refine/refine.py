"""Long refinements adapted from the previously qualified exact-memo trainer.

Same finite-waveform objective and analytic gradients; longer iteration cap,
ten-times tighter stopping tolerance and rebuilt corridors between rounds.
"""
import argparse
import json
import time
from pathlib import Path
import numpy as np
from scipy.optimize import minimize,linear_sum_assignment
from experiment import OUT,ROOT,save,digest,prepare,grid,Corridor,physical_screen,pilot_model,freeze,WEIGHTS,read,layouts
from experiment import HERE,PRIOR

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
          bounds=list(zip(lower,upper)),callback=callback,options={'maxiter':maxiter,'ftol':2e-7,'disp':False})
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
      'source_plan_sha256':digest(OUT/'plan.json'),
      'origin_path':seed.get('origin_path'),'origin_sha256':seed.get('origin_sha256')}
    assert value['physical']['feasible'];save(path,value)
    if checkpoint.exists():checkpoint.unlink()
    print('finished',phase,seed['id'],'seconds',round(value['elapsed_seconds'],1),flush=True)
    return value

def candidate(seed,surface,plan):
    rounds=[];stable=0;reason='Maximum rebuilt rounds reached'
    current=seed.copy();config=plan['refinement']
    for round_index in range(config['max_rounds']):
        result=optimize(current,surface,f'round-{round_index}',
            {'directions':[config['directions']],'maxiter':[config['iterations_per_round']]})
        stage=result['stages'][-1]
        improvement=(stage['initial_objective']-stage['retained_objective'])/max(stage['initial_objective'],1e-12)
        stalled=(stage['solver_success'] and result['maximum_displacement_mm']<.1 and improvement<1e-4)
        stable=stable+1 if stalled else 0
        rounds.append({'index':round_index,'path':f'round-{round_index}/{seed["id"]}.json',
          'sha256':digest(OUT/f'round-{round_index}'/(seed['id']+'.json')),
          'relative_retained_improvement':improvement,'retained_pose_stalled':stalled})
        current=result
        if stable>=2:
            reason='Two consecutive rebuilt corridors retained a stable pose with successful solver exits'
            break
    value={'id':seed['id'],'start_id':seed['start_id'],'path':rounds[-1]['path'],'rounds':rounds,
      'stop_reason':reason,'last_solver_success':current['stages'][-1]['solver_success'],
      'rebuilt_retained_pose_stable':stable>=2,'source_plan_sha256':digest(OUT/'plan.json')}
    save(OUT/'candidates'/(seed['id']+'.json'),value)
    print('CANDIDATE COMPLETE',seed['id'],'from',seed['start_id'],'rounds',len(rounds),
          'objective',current['stages'][-1]['retained_objective'],'stable',stable>=2,flush=True)
    return value

def collect(plan):
    finalists=[]
    for seed in plan['starts']:
        c=read(OUT/'candidates'/(seed['id']+'.json'));assert c['source_plan_sha256']==digest(OUT/'plan.json')
        assert digest(ROOT/seed['origin_path'])==seed['origin_sha256']
        for r in c['rounds']:
            assert digest(OUT/r['path'])==r['sha256']
            value=read(OUT/r['path']);assert physical_screen(value)['feasible']
            assert value['source_plan_sha256']==digest(OUT/'plan.json')
            assert value['execution_sha256']==digest(Path(__file__))
        finalists.append(c)
    save(OUT/'training-done.json',{'completed_utc':time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime()),
      'source_plan_sha256':digest(OUT/'plan.json'),'full_training_unique_calls':3000,'noise_repetitions':2,
      'finalists':finalists,'all_retained_poses_exactly_feasible':True,
      'interpretation':'Full-data continuation completed; local solver status is separate from rebuilt-pose stalling. No fresh-call superiority claim.'})

def score(worker,workers):
    surface=prepare();mapping=layouts()
    for n in [4096,8192]:
        directions=grid(n);denom=normalize(surface,directions)
        for name,c in list(mapping.items())[worker::workers]:
            path=OUT/'scores'/f'{name}-{n}.json'
            if path.exists():continue
            loss,gradient,cases=surface.evaluate(c['positions_mm'],directions)
            save(path,{'id':name,'directions':n,'unique_calls':3000,'noise_realizations':6000,
              'losses_rad2':loss.tolist(),'normalized_losses':(loss/denom).tolist(),
              'objective':float(WEIGHTS@(loss/denom)),'tail_mass_per_snr':cases[:,:,1].mean(axis=0).tolist(),
              'unconstrained_gradient_per_mm':((WEIGHTS/denom)@gradient).tolist(),
              'positions_mm':c['positions_mm'],'source_plan_sha256':digest(OUT/'plan.json')})
            print('FULL TRAINING SCORE',name,n,round(float(WEIGHTS@(loss/denom)),7),flush=True)

def main():
    p=argparse.ArgumentParser();p.add_argument('action',choices=['train','collect','score'])
    p.add_argument('--worker',type=int,default=0);p.add_argument('--workers',type=int,default=2);a=p.parse_args()
    plan=freeze()
    if a.action=='collect':collect(plan)
    elif a.action=='score':score(a.worker,a.workers)
    else:
        surface=prepare()
        for seed in plan['starts'][a.worker::a.workers]:candidate(seed,surface,plan)

if __name__=='__main__':main()
