"""Paired uncertainty and factorial pilot comparisons, with no acceptance claim."""
import csv
import json
import sys
import numpy as np
from model import OUT,HERE,ROOT,read,save,digest,sim,starting_layouts
from pilot import variants
sys.path.insert(0,str(HERE.parent/'gradient-layout-search'))
from analyze import draws,metrics,values,paired_rate_interval
sys.path.insert(0,str(HERE))
from combine import build,audit

def comparisons(data,configurations):
    result=[]
    for snr in data['settings']['snr_db']:
        for reference,alternative,label in configurations:
            ref=sorted((r for r in data['rows'] if r['geometry']==reference and r['snr_db']==snr),key=lambda r:r['call_id'])
            alt=sorted((r for r in data['rows'] if r['geometry']==alternative and r['snr_db']==snr),key=lambda r:r['call_id'])
            assert [r['call_id'] for r in ref]==[r['call_id'] for r in alt]
            x=np.array([r['error_deg'] for r in ref]);y=np.array([r['error_deg'] for r in alt])
            index=draws([r['type'] for r in ref]);a=metrics(x,index);b=metrics(y,index)
            delta={k:values(y)[k]-values(x)[k] for k in a}
            intervals={k:np.quantile(b[k]-a[k],[.025,.975]).tolist() for k in a}
            ci,method,count=paired_rate_interval(x,y,b['rate_ge20']-a['rate_ge20'])
            intervals['rate_ge20']=ci
            result.append({'reference':reference,'alternative':alternative,'comparison':label,'snr_db':snr,
                           'samples':len(x),'difference_alternative_minus_reference':delta,
                           'individual_paired_95_intervals':intervals,'rate_interval_method':method,'discordant_calls':count})
    return result

def write_table(stage,data):
    with (OUT/(stage+'-summary.csv')).open('w',newline='') as f:
        w=csv.writer(f,lineterminator='\n')
        w.writerow(['geometry','start_family','temperature','tail_penalty_rad2','snr_db','type','samples',
                    'p50_deg','p95_deg','p99_deg','rms_deg','errors_ge20','rate_ge20',
                    'rate_ge20_wilson95lo','rate_ge20_wilson95hi'])
        v={c['id']:c for c in variants()}
        for s in data['summaries']:
            c=v.get(s['geometry'],{});r=s['large_error']['20']
            w.writerow([s['geometry'],c.get('start_index','reference'),c.get('temperature',''),
                        c.get('tail_penalty_rad2',''),s['snr_db'],s['type'],s['samples'],
                        *[s['error_deg'][k] for k in ['p50','p95','p99']],s['rms_deg'],r['count'],r['fraction'],
                        *r['wilson_95_interval']])

