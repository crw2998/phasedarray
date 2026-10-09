"""Independent surface quadrature and hard-peak numerical checks."""
import argparse
import json
import time
import sys
import numpy as np
from model import OUT,HERE,save,digest,prepare,grid,read,realization,Surface,cache_curves,sim
sys.path.insert(0,str(HERE))
from evaluate import layouts

def quadrature():
    bindings={str(p):digest(p) for p in [HERE/'numerics.py',HERE/'model.py',HERE/'surface_kernel.c',
              OUT/'training-calls.json',*[OUT/(name+'.json') for name in layouts('screen') if name.startswith('surface-')]]}
    path=OUT/'quadrature-audit.json'
    if path.exists() and json.loads(path.read_text()).get('source_sha256')==bindings:
        print('quadrature audit already complete with current inputs',flush=True)
        return
    surface=prepare()
    indices=[i for i,c in enumerate(surface.calls) if c['sample']<2 and c['noise_rep']==0]
    small=surface.subset(indices);mapping=layouts('screen');checks=[];began=time.perf_counter()
    for name,c in mapping.items():
        temperatures=[c['temperature']] if 'temperature' in c else [.01,.03,.10]
        penalties=[c['tail_penalty_rad2']] if 'tail_penalty_rad2' in c else [0.,1.]
        for t in temperatures:
            for tail in penalties:
                records=[]
                for n in [2048,4096,8192]:
                    value,jac,cases=small.evaluate(c['positions_mm'],grid(n),t,tail)
                    records.append({'directions':n,'loss_rad2':value,'tail_mass':float(cases[:,1].mean()),
                                    'gradient':jac.tolist()})
                relative=abs(records[-1]['loss_rad2']-records[-2]['loss_rad2'])/max(records[-1]['loss_rad2'],1e-8)
                checks.append({'geometry':name,'temperature':t,'tail_penalty_rad2':tail,'records':records,
                               '4096_to_8192_relative_loss_change':relative})
        print('quadrature audit',name,flush=True)
    save(path,{'source_sha256':bindings,'training_cases':len(indices),'checks':checks,'elapsed_seconds':time.perf_counter()-began,
         'interpretation':'Quadrature sensitivity on a fixed balanced subset; no claim of full-grid or optimizer convergence.'})

def hard_peak(stage):
    data=read(OUT/(stage+'.json.gz'));mapping=layouts(stage)
    checks=[];began=time.perf_counter();selected=[]
    for name in mapping:
        for kind in sim.TYPES:
            selected.append(max((r for r in data['rows'] if r['geometry']==name and r['type']==kind and r['snr_db']==-15.),
                                key=lambda r:r['error_deg']))
    for row in selected:
        seed,sample,ti=map(int,row['call_id'].split('-'))
        spectrum,f,noise,rms,meta=realization(seed,sample,ti)
        p=np.array(mapping[row['geometry']]['positions_mm']);p=(p-p.mean(axis=0))/1000
        u=np.array(meta['source']);amplitude=rms*10**(-row['snr_db']/20)
        channels=spectrum[None]*np.exp(2j*np.pi*f*(p@u/sim.SPEED)[:,None])+noise*amplitude
        fine=sim.CorrelationSearch(mapping[row['geometry']]['positions_mm'],1.,32,target=8192,upsample=16)
        fine.set_channels(channels);estimate,_,_=fine.estimate()
        old=np.array(row['estimated_direction']);direct=sim.direct_scores(fine,channels,[old,estimate])
        norm=max(float(np.max(np.abs(direct))),1.)
        surface=Surface(cache_curves(spectrum,noise)[None],[u],[amplitude])
        check_grid=np.r_[grid(24),u[None],old[None],estimate[None]]
        cached=surface.scores(mapping[row['geometry']]['positions_mm'],check_grid)[0]
        exact=sim.direct_scores(fine,channels,check_grid)/(32*np.sum(np.abs(spectrum)**2))
        checks.append({'geometry':row['geometry'],'call_id':row['call_id'],'type':row['type'],
           'original_error_deg':row['error_deg'],'fine_error_deg':float(sim.angle_deg(estimate,u)),
           'fine_direction_change_deg':float(sim.angle_deg(estimate,old)),
           'relative_direct_objective_deficit':max(0.,float(direct[1]-direct[0]))/norm,
           'maximum_noisy_surface_vs_direct_score_error':float(np.max(np.abs(cached-exact)))})
        if len(checks)%10==0:print('hard peak audit',stage,len(checks),'/',len(selected),flush=True)
    passed=all(c['fine_direction_change_deg']<.5 and c['relative_direct_objective_deficit']<.001 and
               c['maximum_noisy_surface_vs_direct_score_error']<.001 for c in checks)
    save(OUT/(stage+'-numerical-audit.json'),{'capture_sha256':digest(OUT/(stage+'.json.gz')),
         'checks':checks,'passed':passed,'elapsed_seconds':time.perf_counter()-began})
    print('hard peak audit passed',stage,passed,flush=True)

def main():
    ap=argparse.ArgumentParser();ap.add_argument('stage',choices=['quadrature','screen','confirm']);a=ap.parse_args()
    if a.stage=='quadrature':quadrature()
    else:hard_peak(a.stage)

if __name__=='__main__':main()
