"""Refine strictly inside clearance boundaries; preserve the frozen acoustic model."""
import argparse
import importlib.util
import json
from pathlib import Path
import sys
import time
import numpy as np
from scipy.optimize import minimize
from experiment import HERE,ROOT,OUT,PRIOR,WEIGHTS,freeze,read,save,digest,prepare,physical_screen,references,CONFIRM_SEEDS

spec=importlib.util.spec_from_file_location('qualified_continuation_core',HERE/'refine.py')
core=importlib.util.module_from_spec(spec);spec.loader.exec_module(core)
RawCorridor=core.Corridor
GOUT=OUT/'guarded'
GUARD=1e-4
LAST_CORRIDOR=None
LAST_SOLVER=None

class GuardedCorridor:
    def __init__(self,candidate):
        global LAST_CORRIDOR
        self.raw=RawCorridor(candidate);self.x0=self.raw.x0;self.a=self.raw.a
        LAST_CORRIDOR=self
    def margins(self,x):return self.raw.margins(x)-GUARD
    def balls(self,x):return self.raw.balls(x)-GUARD
    def ball_jacobian(self,x):return self.raw.ball_jacobian(x)

def repair(x,corridor):
    """Projection with positive real clearance and the actual XYZ/trust bounds."""
    lower=np.maximum(corridor.x0-10,np.tile([-112.,-78.,0.],8))
    upper=np.minimum(corridor.x0+10,np.tile([112.,78.,32.],8))
    if (corridor.margins(x).min()>=-1e-8 and corridor.balls(x).min()>=-1e-8 and
        np.all(x>=lower-1e-8) and np.all(x<=upper+1e-8)):return x,0.
    origin=corridor.x0;target=np.asarray(x)-origin
    constraints=[{'type':'ineq','fun':lambda y:corridor.margins(origin+y),'jac':lambda y:corridor.a},
        {'type':'ineq','fun':lambda y:corridor.balls(origin+y),'jac':lambda y:corridor.ball_jacobian(origin+y)}]
    result=minimize(lambda y:.5*np.sum((y-target)**2),np.clip(target,lower-origin,upper-origin),
        jac=lambda y:y-target,constraints=constraints,bounds=list(zip(lower-origin,upper-origin)),
        method='SLSQP',options={'maxiter':100,'ftol':1e-13,'disp':False})
    proposed=origin+result.x
    if (corridor.margins(proposed).min()<-1e-8 or corridor.balls(proposed).min()<-1e-8 or
        np.any(proposed<lower-1e-8) or np.any(proposed>upper+1e-8)):return None,None
    return proposed,float(np.linalg.norm(proposed-x))

def minimize_record(*args,**kwargs):
    global LAST_SOLVER
    result=minimize(*args,**kwargs);LAST_SOLVER=result
    return result

def freeze_guard():
    old=freeze();assert (OUT/'training-done.json').exists(),'Finish the original continuation before freezing guarded inputs'
    originals=read(OUT/'training-done.json')['finalists'];seeds=[]
    for item in originals:
        path=OUT/item['path'];c=read(path)
        seeds.append({**{k:c[k] for k in core.FIELDS},'id':c['id'],'start_id':c['start_id'],'family':c['family'],
          'origin_path':str(path.relative_to(ROOT)),'origin_sha256':digest(path)})
    value={'study':'Positive clearance guard corrects closed-boundary rejection in full-data refinements',
      'original_plan_sha256':digest(OUT/'plan.json'),'starting_poses':seeds,'guard_mm':GUARD,
      'training':old['training'],'refinement':{'directions':4096,'max_rounds':2,'iterations_per_round':100,'ftol':2e-7,
        'early_stop':'Stop after successful solver exit, <0.1mm retained movement and <1e-4 relative loss improvement; retain solver-end feasibility and retained/end distance separately.',
        'projection':'Positive100nm margin in linear/cable constraints; unchanged strict physical predicates, explicit global XYZ and +-10mm trust bounds.'},
      'evaluation':old['evaluation'],'mechanical':old['mechanical'],
      'interpretation':'Correction and extra refinements fixed before any new holdout calls are captured or examined; statistical criteria remain unchanged.',
      'source_sha256':{**old['source_sha256'],str((HERE/'guarded.py').relative_to(ROOT)):digest(HERE/'guarded.py'),
        str((HERE/'guarded_pipeline.py').relative_to(ROOT)):digest(HERE/'guarded_pipeline.py'),
        str((HERE/'report.py').relative_to(ROOT)):digest(HERE/'report.py'),
        str((HERE/'test_guarded.py').relative_to(ROOT)):digest(HERE/'test_guarded.py'),
        str((OUT/'clearance-diagnostic.json').relative_to(ROOT)):digest(OUT/'clearance-diagnostic.json')}}
    value=json.loads(json.dumps(value));GOUT.mkdir(exist_ok=True);path=GOUT/'plan.json'
    if path.exists():assert read(path)==value,'Guard correction protocol differs'
    else:save(path,value)
    return value

