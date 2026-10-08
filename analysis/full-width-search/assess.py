"""Independent audit and uncertainty analysis for the wider-layout study."""
import argparse
import copy
import csv
import hashlib
import json
from pathlib import Path
import sys
import time
import numpy as np
import search
from search import sim, OUT, HERE, save, digest, load_catalog, FINAL_SEEDS, SCREEN_SEEDS
import analyze as original_analysis
from narrowband import assess_until_stable, assess_geometry


def load_final():
    catalog=load_catalog();r=json.loads((OUT/'final.json').read_text())
    expected={'sources':search.bindings(),'catalog_sha256':digest(OUT/'catalog.json'),
              'geometry_ids':json.loads((OUT/'selection.json').read_text())['ids']}
    if r['experiment_binding']!=expected:raise ValueError('Stale final inputs')
    if set(r['settings']['seeds'])&set(SCREEN_SEEDS):raise ValueError('Selection and holdout overlap')
    mapping={c['id']:c for c in catalog['candidates']}
    for name,p in r['settings']['geometry_positions_mm'].items():
        if p!=mapping[name]['positions_mm']:raise ValueError('Stale final geometry')
    keys=[(v['call_id'],v['geometry'],v['snr_db']) for v in r['scenarios']]
    if len(keys)!=len(set(keys)):raise ValueError('Duplicate scenario')
    for snr,n in r['settings']['samples_per_type_per_seed_by_snr'].items():
        for name in r['settings']['geometry_positions_mm']:
            rows=[v for v in r['scenarios'] if v['geometry']==name and v['snr_db']==float(snr)]
            if len(rows)!=n*10:raise ValueError('Incomplete mixture')
            for kind in sim.TYPES:
                if sum(v['type']==kind for v in rows)!=n*2:raise ValueError('Unequal call weights')
    # Regenerate first/last waveform and source per seed/type, as in the prior audit.
    for seed in FINAL_SEEDS:
        for kind in sim.TYPES:
            calls=sorted([c for c in r['calls'] if c['seed']==seed and c['type']==kind],key=lambda c:int(c['id'].split('-')[1]))
            for meta in [calls[0],calls[-1]]:
                a,b,c=map(int,meta['id'].split('-'));rng=np.random.default_rng(np.random.SeedSequence([a,b,c]))
                _,_,_,generated,_=sim.make_call(kind,rng)
                for key,value in generated.items():
                    if isinstance(value,(str,bool)):
                        if meta[key]!=value:raise ValueError('Call model changed')
                    else:np.testing.assert_allclose(meta[key],value,atol=1e-8,rtol=1e-12)
                expected=sim.unit_direction(rng.uniform(0,360),np.rad2deg(np.arcsin(rng.random())))
                np.testing.assert_allclose(meta['source'],expected,atol=1e-12)
    return r


