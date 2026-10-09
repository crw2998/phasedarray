"""Heldout comparisons, optimizer status, numerical audits and exportable plots."""
import csv
import json
from pathlib import Path
import sys
import time
import numpy as np
from population import HERE,ROOT,OUT,save,digest,sim,realization,prepare,grid,pilot_model,physical_screen,cache_curves
from capture import layouts,references
from artifacts import read

def bootstrap(labels,replicates=1000):
    rng=np.random.default_rng(1181107);labels=np.asarray(labels);parts=[]
    for kind in np.unique(labels):
        ix=np.flatnonzero(labels==kind);parts.append(ix[rng.integers(0,len(ix),(replicates,len(ix)))])
    return np.concatenate(parts,axis=1)

def metrics(errors):
    return {'p95_deg':float(np.quantile(errors,.95)),'rms_deg':float(np.sqrt(np.mean(errors**2))),
            'rate_ge20':float(np.mean(errors>=20)),'rate_ge45':float(np.mean(errors>=45))}

def replicated(errors,indices):
    x=errors[indices]
    return {'p95_deg':np.quantile(x,.95,axis=1),'rms_deg':np.sqrt(np.mean(x*x,axis=1)),
            'rate_ge20':np.mean(x>=20,axis=1),'rate_ge45':np.mean(x>=45,axis=1)}