def train(index):
    plan=freeze_guard();surface=prepare();seed=plan['starting_poses'][index]
    core.OUT=GOUT;core.Corridor=GuardedCorridor;core.repair=repair;core.minimize=minimize_record
    current=seed.copy();rounds=[];reason='Maximum extra guarded rounds reached'
    for round_index in range(2):
        phase=f'round-{round_index}';path=GOUT/phase/(seed['id']+'.json')
        if path.exists():c=read(path)
        else:
            c=core.optimize(current,surface,phase,{'directions':[4096],'maxiter':[100]})
            end=LAST_CORRIDOR.x0+10*np.asarray(LAST_SOLVER.x)
            endpoint=physical_screen({**current,'positions_mm':end.reshape(8,3).tolist()})
            c['guard_execution_sha256']=digest(HERE/'guarded.py')
            c['solver_endpoint_positions_mm']=end.reshape(8,3).tolist()
            c['solver_endpoint_physically_feasible']=endpoint['feasible']
            c['solver_endpoint_reasons']=endpoint['reasons']
            c['retained_to_solver_endpoint_max_mm']=float(np.max(np.linalg.norm(np.array(c['positions_mm'])-end.reshape(8,3),axis=1)))
            save(path,c)
        s=c['stages'][-1];improvement=(s['initial_objective']-s['retained_objective'])/max(s['initial_objective'],1e-12)
        stable=(s['solver_success'] and c['solver_endpoint_physically_feasible'] and
                c['retained_to_solver_endpoint_max_mm']<.001 and c['maximum_displacement_mm']<.1 and improvement<1e-4)
        rounds.append({'index':round_index,'path':str(path.relative_to(GOUT)),'sha256':digest(path),
          'relative_retained_improvement':improvement,'retained_endpoint_stable':stable})
        current=c
        if stable:reason='Guarded retained point and feasible solver endpoint are stable';break
    save(GOUT/'candidates'/(seed['id']+'.json'),{'id':seed['id'],'start_id':seed['start_id'],'path':rounds[-1]['path'],
      'rounds':rounds,'stop_reason':reason,'last_solver_success':current['stages'][-1]['solver_success'],
      'guarded_retained_endpoint_stable':rounds[-1]['retained_endpoint_stable'],'source_plan_sha256':digest(GOUT/'plan.json')})
    print('GUARDED CANDIDATE COMPLETE',seed['id'],current['stages'][-1]['retained_objective'],flush=True)

def collect():
    plan=freeze_guard();items=[]
    for seed in plan['starting_poses']:
        c=read(GOUT/'candidates'/(seed['id']+'.json'))
        assert c['source_plan_sha256']==digest(GOUT/'plan.json')
        for r in c['rounds']:
            assert digest(GOUT/r['path'])==r['sha256']
            value=read(GOUT/r['path']);assert physical_screen(value)['feasible']
            assert value['guard_execution_sha256']==digest(HERE/'guarded.py')
        items.append(c)
    save(GOUT/'training-done.json',{'completed_utc':time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime()),
      'finalists':items,'guard_plan_sha256':digest(GOUT/'plan.json'),'all_retained_poses_exactly_feasible':True})

def layouts():
    mapping=references()
    for item in read(GOUT/'training-done.json')['finalists']:mapping[item['id']]=read(GOUT/item['path'])
    assert len(mapping)==10 and all(physical_screen(c)['feasible'] for c in mapping.values())
    return mapping

def main():
    p=argparse.ArgumentParser();p.add_argument('action',choices=['freeze','train','collect','score','evaluate'])
    p.add_argument('--index',type=int);p.add_argument('--worker',type=int,default=0);p.add_argument('--workers',type=int,default=2)
    p.add_argument('--merge',action='store_true');a=p.parse_args()
    if a.action=='freeze':freeze_guard()
    elif a.action=='train':train(a.index)
    elif a.action=='collect':collect()
    elif a.action=='score':
        freeze_guard();core.OUT=GOUT;core.layouts=layouts;core.score(a.worker,a.workers)
    else:
        import capture
        freeze_guard();capture.OUT=OUT;capture.CONFIRM_SEEDS=CONFIRM_SEEDS;capture.layouts=lambda stage:layouts()
        if a.merge:capture.merge('confirm',a.workers)
        else:capture.run('confirm',a.worker,a.workers)

if __name__=='__main__':main()