def stats(light=False):
    r=load_final();ids=list(r['settings']['geometry_positions_mm']);snrs=r['settings']['snr_db']
    original_analysis.IDS=ids;original_analysis.SNRS=snrs
    audit=original_analysis.convergence(r)
    save(OUT/'convergence.json',{'final_sha256':digest(OUT/'final.json'),**audit})
    failed=[(g['geometry'],g['snr_db'],g['type']) for g in audit['groups'] if not g['passed']]
    print('Convergence',audit['population_groups_passed'],'/',audit['population_groups_total'],
          'rates',audit['rate_checks_passed'],'numerical',audit['numerical_checks_passed'],flush=True)
    print('Unsettled groups',failed,flush=True)
    if light:return
    summaries=copy.deepcopy(r['summaries']);comparisons=[]
    for snr in snrs:
        for kind in ['mixture']+sim.TYPES:
            rows=[v for v in r['scenarios'] if v['snr_db']==snr and (kind=='mixture' or v['type']==kind)]
            call_ids=sorted({v['call_id'] for v in rows});labels={v['call_id']:v['type'] for v in rows}
            values={(v['call_id'],v['geometry']):v['error_deg'] for v in rows}
            draws=original_analysis.bootstrap_draws([labels[c] for c in call_ids],np.random.default_rng(67143),replicates=1000)
            base=np.array([values[c,'current-split'] for c in call_ids]);base_q=np.quantile(base[draws],.95,axis=1)
            for name in ids:
                a=np.array([values[c,name] for c in call_ids]);q=np.quantile(a[draws],.95,axis=1)
                group=summaries[name][str(snr)]['mixture'] if kind=='mixture' else summaries[name][str(snr)]['types'][kind]
                group['error_deg']['p95_bootstrap_95_interval']=np.quantile(q,[.025,.975]).tolist()
                if name=='current-split':continue
                delta=(a>=20).astype(float)-(base>=20)
                comparisons.append({'geometry':name,'reference':'current-split','snr_db':snr,'type':kind,
                    'samples':len(call_ids),'large_error_rate_difference':float(delta.mean()),
                    'paired_bootstrap_95_interval_rate_difference':np.quantile(delta[draws].mean(axis=1),[.025,.975]).tolist(),
                    'p95_error_difference_deg':float(np.quantile(a,.95)-np.quantile(base,.95)),
                    'paired_bootstrap_95_interval_p95_difference_deg':np.quantile(q-base_q,[.025,.975]).tolist()})
    report={'final_sha256':digest(OUT/'final.json'),'analysis_script_sha256':digest(Path(__file__)),
        'settings':r['settings'],'convergence':audit,'summaries':summaries,'paired_comparisons':comparisons,
        'bootstrap':{'replicates':1000,'seed':67143,'unit':'whole matched call','stratified_by_type':True,
                     'zero_event_note':'A zero-event paired interval can degenerate; retain individual Wilson upper bounds.'}}
    save(OUT/'assessment.json',report)
    with (OUT/'summary.csv').open('w',newline='') as f:
        w=csv.writer(f,lineterminator='\n');w.writerow(['geometry','snr_db','call_type','samples','error_p50_deg','error_p95_deg','p95_ci_low','p95_ci_high','error_ge20_fraction','rate_ci_low','rate_ci_high'])
        for name in ids:
            for snr in snrs:
                for kind in ['mixture']+sim.TYPES:
                    d=summaries[name][str(snr)]['mixture'] if kind=='mixture' else summaries[name][str(snr)]['types'][kind]
                    w.writerow([name,snr,kind,d['samples'],d['error_deg']['p50'],d['error_deg']['p95'],*d['error_deg']['p95_bootstrap_95_interval'],d['large_error']['20']['fraction'],*d['large_error']['20']['wilson_95_interval']])
    print('Saved assessment and CSV',flush=True)


def reconstruct(meta, positions, snr, grid=1., top=32):
    seed,sample,ti=map(int,meta['id'].split('-'));rng=np.random.default_rng(np.random.SeedSequence([seed,sample,ti]))
    spec,f,mask,generated,_=sim.make_call(meta['type'],rng)
    source=sim.unit_direction(rng.uniform(0,360),np.rad2deg(np.arcsin(rng.random())))
    np.testing.assert_allclose(meta['source'],source,atol=1e-12)
    nfft=(len(spec)-1)*2;record=generated['active_samples']+384
    noise=np.fft.rfft(rng.normal(size=(8,record)),nfft)*mask
    noise/=np.sqrt(np.sum(np.fft.irfft(noise,nfft)**2,axis=1)/record)[:,None]
    rms=np.sqrt(np.sum(np.fft.irfft(spec,nfft)**2)/generated['active_samples'])
    searcher=sim.CorrelationSearch(positions,grid,top,target=8192,upsample=16)
    channels=spec[None]*np.exp(2j*np.pi*f*(searcher.positions_m@source/sim.SPEED)[:,None])+noise*rms*10**(-snr/20)
    searcher.set_channels(channels)
    return searcher,channels,source


