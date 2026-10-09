"""Paired fresh-call comparisons against the previous precision winner."""
import csv
import json
from pathlib import Path
import sys
import time
import numpy as np
from experiment import HERE,ROOT,PRIOR,OUT,read,save,digest,layouts,physical_screen,sim,pilot_model
from artifacts import read as read_compressed

TRAIN_RESULTS=OUT
if (OUT/'guarded/plan.json').exists():
    from guarded import layouts,GOUT
    TRAIN_RESULTS=GOUT

METRICS=['p95_deg','rms_deg','rate_ge20','rate_ge45']
SNRS=[-10.,-15.,-18.]
WINNER='previous-mass-04'

def metrics(e):
    return {'p95_deg':float(np.quantile(e,.95)),'rms_deg':float(np.sqrt(np.mean(e*e))),
      'rate_ge20':float(np.mean(e>=20)),'rate_ge45':float(np.mean(e>=45))}

def primary_score(candidate,winner):
    return float(np.sqrt(candidate[-10.]['p95_deg']/winner[-10.]['p95_deg']*
                         candidate[-15.]['p95_deg']/winner[-15.]['p95_deg']))

def paired_rate_interval(a,b,bootstrap_differences,threshold=20):
    count=int(np.sum((a>=threshold)!=(b>=threshold)))
    if not count:
        bound=float(-np.expm1(np.log(.05)/len(a)))
        return [-bound,bound],count,'Exact95 upper bound on unseen discordance probability'
    return np.quantile(bootstrap_differences,[.025,.975]).tolist(),count,'Type-stratified paired bootstrap nominal95'

def bootstrap(errors,labels,repetitions,seed):
    """Stream paired resamples, preserving matching across all layouts and SNRs."""
    rng=np.random.default_rng(seed)
    parts=[np.flatnonzero(labels==kind) for kind in np.unique(labels)]
    result={name:{snr:{k:np.empty(repetitions) for k in METRICS} for snr in SNRS} for name in errors}
    for start in range(0,repetitions,100):
        count=min(100,repetitions-start)
        indices=np.concatenate([ix[rng.integers(0,len(ix),(count,len(ix)))] for ix in parts],axis=1)
        for name in errors:
            for snr in SNRS:
                x=errors[name][snr][indices];target=result[name][snr]
                target['rms_deg'][start:start+count]=np.sqrt(np.mean(x*x,axis=1))
                target['rate_ge20'][start:start+count]=np.mean(x>=20,axis=1)
                target['rate_ge45'][start:start+count]=np.mean(x>=45,axis=1)
                target['p95_deg'][start:start+count]=np.quantile(x,.95,axis=1,overwrite_input=True)
        if (start+count)%2000==0:print('Paired bootstrap',start+count,'/',repetitions,flush=True)
    return result