def main():
    screen=read(OUT/'screen.json.gz');confirm=build();audit(confirm)
    selection=json.loads((OUT/'selection.json').read_text());plan=json.loads((OUT/'plan.json').read_text())
    assert selection['screen_sha256']==digest(OUT/'screen.json.gz')
    for path,sha in plan['source_sha256'].items():assert digest(ROOT/path)==sha
    training=json.loads((OUT/'training-calls.json').read_text())['cases']
    trainids={r['id'] for r in training};screenids={r['id'] for r in screen['calls']};confirmids={r['id'] for r in confirm['calls']}
    assert not trainids&screenids and not trainids&confirmids and not screenids&confirmids
    mapping={c['id']:c for c in variants()}
    refs=[c['id'] for c in starting_layouts()]
    screen_configs=[(refs[c['start_index']],c['id'],'optimized versus its starting layout') for c in variants()]
    for si in range(2):
        for t in [.01,.03,.10]:
            screen_configs.append((f'surface-{si}-t{t:g}-tail0',f'surface-{si}-t{t:g}-tail1','tail penalty 1 versus 0'))
        for tail in [0.,1.]:
            for t in [.03,.10]:
                screen_configs.append((f'surface-{si}-t0.01-tail{tail:g}',f'surface-{si}-t{t:g}-tail{tail:g}',
                                       'higher temperature versus 0.01'))
    assessed=selection['finalists']+[confirm['supplement_geometry']]
    final_configs=[(ref,name,'fresh finalist or predeclared supplement versus reference') for ref in refs for name in assessed]
    checked=json.loads((OUT/'confirm-numerical-audit.json').read_text())
    assert checked['capture_sha256']==digest(OUT/'confirm.json.gz')
    supplementary=json.loads((OUT/'supplement-numerical-audit.json').read_text())
    optimizers=[json.loads((OUT/(c['id']+'.json')).read_text()) for c in variants()]
    report={'plan_sha256':digest(OUT/'plan.json'),'screen_sha256':digest(OUT/'screen.json.gz'),
            'confirmation_sha256':digest(OUT/'combined-confirm.json.gz'),
            'original_confirmation_sha256':digest(OUT/'confirm.json.gz'),
            'supplement_plan_sha256':digest(OUT/'supplement-plan.json'),
            'selection':selection,'supplement_geometry':confirm['supplement_geometry'],
            'screen_comparisons':comparisons(screen,screen_configs),
            'confirmation_comparisons':comparisons(confirm,final_configs),
            'all_physical_feasible':all(c['physical']['feasible'] for c in optimizers),
            'successful_optimizer_stages':sum(s['solver_success'] for c in optimizers for s in c['stages']),
            'total_optimizer_stages':sum(len(c['stages']) for c in optimizers),
            'unchanged_start_trials':[c['id'] for c in optimizers if c['maximum_microphone_displacement_mm']<1e-8],
            'unchanged_start_interpretation':'These trials found no improving exactly feasible iterate within the finite budget; their capture results describe the retained seed and do not isolate a hyperparameter effect.',
            'fresh_numerical_audit_passed':checked['passed'] and supplementary['passed'],
            'intervals':'1,000 type-stratified paired bootstrap replicates; Wilson absolute rates; individual nominal95%, no simultaneous or post-selection coverage claim',
            'interpretation':'Pilot hyperparameter effects from two local starting basins; uncertainty includes sampling noise, not optimization initialization variability.',
            'limitations':['100 unique training calls and 600 screening calls; rare-error screening ranks are uncertain.',
                'Finite 18-iteration stages, quadrature error and fixed-noise fitting can affect results.',
                'Ideal single-source far-field upper hemisphere; no wind, reverberation, scattering or calibration mismatch.',
                'Fixed board yaw; actual mounts and cable bends not qualified. No CAD change or automatic acceptance.']}
    save(OUT/'assessment.json',report)
    for stage,data in [('screen',screen),('confirm',confirm)]:write_table(stage,data)
    with (OUT/'optimizer-summary.csv').open('w',newline='') as f:
        w=csv.writer(f,lineterminator='\n');w.writerow(['geometry','start_id','temperature','tail_penalty_rad2',
           'stage0_initial_loss_rad2','stage0_final_loss_rad2','stage1_initial_loss_rad2','stage1_final_loss_rad2',
           'successful_stages','physical_feasible','max_displacement_mm','max_cable_allowance_mm'])
        for c in optimizers:
            w.writerow([c['id'],c['start_id'],c['temperature'],c['tail_penalty_rad2'],
                        *[v for s in c['stages'] for v in [s['initial_loss_rad2'],s['best_loss_rad2']]],
                        sum(s['solver_success'] for s in c['stages']),c['physical']['feasible'],
                        c['maximum_microphone_displacement_mm'],c['physical']['route_max_mm']])
    print('assessment complete; confirmation metrics',flush=True)
    for s in confirm['summaries']:
        if s['type']=='mixture':print(s['geometry'],s['snr_db'],'p95',round(s['error_deg']['p95'],3),
              'RMS',round(s['rms_deg'],3),'large errors',s['large_error']['20']['count'],'/',s['samples'],flush=True)

if __name__=='__main__':main()