def audit_search():
    r=load_final();meta={c['id']:c for c in r['calls']};checks=[]
    for name,p in r['settings']['geometry_positions_mm'].items():
        selected=[]
        for kind in sim.TYPES:
            subset=[v for v in r['scenarios'] if v['geometry']==name and v['snr_db']==-15 and v['type']==kind]
            selected.append(max(subset,key=lambda v:v['error_deg']))
        for snr in [-20.,-10.]:
            subset=[v for v in r['scenarios'] if v['geometry']==name and v['snr_db']==snr]
            selected.extend(sorted(subset,key=lambda v:v['error_deg'],reverse=True)[:2])
        subset=[v for v in r['scenarios'] if v['geometry']==name and v['snr_db']==0.]
        selected.append(min(subset,key=lambda v:meta[v['call_id']]['source'][2]))
        for row in selected:
            s,channels,source=reconstruct(meta[row['call_id']],p,row['snr_db'])
            estimate,_,_=s.estimate();direct=sim.direct_scores(s,channels,[row['estimated_direction'],estimate])
            checks.append({'geometry':name,'call_id':row['call_id'],'snr_db':row['snr_db'],
                'coarse_error_deg':row['error_deg'],'fine_error_deg':float(sim.angle_deg(estimate,source)),
                'fine_bearing_change_deg':float(sim.angle_deg(estimate,row['estimated_direction'])),
                'relative_direct_objective_deficit':max(0.,float(direct[1]-direct[0]))/max(float(abs(direct).max()),1.)})
        print('Dense audit',name,'max bearing change',max(c['fine_bearing_change_deg'] for c in checks if c['geometry']==name),flush=True)
    save(OUT/'dense-search-audit.json',{'final_sha256':digest(OUT/'final.json'),'analysis_script_sha256':digest(Path(__file__)),
        'grid_deg':1.,'refine_top':32,'compressed_frequency_grid':8192,'upsample':16,'checks':checks,
        'passed':all(c['fine_bearing_change_deg']<.5 and c['relative_direct_objective_deficit']<.001 for c in checks)})


def narrowband():
    catalog=load_catalog();mapping={c['id']:c for c in catalog['candidates']}
    ids=json.loads((OUT/'selection.json').read_text())['ids'];results={}
    opts=dict(seeds=(77111,97217),grid_deg=3.,refine_top=16,search_check_samples=16,include_scenarios=False)
    for name in ids:
        result=assess_until_stable(mapping[name]['positions_mm'],min_samples=512,max_samples=2048,**opts)
        results[name]=result;save(OUT/(name+'-narrowband.json'),result)
        print('Narrowband',name,'samples/seed',result['settings']['samples_per_seed'],'stop',result['monte_carlo_stability']['stop_reason'],flush=True)
    largest=max(r['settings']['samples_per_seed'] for r in results.values())
    # Compare the same scenarios, not different sample sizes chosen by stopping.
    for name,r in list(results.items()):
        if r['settings']['samples_per_seed']!=largest:
            results[name]=assess_geometry(mapping[name]['positions_mm'],samples=largest,**opts)
            save(OUT/(name+'-narrowband.json'),results[name])
    report={'catalog_sha256':digest(OUT/'catalog.json'),'analysis_script_sha256':digest(Path(__file__)),
            'common_samples_per_seed':largest,'seeds':list(opts['seeds']),
            'summaries':{name:{'summary':r['summary'],'frequency_bins':r['frequency_bins'],
                'pooled_stable':r['monte_carlo_stability']['monte_carlo_stable'],'frequency_bins_stable':r['frequency_band_stability']['stable'],
                'search_stable':r['search_convergence']['stable']} for name,r in results.items()}}
    save(OUT/'narrowband-comparison.json',report)


def main():
    ap=argparse.ArgumentParser();ap.add_argument('stage',choices=['stats','audit','narrowband']);ap.add_argument('--light',action='store_true');args=ap.parse_args()
    {'stats':lambda:stats(args.light),'audit':audit_search,'narrowband':narrowband}[args.stage]()


if __name__=='__main__':main()