def assess():
    screen=read(OUT/'screen.json.gz');data=read(OUT/'confirm.json.gz')
    selection=json.loads((OUT/'selection.json').read_text());assert selection['screen_sha256']==digest(OUT/'screen.json.gz')
    training=json.loads((OUT/'training-calls.json').read_text())
    populations=[{c['id'] for c in training['cases']},{c['id'] for c in screen['calls']},{c['id'] for c in data['calls']}]
    assert list(map(len,populations))==[3000,1500,6000]
    assert not any(a&b for i,a in enumerate(populations) for b in populations[i+1:])
    comparisons=[];absolute=[];gates={}
    for snr in [-15.,-18.,-10.]:
        grouped={n:sorted((r for r in data['rows'] if r['geometry']==n and r['snr_db']==snr),key=lambda r:r['call_id'])
                 for n in layouts('confirm')}
        ids=[r['call_id'] for r in grouped['current-split']]
        assert len(ids)==6000 and all([r['call_id'] for r in g]==ids for g in grouped.values())
        index=bootstrap([r['type'] for r in grouped['current-split']])
        errors={n:np.array([r['error_deg'] for r in g]) for n,g in grouped.items()}
        boots={n:replicated(e,index) for n,e in errors.items()}
        for n,e in errors.items():
            intervals={k:np.quantile(v,[.025,.975]).tolist() for k,v in boots[n].items()}
            methods={k:'Type-stratified bootstrap, nominal95' for k in intervals}
            for threshold in [20,45]:
                key=f'rate_ge{threshold}'
                if not np.any(e>=threshold):
                    intervals[key]=[0.,float(-np.expm1(np.log(.05)/len(e)))]
                    methods[key]='Exact one-sided95 upper bound on unseen events'
            absolute.append({'geometry':n,'snr_db':snr,'samples':6000,'metrics':metrics(e),
               'individual_95_intervals':intervals,'interval_methods':methods})
        for reference in references():
            for n in selection['finalists']:
                a=metrics(errors[reference]);b=metrics(errors[n]);delta={k:b[k]-a[k] for k in a}
                ci={k:np.quantile(boots[n][k]-boots[reference][k],[.025,.975]).tolist() for k in a}
                discordant=int(np.sum((errors[n]>=20)!=(errors[reference]>=20)))
                method='Type-stratified paired bootstrap,1000 draws'
                rate_methods={};discordances={}
                for threshold in [20,45]:
                    key=f'rate_ge{threshold}';count=int(np.sum((errors[n]>=threshold)!=(errors[reference]>=threshold)))
                    rate_methods[key]=method;discordances[key]=count
                    if not count:
                        bound=float(-np.expm1(np.log(.05)/6000));ci[key]=[-bound,bound]
                        rate_methods[key]='Exact upper bound on unseen discordance probability'
                method=rate_methods['rate_ge20']
                comparisons.append({'reference':reference,'alternative':n,'snr_db':snr,'samples':6000,
                  'difference_alternative_minus_reference':delta,'individual_paired95':ci,
                  'rate_interval_method':method,'discordant_calls':discordant,
                  'rate_interval_methods':rate_methods,'discordances_by_threshold':discordances})
        print('assessed fresh SNR',snr,flush=True)
    for n in selection['finalists']:
        related=[c for c in comparisons if c['reference']=='current-split' and c['alternative']==n]
        g={'minus15_rate_upper_delta_within_0_5pp':next(c for c in related if c['snr_db']==-15.)['individual_paired95']['rate_ge20'][1]<=.005,
           'minus18_rate_upper_delta_within_0_5pp':next(c for c in related if c['snr_db']==-18.)['individual_paired95']['rate_ge20'][1]<=.005}
        ref=next(a for a in absolute if a['geometry']=='current-split' and a['snr_db']==-10.)
        alt=next(a for a in absolute if a['geometry']==n and a['snr_db']==-10.)
        g['minus10_p95_within_10percent']=alt['metrics']['p95_deg']<=1.1*ref['metrics']['p95_deg']
        gates[n]={'checks':g,'passes_acoustic_guardrails':all(g.values()),
                  'interpretation':'Passing noninferiority guards does not establish superiority or manufacturing readiness.'}
    all_records=[]
    for phase in ['broad','refine','fine','hyper','hyper_fine']:
        all_records.extend(json.loads(p.read_text()) for p in sorted((OUT/phase).glob('*.json')))
    stages=[s for c in all_records for s in c['stages']]
    result={'selection_sha256':digest(OUT/'selection.json'),'confirm_sha256':digest(OUT/'confirm.json.gz'),
      'absolute':absolute,'comparisons':comparisons,'guardrails':gates,
      'successful_optimizer_stages':sum(s['solver_success'] for s in stages),'optimizer_stages':len(stages),
      'unchanged_phase_trials':[{'phase':c['phase'],'id':c['id']} for c in all_records if c['maximum_displacement_mm']<1e-8],
      'all_retained_layouts_physically_feasible':all(physical_screen(c)['feasible'] for c in all_records),
      'independent_population_sizes':[3000,1500,6000],
      'intervals':'1000 paired type-stratified bootstrap draws, seed1181107; individual nominal95; no simultaneous or post-selection coverage claim.',
      'limitations':['Fixed yaw and finite optimizer budgets; no global or full quadrature convergence assertion.',
        'Independent band-limited sensor noise; single far-field source uniformly over upper hemisphere.',
        'No wind, reverberation, acoustic scattering, microphone mismatch or position/calibration error.',
        'Conservative cable/whole-board checks only; support CAD and real curved cable paths remain unqualified.']}
    save(OUT/'assessment.json',result)
    with (OUT/'training-summary.csv').open('w',newline='') as f:
        w=csv.writer(f,lineterminator='\n');w.writerow(['phase','id','start_id','family','temperature','tail_penalty_rad2','stage',
          'unique_training_calls','directions','initial_objective','retained_objective','solver_success','solver_iterations','evaluations','max_displacement_mm','max_cable_mm'])
        for c in all_records:
            for s in c['stages']:
                w.writerow([c['phase'],c['id'],c['start_id'],c['family'],c['temperature'],c['tail_penalty_rad2'],s['stage'],
                  s['unique_calls'],s['directions'],s['initial_objective'],s['retained_objective'],s['solver_success'],
                  s['solver_iterations'],s['evaluations'],c['maximum_displacement_mm'],c['physical']['route_max_mm']])
    for stage,record in [('screen',screen),('confirm',data)]:
        with (OUT/(stage+'-summary.csv')).open('w',newline='') as f:
            w=csv.writer(f,lineterminator='\n');w.writerow(['geometry','snr_db','call_type','samples','p50_deg','p95_deg','p99_deg',
               'rms_deg','errors_ge20','rate_ge20','rate_ge20_wilson95lo','rate_ge20_wilson95hi','errors_ge45','errors_ge90'])
            for r in record['summaries']:
                v=r['large_error']['20'];w.writerow([r['geometry'],r['snr_db'],r['type'],r['samples'],
                  *[r['error_deg'][k] for k in ['p50','p95','p99']],r['rms_deg'],v['count'],v['fraction'],
                  *v['wilson_95_interval'],r['large_error']['45']['count'],r['errors_ge90']])
    for n in selection['finalists']:
        c=layouts('confirm')[n]
        with (OUT/(n+'-coordinates.csv')).open('w',newline='') as f:
            w=csv.writer(f,lineterminator='\n');w.writerow(['microphone','x_mm','y_mm','z_mm','board_yaw_deg','controller_port'])
            for i,(p,y,cable) in enumerate(zip(c['positions_mm'],c['module_yaw_deg'],c['physical']['cables'])):
                w.writerow([i,*p,y,cable.get('controller_port',cable.get('port',''))])
    return result

