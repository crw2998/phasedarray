"""Small matched temperature/tail-penalty pilot; physical constraints unchanged."""
import argparse
import json
import time
import numpy as np
from scipy.optimize import minimize
from model import (HERE,ROOT,OUT,prepare,grid,starting_layouts,save,digest,
                   Corridor,physical_screen,TRAIN_SEEDS,TRAIN_COUNT,TRAIN_SNRS,
                   NOISE_REPS,SCREEN_SEEDS,CONFIRM_SEEDS)

TEMPERATURES=(.01,.03,.10)
TAIL_PENALTIES=(0.,1.)
GRIDS=(1024,2048)
MAXITER=18

def variants():
    return [{'id':f'surface-{si}-t{t:g}-tail{tail:g}', 'start_index':si,
             'temperature':t,'tail_penalty_rad2':tail}
            for si in range(2) for t in TEMPERATURES for tail in TAIL_PENALTIES]

def plan():
    OUT.mkdir(exist_ok=True)
    sources=[HERE/'model.py',HERE/'surface_kernel.c',HERE/'pilot.py',HERE/'evaluate.py',
             HERE.parent/'call-localization/simulate.py',
             HERE.parent/'gradient-layout-search/corridor.py']
    value={'study':'Exploratory noisy surface-mass loss temperature pilot',
           'training':{'seeds':TRAIN_SEEDS,'samples_per_type_seed':TRAIN_COUNT,
             'unique_calls':len(TRAIN_SEEDS)*TRAIN_COUNT*5,'noise_repetitions':NOISE_REPS,
             'snr_db':TRAIN_SNRS,'equal_snr_weight':True},
           'variants':variants(),'starting_layouts':starting_layouts(),
           'loss':'Mean sum_j softmax(R_j/T) * (angular_error_rad^2 + lambda*I(error>=20deg)), equal-solid-angle grid',
           'score_units':'Cross-only SRP divided by 32*full-event source spectral energy; noiseless true score = 0.875',
           'temperature_note':'Absolute normalized-score units, not posterior probability calibration.',
           'optimization':{'quadrature_directions_per_stage':GRIDS,'maxiter_per_stage':MAXITER,
             'xyz_trust_mm':10,'coordinate_parameter_scale_mm':10,'ftol':1e-5,
             'method':'SLSQP; best exactly physically feasible iterate retained; all 24 XYZ free, yaws fixed'},
           'screen':{'seeds':SCREEN_SEEDS,'samples_per_type_seed':40,'unique_calls':600,
             'snr_db':[-18.,-15.,-10.],'estimator':'Existing real hard-peak SRP, 3deg grid,12 refined maxima',
             'interpretation':'Exploratory matched comparisons, no confident ranking of rare failure rates'},
           'confirmation':{'seeds':CONFIRM_SEEDS,'samples_per_type_seed':100,'unique_calls':3000,
             'snr_db':[-15.,-10.],'finalists':2,
             'selection':'Lowest screen weak (-18,-15) average squared angular error in each starting-layout family; frozen before confirmation',
             'interpretation':'Fresh descriptive check; no automatic fixture replacement'},
           'source_sha256':{str(p.relative_to(ROOT)):digest(p) for p in sources}}
    value=json.loads(json.dumps(value))
    path=OUT/'plan.json'
    if path.exists() and json.loads(path.read_text())!=value:raise ValueError('Frozen pilot plan differs')
    if not path.exists():save(path,value)
    return value

def optimize_one(config,surface):
    seed=starting_layouts()[config['start_index']]
    path=OUT/(config['id']+'.json')
    if path.exists():return json.loads(path.read_text())
    t=config['temperature'];tail=config['tail_penalty_rad2']
    p=np.array(seed['positions_mm']).ravel();began=time.perf_counter()
    stages=[];trace=[]
    for stage,n in enumerate(GRIDS):
        current={**seed,'positions_mm':p.reshape(8,3).tolist()}
        corridor=Corridor(current);origin=p.copy();directions=grid(n)
        initial=surface.evaluate(p,directions,t,tail)[0]
        normalization=max(initial,.01)
        memo_x=None;memo_value=None;evaluations=0
        best=(initial,p.copy());iteration=0
        def evaluate(y):
            nonlocal memo_x,memo_value,evaluations
            if memo_x is None or not np.array_equal(y,memo_x):
                x=origin+10*np.asarray(y)
                value,jac,cases=surface.evaluate(x,directions,t,tail)
                memo_x=np.array(y).copy();memo_value=(value,jac,cases);evaluations+=1
            return memo_value
        def accept(y):
            nonlocal best,iteration
            x=origin+10*np.asarray(y);v=evaluate(y)
            linear=float(corridor.margins(x).min());ball=float(corridor.balls(x).min())
            if linear>=-1e-7 and ball>=-1e-7 and v[0]<best[0]:
                candidate={**seed,'positions_mm':x.reshape(8,3).tolist()}
                if physical_screen(candidate)['feasible']:best=(v[0],x.copy())
            trace.append({'stage':stage,'iteration':iteration,'loss_rad2':v[0],
                          'tail_mass':float(v[2][:,1].mean()),'linear_margin_mm':linear,'cable_margin_mm':ball})
            iteration+=1
            if iteration%6==0:print(config['id'],'stage',stage,'iteration',iteration,'loss',round(v[0],5),flush=True)
        lower=np.maximum(-10,np.tile([-112.,-78.,0.],8)-origin)/10
        upper=np.minimum(10,np.tile([112.,78.,32.],8)-origin)/10
        constraints=[{'type':'ineq','fun':lambda y:corridor.margins(origin+10*y),'jac':lambda y:10*corridor.a},
                     {'type':'ineq','fun':lambda y:corridor.balls(origin+10*y),'jac':lambda y:10*corridor.ball_jacobian(origin+10*y)}]
        result=minimize(lambda y:evaluate(y)[0]/normalization,np.zeros(24),
                        jac=lambda y:10*evaluate(y)[1]/normalization,
                        bounds=list(zip(lower,upper)),constraints=constraints,method='SLSQP',callback=accept,
                        options={'maxiter':MAXITER,'ftol':1e-5,'disp':False})
        accept(result.x);p=best[1]
        stages.append({'stage':stage,'directions':n,'initial_loss_rad2':initial,'best_loss_rad2':best[0],
                       'solver_success':bool(result.success),'solver_message':str(result.message),
                       'solver_iterations':int(result.nit),'evaluations':evaluations})
    final={**seed,**config,'start_id':seed['id'],'positions_mm':p.reshape(8,3).tolist()}
    final['physical']=physical_screen(final)
    if not final['physical']['feasible']:raise AssertionError('Infeasible final geometry')
    final['stages']=stages;final['trace']=trace;final['elapsed_seconds']=time.perf_counter()-began
    final['maximum_microphone_displacement_mm']=float(np.max(np.linalg.norm(p.reshape(8,3)-seed['positions_mm'],axis=1)))
    final['source_plan_sha256']=digest(OUT/'plan.json')
    save(path,final)
    print('optimized',config['id'],'elapsed',round(final['elapsed_seconds'],1),'feasible',True,flush=True)
    return final

def main():
    ap=argparse.ArgumentParser();ap.add_argument('--worker',type=int,default=0);ap.add_argument('--workers',type=int,default=1)
    args=ap.parse_args();plan();surface=prepare()
    for config in variants()[args.worker::args.workers]:optimize_one(config,surface)

if __name__=='__main__':main()
