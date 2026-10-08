"""Multistart constrained coordinate refinement on 3,000 frozen calls."""
import argparse
import json
from pathlib import Path
import sys
import time
import numpy as np
from scipy.optimize import minimize
from core import (FixedLoss, OUT, ROOT, save, source_bindings, TRAIN_SEEDS, HOLDOUT_SEEDS, TYPES)
from corridor import Corridor, physical_screen

START_IDS=['current-split','x-stretch-140-mixed-jacks','wide-irregular-ellipse',
           'wide-irregular-corners','random-ellipse-0041','random-ellipse-0001']


def cone_directions(loss):
    phases=np.arange(8)*np.pi/4
    t=loss.tangents
    tangents=np.cos(phases)[None,:,None]*t[:,:,0][:,None,:]+np.sin(phases)[None,:,None]*t[:,:,1][:,None,:]
    angle=np.deg2rad(20.0001)
    dirs=np.cos(angle)*loss.sources[:,None,:]+np.sin(angle)*tangents
    dirs[:,:,2]=np.maximum(dirs[:,:,2],0)
    return dirs/np.linalg.norm(dirs,axis=-1)[:,:,None]


def stats(values):
    tail=np.sort(values)[-len(values)//10:]
    return np.array([values.mean(),tail.mean()])


def global_audit(loss,p,cone):
    hard,peaks=loss.global_peaks(p)
    response=loss.responses(p,cone)
    allowed=np.einsum('nd,nkd->nk',loss.sources,cone)<=np.cos(np.deg2rad(20))+1e-12
    hard=np.maximum(hard,np.where(allowed,response,-1e4).max(axis=1))
    return stats(hard),hard,peaks


class Memo:
    def __init__(self,loss,directions,normalization):
        self.loss=loss;self.directions=directions;self.normalization=normalization;self.x=None;self.evaluations=0

    def get(self,x):
        if self.x is None or not np.array_equal(x,self.x):
            local,gradient=self.loss.local(x)
            ambiguity,ambiguity_grad,hard=self.loss.ambiguity(x,self.directions)
            self.value=(local/self.normalization,gradient/self.normalization,ambiguity,ambiguity_grad,hard)
            self.x=np.array(x).copy();self.evaluations+=1
        return self.value


def optimize_one(seed,loss,reference,reference_stats,reference_peaks,cone,stages=3,maxiter=60):
    began=time.perf_counter();p=np.array(seed['positions_mm']).ravel()
    initial_local=loss.local(p)[0]
    seed_stats,_,seed_peaks=global_audit(loss,p,cone)
    rng=np.random.default_rng(302113)
    az=rng.uniform(0,2*np.pi,(len(loss.calls),8));z=rng.uniform(0,1,(len(loss.calls),8))
    random=np.stack((np.sqrt(1-z*z)*np.cos(az),np.sqrt(1-z*z)*np.sin(az),z),axis=-1)
    active=np.concatenate((reference_peaks,seed_peaks,cone,random),axis=1)
    history=[];stage_records=[];current={**seed,'positions_mm':p.reshape(8,3).tolist()}
    for stage in range(stages):
        corridor=Corridor(current)
        reference_active=loss.ambiguity(reference,active,gradient=False)[0]
        caps=np.maximum(reference_stats+.005,reference_active+.0001)
        memo=Memo(loss,active,loss.local(reference)[0])
        best=None
        def accept(x):
            nonlocal best
            value=memo.get(x)
            linear=float(corridor.margins(x).min());ball=float(corridor.balls(x).min())
            ambiguity_feasible=bool(np.all(value[2]<=caps+1e-7))
            if linear>=-1e-7 and ball>=-1e-7 and ambiguity_feasible:
                candidate={**seed,'positions_mm':np.array(x).reshape(8,3).tolist()}
                if physical_screen(candidate)['feasible'] and (best is None or value[0]<best[0]):
                    best=(value[0],np.array(x).copy())
            history.append({'stage':stage,'iteration':len([r for r in history if r['stage']==stage]),
                'normalized_local_loss':value[0],'ambiguity':value[2].tolist(),
                'linear_margin_mm':linear,'cable_margin_mm':ball,'active_ambiguity_feasible':ambiguity_feasible})
            if len(history)%10==0:print(seed['id'],'stage',stage,'iterations',len(history),'local',round(value[0],4),'ambiguity',np.round(value[2],4),flush=True)
        accept(p)
        constraints=[{'type':'ineq','fun':corridor.margins,'jac':lambda x:corridor.a},
                     {'type':'ineq','fun':corridor.balls,'jac':corridor.ball_jacobian},
                     {'type':'ineq','fun':lambda x:caps-memo.get(x)[2],'jac':lambda x:-memo.get(x)[3]}]
        lower=np.maximum(p-12,np.tile([-112.,-78.,0.],8));upper=np.minimum(p+12,np.tile([112.,78.,32.],8))
        result=minimize(lambda x:memo.get(x)[0],p,jac=lambda x:memo.get(x)[1],method='SLSQP',
            bounds=list(zip(lower,upper)),constraints=constraints,callback=accept,
            options={'maxiter':maxiter,'ftol':1e-7,'disp':False})
        accept(result.x)
        if best is not None:p=best[1]
        current={**seed,'positions_mm':p.reshape(8,3).tolist()}
        audit,_,new_peaks=global_audit(loss,p,cone)
        stage_records.append({'stage':stage,'solver_success':bool(result.success),'solver_message':str(result.message),
            'solver_iterations':int(result.nit),'loss_evaluations':memo.evaluations,'linear_planes':len(corridor.a),
            'active_directions_per_call':active.shape[1],'active_caps':caps.tolist(),
            'global_hard_ambiguity':audit.tolist(),'global_ambiguity_feasible':bool(np.all(audit<=reference_stats+.005+1e-7)),
            'found_active_feasible_point':best is not None})
        print('stage finished',seed['id'],stage,'global',np.round(audit,5),'solver',result.message,flush=True)
        active=np.concatenate((active,new_peaks[:,:4]),axis=1)
    final_stats,hard,_=global_audit(loss,p,cone)
    physical=physical_screen(current);final_local=loss.local(p)[0]
    record={'id':'gradient-'+seed['id'],'start_id':seed['id'],'positions_mm':p.reshape(8,3).tolist(),
        'module_yaw_deg':seed['module_yaw_deg'],'controller_bottom_face_xyz_mm':seed['controller_bottom_face_xyz_mm'],
        'initial_local_rad2':initial_local,'final_local_rad2':final_local,'local_fraction_improvement':1-final_local/initial_local,
        'initial_global_ambiguity':seed_stats.tolist(),'final_global_ambiguity':final_stats.tolist(),
        'reference_global_ambiguity':reference_stats.tolist(),
        'global_ambiguity_feasible':bool(np.all(final_stats<=reference_stats+.005+1e-7)),
        'physical':physical,'stages':stage_records,'history':history,'elapsed_seconds':time.perf_counter()-began,
        'status':'Numerical acoustic proposal; new CAD, mounts and actual cable bends not qualified.'}
    save(OUT/(record['id']+'.json'),record)
    np.savez_compressed(OUT/(record['id']+'-constraints.npz'),active_directions=active,hard_ambiguity=hard)
    return record


def main():
    ap=argparse.ArgumentParser();ap.add_argument('--stages',type=int,default=3);ap.add_argument('--maxiter',type=int,default=60);args=ap.parse_args()
    assert not set(TRAIN_SEEDS)&set(HOLDOUT_SEEDS)
    loss=FixedLoss();catalog=json.loads((ROOT/'analysis/full-width-search/results/catalog.json').read_text())
    byid={c['id']:c for c in catalog['candidates']};reference=np.array(byid['current-split']['positions_mm']).ravel()
    cone=cone_directions(loss);reference_stats,reference_hard,reference_peaks=global_audit(loss,reference,cone)
    np.savez_compressed(OUT/'reference-ambiguity.npz',hard=reference_hard,peaks=reference_peaks,cone=cone)
    plan={'source_sha256':source_bindings(),'training_seeds':TRAIN_SEEDS,'holdout_seeds':HOLDOUT_SEEDS,
          'training_calls':3000,'holdout_calls':3000,'call_type_weights':dict.fromkeys(TYPES,.2),
          'starting_layouts':START_IDS,'stages':args.stages,'iterations_per_stage':args.maxiter,
          'reference_global_ambiguity':reference_stats.tolist(),
          'settings':{'objective_snr_db':-10,'height_bounds_mm':[0,32],'pcb_frame_bounds_mm':{'x':[-112,112],'y':[-78,78]},
                      'maximum_cable_allowance_mm':145,'ambiguity_mean_and_worst10_margin':.005,'temperature':.002,
                      'global_grid_deg':5,'source_exclusion_deg':20,'stage_trust_radius_per_coordinate_mm':12},
          'selection_policy':'On600 training calls, rank moderate-SNR p95 among candidates with -15dB >=20deg rate no more than0.5pp above current; preselect primary and secondary before holdout.',
          'holdout_snrs_db':[-15,-10,0],'stress_snr_db':-20,'stress_calls':1000,
          'limitations':['Fixed board yaws per start; all24 acoustic coordinates vary.',
              'Convex conservative separating corridors may exclude otherwise feasible placements.',
              'Global hard coherence checks are grid-based surrogates, not a guarantee about true noise-induced failures.']}
    if (OUT/'plan.json').exists():
        old=json.loads((OUT/'plan.json').read_text())
        if old!=plan:raise ValueError('Refusing resume with changed inputs or settings')
    save(OUT/'plan.json',plan);records=[]
    print('reference ambiguity',reference_stats,flush=True)
    for name in START_IDS:
        path=OUT/('gradient-'+name+'.json')
        if path.exists():
            record=json.loads(path.read_text());print('resuming after',name,flush=True)
        else:record=optimize_one(byid[name],loss,reference,reference_stats,reference_peaks,cone,args.stages,args.maxiter)
        records.append(record);save(OUT/'optimization.json',{'plan':plan,'completed_starts':records})
    print('all starts complete',flush=True)


if __name__=='__main__':main()