def assess():
    plan=read(OUT/'plan.json');data=read_compressed(OUT/'confirm.json.gz');names=list(layouts())
    assert data['settings']['plan_sha256']==digest(OUT/'plan.json')
    call_ids=sorted(c['id'] for c in data['calls']);assert len(call_ids)==len(set(call_ids))==6000
    old_training=read(PRIOR/'results/training-calls.json')['cases']
    old_screen=read_compressed(PRIOR/'results/screen.json.gz')['calls']
    old_confirm=read_compressed(PRIOR/'results/confirm.json.gz')['calls']
    assert not set(call_ids)&{c['id'] for c in [*old_training,*old_screen,*old_confirm]}
    errors={};labels=None
    for name in names:
        errors[name]={}
        for snr in SNRS:
            rows=sorted((r for r in data['rows'] if r['geometry']==name and r['snr_db']==snr),key=lambda r:r['call_id'])
            assert [r['call_id'] for r in rows]==call_ids
            errors[name][snr]=np.array([r['error_deg'] for r in rows])
            assert np.isfinite(errors[name][snr]).all()
            current=np.array([r['type'] for r in rows])
            assert all(np.sum(current==kind)==1200 for kind in sim.TYPES)
            if labels is None:labels=current
            else:assert np.array_equal(labels,current)
    config=plan['evaluation']['bootstrap'];boots=bootstrap(errors,labels,config['replicates'],config['seed'])
    points={name:{snr:metrics(e) for snr,e in by_snr.items()} for name,by_snr in errors.items()}
    absolute=[];comparisons=[];candidates=[]
    for name in names:
        for snr in SNRS:
            ci={k:np.quantile(boots[name][snr][k],[.025,.975]).tolist() for k in METRICS}
            for threshold in [20,45]:
                if not np.any(errors[name][snr]>=threshold):ci[f'rate_ge{threshold}']=[0.,float(-np.expm1(np.log(.05)/6000))]
            absolute.append({'geometry':name,'snr_db':snr,'samples':6000,'metrics':points[name][snr],
              'individual95':ci,'zero_event_note':'Zero observed rates retain an exact one-sided upper bound.'})
    alternatives=[n for n in names if n not in ['current-split',WINNER]]
    for name in alternatives:
        for reference in ['current-split',WINNER]:
            for snr in SNRS:
                diff={k:points[name][snr][k]-points[reference][snr][k] for k in METRICS}
                ci={k:np.quantile(boots[name][snr][k]-boots[reference][snr][k],[.025,.975]).tolist() for k in METRICS}
                methods={}
                for threshold in [20,45]:
                    key=f'rate_ge{threshold}'
                    ci[key],count,method=paired_rate_interval(errors[name][snr],errors[reference][snr],
                        boots[name][snr][key]-boots[reference][snr][key],threshold)
                    methods[key]={'discordant_calls':count,'method':method}
                comparisons.append({'alternative':name,'reference':reference,'snr_db':snr,
                    'difference_alternative_minus_reference':diff,'individual_paired95':ci,'rate_methods':methods})
        score=primary_score(points[name],points[WINNER])
        score_draws=np.sqrt(boots[name][-10.]['p95_deg']/boots[WINNER][-10.]['p95_deg']*
                            boots[name][-15.]['p95_deg']/boots[WINNER][-15.]['p95_deg'])
        upper=float(np.quantile(score_draws,1-.05/len(alternatives)))
        guard=all(points[name][s]['p95_deg']<=1.05*points[WINNER][s]['p95_deg'] for s in [-10.,-15.])
        weak=next(c for c in comparisons if c['alternative']==name and c['reference']==WINNER and c['snr_db']==-15.)
        candidates.append({'id':name,'primary_precision_score':score,'individual_paired95':np.quantile(score_draws,[.025,.975]).tolist(),
          'bonferroni_one_sided_upper':upper,'family_candidates':len(alternatives),'per_level_5percent_point_guard':guard,
          'descriptive_precision_win':bool(score<1 and guard),'confirmed_precision_win':bool(upper<1 and guard),
          'minus15_rate_guard':bool(weak['individual_paired95']['rate_ge20'][1]<=.005),
          'stress_note':'-18 frequency/severity reported separately; no automatic precision veto.'})
    result={'confirm_sha256':digest(OUT/'confirm.json.gz'),'plan_sha256':digest(OUT/'plan.json'),
      'absolute':absolute,'comparisons':comparisons,'candidates':candidates,'hard_peak_estimates':len(data['rows']),
      'interval_note':'Individual95 for secondary metrics; primary score upper bounds use one-sided Bonferroni .05/8 and 10000 matched type-stratified bootstrap draws. Bootstrap coverage is approximate.',
      'interpretation':'Confirmed win concerns balanced -10/-15 p95 precision, not universal dominance, hardware qualification or real-world performance.'}
    save(OUT/'assessment.json',result)
    with (OUT/'confirm-summary.csv').open('w',newline='') as f:
        w=csv.writer(f,lineterminator='\n');w.writerow(['geometry','snr_db','type','samples','p95_deg','rms_deg','errors_ge20','rate_ge20','errors_ge45'])
        for r in data['summaries']:w.writerow([r['geometry'],r['snr_db'],r['type'],r['samples'],r['error_deg']['p95'],r['rms_deg'],r['large_error']['20']['count'],r['large_error']['20']['fraction'],r['large_error']['45']['count']])
    return result

def geometry_exports():
    from scipy.optimize import linear_sum_assignment
    from physical import module_bodies
    mapping=layouts();manufacturing=[];distances=[]
    for name,c in mapping.items():
        p=np.array(c['positions_mm']);xy=np.concatenate([module_bodies(q,y,i)[0]['xy'] for i,(q,y) in enumerate(zip(p,c['module_yaw_deg']))])
        height_groups=[]
        for z in sorted(p[:,2]):
            if not height_groups or z-height_groups[-1][0]>1.:height_groups.append([float(z)])
            else:height_groups[-1].append(float(z))
        physical=physical_screen(c)
        manufacturing.append({'id':name,'pcb_envelope_width_mm':float(np.ptp(xy[:,0])),
          'pcb_envelope_depth_mm':float(np.ptp(xy[:,1])),'mic_height_span_mm':float(np.ptp(p[:,2])),
          'height_groups_within1mm':height_groups,'height_group_count':len(height_groups),
          'max_conservative_cable_mm':physical['route_max_mm'],'physical_model_feasible':physical['feasible'],
          'note':'Descriptive geometry only; includes PCB rectangles but no printed supports or real cable bends.'})
        with (OUT/(name+'-coordinates.csv')).open('w',newline='') as f:
            w=csv.writer(f,lineterminator='\n');w.writerow(['microphone','x_mm','y_mm','z_mm','board_yaw_deg','controller_port'])
            for i,(q,y,cable) in enumerate(zip(p,c['module_yaw_deg'],physical['cables'])):w.writerow([i,*q,y,cable['controller_port']])
    names=list(mapping)
    for i,name in enumerate(names):
        for other in names[i+1:]:
            a=np.array(mapping[name]['positions_mm']);b=np.array(mapping[other]['positions_mm'])
            d=np.sum((a[:,None]-b[None])**2,axis=2);rows,cols=linear_sum_assignment(d)
            distances.append({'a':name,'b':other,'matched_acoustic_rms_mm':float(np.sqrt(d[rows,cols].mean()))})
    save(OUT/'geometry-properties.json',{'geometries':manufacturing,'distances':distances})