def numerical_audits():
    data=read(OUT/'confirm.json.gz');mapping=layouts('confirm');checks=[]
    for name in mapping:
        for kind in sim.TYPES:
            for snr in [-15.,-18.,-10.]:
                row=max((r for r in data['rows'] if r['geometry']==name and r['type']==kind and r['snr_db']==snr),key=lambda r:r['error_deg'])
                seed,sample,ti=map(int,row['call_id'].split('-'));s,f,noise,rms,meta=realization(seed,sample,ti)
                p=np.array(mapping[name]['positions_mm']);p=(p-p.mean(axis=0))/1000;u=np.array(meta['source'])
                channels=s[None]*np.exp(2j*np.pi*f*(p@u/sim.SPEED)[:,None])+noise*rms*10**(-snr/20)
                fine=sim.CorrelationSearch(mapping[name]['positions_mm'],1.,32,target=8192,upsample=16)
                fine.set_channels(channels);estimate,_,_=fine.estimate();old=np.array(row['estimated_direction'])
                scores=sim.direct_scores(fine,channels,[old,estimate]);norm=max(float(np.max(np.abs(scores))),1.)
                directions=np.r_[grid(24),u[None],old[None],estimate[None]]
                surface=pilot_model.Surface(cache_curves(s,noise)[None],[u],[rms*10**(-snr/20)])
                cached=surface.scores(mapping[name]['positions_mm'],directions)[0]
                exact=sim.direct_scores(fine,channels,directions)/(32*np.sum(np.abs(s)**2))
                checks.append({'geometry':name,'type':kind,'snr_db':snr,'call_id':row['call_id'],
                  'original_error_deg':row['error_deg'],'fine_error_deg':float(sim.angle_deg(estimate,u)),
                  'fine_direction_change_deg':float(sim.angle_deg(estimate,old)),
                  'relative_direct_objective_deficit':max(0.,float(scores[1]-scores[0]))/norm,
                  'maximum_cached_surface_vs_full_frequency_score_error':float(np.max(np.abs(cached-exact)))})
                if len(checks)%15==0:print('fresh hard-peak numerical checks',len(checks),'/75',flush=True)
    passed=all(c['fine_direction_change_deg']<.5 and c['relative_direct_objective_deficit']<.001 and
               c['maximum_cached_surface_vs_full_frequency_score_error']<.001 for c in checks)
    save(OUT/'numerical-audit.json',{'passed':passed,'confirm_sha256':digest(OUT/'confirm.json.gz'),'checks':checks})
    full=prepare();sample=full.subset([i for i,c in enumerate(full.cases) if c['sample']<2]);quad=[]
    for name,c in mapping.items():
        settings=[(.03,1.)];actual=(c.get('temperature',.03),c.get('tail_penalty_rad2',1.))
        if actual not in settings:settings.append(actual)
        for t,tail in settings:
            values=[]
            for n in [2048,4096,8192]:
                l,g,cases=sample.evaluate(c['positions_mm'],grid(n),t,tail)
                values.append({'directions':n,'losses_rad2':l.tolist(),'tail_mass_per_snr':cases[:,:,1].mean(axis=0).tolist()})
            quad.append({'geometry':name,'temperature':t,'tail_penalty_rad2':tail,
              'cases':len(sample.indices),'records':values,
              '4096_to8192_relative_change':(np.abs(np.array(values[-1]['losses_rad2'])-values[-2]['losses_rad2'])/np.maximum(values[-1]['losses_rad2'],1e-8)).tolist()})
    save(OUT/'quadrature-audit.json',{'checks':quad,'note':'Balanced120-noise-realization subset; not full-dataset quadrature convergence.'})
    if not passed:raise AssertionError('Finer hard-peak numerical search disagrees; review before accepting rankings')