def numerical_audits():
    from population import realization,cache_curves,grid
    data=read_compressed(OUT/'confirm.json.gz');checks=[];mapping=layouts()
    for name,c in mapping.items():
        for kind in sim.TYPES:
            for snr in SNRS:
                row=max((r for r in data['rows'] if r['geometry']==name and r['type']==kind and r['snr_db']==snr),key=lambda r:r['error_deg'])
                seed,sample,ti=map(int,row['call_id'].split('-'));s,f,noise,rms,meta=realization(seed,sample,ti)
                p=np.array(c['positions_mm']);p=(p-p.mean(axis=0))/1000;u=np.array(meta['source'])
                channels=s[None]*np.exp(2j*np.pi*f*(p@u/sim.SPEED)[:,None])+noise*rms*10**(-snr/20)
                fine=sim.CorrelationSearch(c['positions_mm'],1.,32,target=8192,upsample=16);fine.set_channels(channels)
                estimate,_,_=fine.estimate();old=np.array(row['estimated_direction'])
                scores=sim.direct_scores(fine,channels,[old,estimate]);norm=max(float(np.max(np.abs(scores))),1.)
                directions=np.r_[grid(24),u[None],old[None],estimate[None]]
                surface=pilot_model.Surface(cache_curves(s,noise)[None],[u],[rms*10**(-snr/20)])
                cached=surface.scores(c['positions_mm'],directions)[0]
                exact=sim.direct_scores(fine,channels,directions)/(32*np.sum(np.abs(s)**2))
                checks.append({'geometry':name,'type':kind,'snr_db':snr,'call_id':row['call_id'],
                  'fine_direction_change_deg':float(sim.angle_deg(estimate,old)),
                  'relative_direct_objective_deficit':max(0.,float(scores[1]-scores[0]))/norm,
                  'maximum_cached_surface_vs_direct_score_error':float(np.max(np.abs(cached-exact)))})
                if len(checks)%15==0:print('Finer hard-peak checks',len(checks),'/150',flush=True)
    passed=all(c['fine_direction_change_deg']<.5 and c['relative_direct_objective_deficit']<.001 and
               c['maximum_cached_surface_vs_direct_score_error']<.001 for c in checks)
    save(OUT/'numerical-audit.json',{'passed':passed,'confirm_sha256':digest(OUT/'confirm.json.gz'),'checks':checks})
    assert passed,'Finer hard-peak search disagrees'

def figures():
    sys.path.insert(0,'/tmp/wide-plot-deps')
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib.patches import Polygon
    from physical import module_bodies
    data=read_compressed(OUT/'confirm.json.gz');mapping=layouts();names=list(mapping)
    colors=['#777777','#111111',*list(plt.get_cmap('tab10').colors)[:8]]
    fig,axes=plt.subplots(3,3,figsize=(15,11),layout='constrained')
    for row,snr in enumerate(SNRS):
        records=[next(r for r in data['summaries'] if r['geometry']==n and r['snr_db']==snr and r['type']=='mixture') for n in names]
        series=[[r['error_deg']['p95'] for r in records],[r['rms_deg'] for r in records],[100*r['large_error']['20']['fraction'] for r in records]]
        for col,y in enumerate(series):
            ax=axes[row,col];ax.bar(range(len(names)),y,color=colors)
            ax.set_xticks(range(len(names)),['Current','Old04',*[n.removeprefix('long-') for n in names[2:]]],fontsize=8)
            ax.set_title(f'{snr:g} dB: '+['95th percentile','RMS error','Errors ≥20°'][col]);ax.set_ylabel('degrees' if col<2 else '% of calls')
            ax.grid(axis='y',alpha=.2);ax.set_axisbelow(True)
            if col==2:
                bounds=np.array([r['large_error']['20']['wilson_95_interval'] for r in records])*100
                delta=np.array([np.array(y)-bounds[:,0],bounds[:,1]-y]);assert delta.min()>-1e-12
                ax.errorbar(range(len(names)),y,yerr=np.maximum(delta,0),fmt='none',color='black',capsize=2)
    fig.suptitle('Fresh 6,000 matched calls per geometry and signal level; Old04 is the fixed previous winner')
    for suffix in ['png','svg']:fig.savefig(OUT/('fresh-comparison.'+suffix),dpi=180)
    plt.close(fig)
    fig,axes=plt.subplots(2,4,figsize=(14,8),layout='constrained');cloud=None
    for ax,(name,c) in zip(axes.ravel(),list(mapping.items())[2:]):
        p=np.array(c['positions_mm'])
        for i,(q,y) in enumerate(zip(p,c['module_yaw_deg'])):
            ax.add_patch(Polygon(module_bodies(q,y,i)[0]['xy'],facecolor='#dddddd',edgecolor='#888888',linewidth=.5))
        cloud=ax.scatter(p[:,0],p[:,1],c=p[:,2],vmin=0,vmax=32,cmap='viridis',s=30,zorder=3)
        for i,q in enumerate(p):ax.annotate(str(i),q[:2],xytext=(3,3),textcoords='offset points',fontsize=8)
        ax.set(xlim=(-112,112),ylim=(-78,78),xlabel='X (mm)',ylabel='Y (mm)',title=name)
        ax.set_aspect('equal');ax.grid(alpha=.2)
    fig.colorbar(cloud,ax=list(axes.ravel()),label='Acoustic-center Z (mm)',shrink=.8)
    fig.suptitle('Retained candidate PCB outlines and acoustic centers; controller, connectors, supports and cable bends omitted')
    for suffix in ['png','svg']:fig.savefig(OUT/('candidate-layouts.'+suffix),dpi=180)
    plt.close(fig)
    for p in OUT.glob('*.svg'):p.write_text('\n'.join(line.rstrip() for line in p.read_text().splitlines())+'\n')

def validate():
    plan=read(OUT/'plan.json')
    for name,sha in plan['source_sha256'].items():assert digest(ROOT/name)==sha,name
    for seed in plan['starts']:assert digest(ROOT/seed['origin_path'])==seed['origin_sha256']
    amendment_path=OUT/'scheduling-amendment.json'
    if amendment_path.exists():
        amendment=read(amendment_path)
        assert digest(HERE/'rebalance.py')==amendment['scheduler_sha256']
        assert digest(OUT/amendment['checkpoint_archive'])==amendment['checkpoint_sha256']
    done=read(OUT/'training-done.json');assert len(done['finalists'])==8
    for c in done['finalists']:
        assert physical_screen(read(OUT/c['path']))['feasible']
        for r in c['rounds']:assert digest(OUT/r['path'])==r['sha256']
    if TRAIN_RESULTS!=OUT:
        guarded_plan=read(TRAIN_RESULTS/'plan.json')
        for name,sha in guarded_plan['source_sha256'].items():assert digest(ROOT/name)==sha,name
        guarded_done=read(TRAIN_RESULTS/'training-done.json');assert len(guarded_done['finalists'])==8
        for c in guarded_done['finalists']:
            for r in c['rounds']:
                assert digest(TRAIN_RESULTS/r['path'])==r['sha256']
                assert physical_screen(read(TRAIN_RESULTS/r['path']))['feasible']
    data=read_compressed(OUT/'confirm.json.gz');assert len(data['rows'])==180000
    assert len({(r['call_id'],r['geometry'],r['snr_db']) for r in data['rows']})==180000
    assert data['settings']['layouts']==layouts()
    for name,sha in data['source_sha256'].items():assert digest(ROOT/name)==sha
    audit=read(OUT/'numerical-audit.json');assert audit['passed'] and len(audit['checks'])==150
    assert audit['confirm_sha256']==digest(OUT/'confirm.json.gz')
    for name in layouts():
        for n in [4096,8192]:
            score=read(TRAIN_RESULTS/'scores'/f'{name}-{n}.json')
            assert score['source_plan_sha256']==digest(TRAIN_RESULTS/'plan.json') and score['noise_realizations']==6000
    paths=sorted(p for p in HERE.rglob('*') if p.is_file() and p.suffix not in ['.log','.pid'] and
                 p.name!='validation.json' and '__pycache__' not in p.parts and not p.name.endswith('.pending'))
    save(OUT/'validation.json',{'passed':True,'source_and_artifact_sha256':{str(p.relative_to(ROOT)):digest(p) for p in paths},
      'training_unique_calls':3000,'confirmation_unique_calls':6000,'hard_peak_estimates':180000,
      'interpretation':'Provenance, physical checks, independent balanced populations and numerical audits; not hardware qualification or global optimization convergence.'})

def main():
    assess();geometry_exports();numerical_audits();figures()
    save(OUT/'evaluation-done.json',{'completed_utc':time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime()),'hard_peak_estimates':180000})
    validate();print('LONG REFINEMENT REPORT COMPLETE',flush=True)

if __name__=='__main__':main()