def figures():
    sys.path.insert(0,'/tmp/wide-plot-deps')
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    data=read(OUT/'confirm.json.gz');names=list(layouts('confirm'));colors=['#444444','#999999','#2573aa','#cf7e1e','#268c55']
    short={'current-split':'Current','pilot-middle-tail':'Pilot','mass-53':'Random start',
           'mass-04':'Pilot refined','mass-06':'Current refined'}
    label=[short.get(n,n) for n in names];fig,axes=plt.subplots(3,3,figsize=(13,10),layout='constrained')
    for row,snr in enumerate([-10.,-15.,-18.]):
        records=[next(r for r in data['summaries'] if r['geometry']==n and r['snr_db']==snr and r['type']=='mixture') for n in names]
        values=[[r['error_deg']['p95'] for r in records],[r['rms_deg'] for r in records],[100*r['large_error']['20']['fraction'] for r in records]]
        for col,y in enumerate(values):
            ax=axes[row,col];ax.bar(range(len(names)),y,color=colors)
            ax.set_xticks(range(len(names)),label,rotation=20,ha='right',fontsize=8)
            ax.set_title(f'{snr:g} dB: '+['95th percentile','RMS error','Errors ≥20°'][col])
            ax.set_ylabel('degrees' if col<2 else '% of calls');ax.grid(axis='y',alpha=.2);ax.set_axisbelow(True)
            if col==2:
                bounds=np.array([r['large_error']['20']['wilson_95_interval'] for r in records])*100
                distances=np.array([np.array(y)-bounds[:,0],bounds[:,1]-y])
                # The mathematically zero Wilson lower bound can round to a
                # positive sub-ulp value when no errors were observed.
                if distances.min()<-1e-12:raise ValueError('Confidence bounds exclude their rate estimate')
                ax.errorbar(range(len(names)),y,yerr=np.maximum(distances,0),fmt='none',color='black',capsize=3)
                ax.set_ylim(0,max(bounds[:,1])*1.2+.08)
                for i,r in enumerate(records):ax.text(i,bounds[i,1]+ax.get_ylim()[1]*.02,str(r['large_error']['20']['count']),ha='center',fontsize=8)
    fig.suptitle('Fresh 6,000 matched calls per geometry and signal level\nFailure frequency and severity reported separately',fontsize=14)
    fig.savefig(OUT/'fresh-comparison.png',dpi=180);fig.savefig(OUT/'fresh-comparison.svg');plt.close(fig)
    fig,axes=plt.subplots(2,len(names),figsize=(15,6),layout='constrained')
    for j,(name,c) in enumerate(layouts('confirm').items()):
        p=np.array(c['positions_mm'])
        for ax,dim,title in [(axes[0,j],1,'Plan: X / Y'),(axes[1,j],2,'Side: X / Z')]:
            ax.scatter(p[:,0],p[:,dim],color=colors[j]);ax.set_xlim(-112,112);ax.set_ylim((-78,78) if dim==1 else (-2,34))
            ax.set_xlabel('X (mm)');ax.set_ylabel(('Y' if dim==1 else 'Z')+' (mm)');ax.grid(alpha=.2)
            if dim==1:ax.set_aspect('equal',adjustable='box')
            ax.set_title(short.get(name,name)+'\n'+title)
            for i in range(8):ax.annotate(str(i),p[i,[0,dim]],xytext=(3,3),textcoords='offset points',fontsize=8)
    fig.suptitle('Acoustic centers; boards, supports and real cable bends are not shown')
    fig.savefig(OUT/'finalist-layouts.png',dpi=180);fig.savefig(OUT/'finalist-layouts.svg');plt.close(fig)
    for p in OUT.glob('*.svg'):
        p.write_text('\n'.join(line.rstrip() for line in p.read_text().splitlines())+'\n')

def main():
    assess();numerical_audits();figures()
    print('Independent evaluation and reporting complete',flush=True)

if __name__=='__main__':main()
