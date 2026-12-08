"""Paired heldout uncertainty, stability, and auditable comparison tables."""
import csv
import json
import numpy as np
from core import HERE, OUT, save, digest, TYPES
from artifacts import read
import simulate as sim


def draws(labels,replicates=1000):
    labels=np.asarray(labels);rng=np.random.default_rng(752431)
    pieces=[]
    for kind in np.unique(labels):
        ix=np.flatnonzero(labels==kind)
        pieces.append(ix[rng.integers(0,len(ix),size=(replicates,len(ix)))])
    return np.concatenate(pieces,axis=1)


def metrics(errors,index):
    samples=errors[index]
    return {'p95_deg':np.quantile(samples,.95,axis=1),'rate_ge20':(samples>=20).mean(axis=1),
            'rms_deg':np.sqrt(np.mean(samples**2,axis=1))}


def values(errors):
    return {'p95_deg':float(np.quantile(errors,.95)),'rate_ge20':float(np.mean(errors>=20)),
            'rms_deg':float(np.sqrt(np.mean(errors**2)))}


def paired_rate_interval(reference,alternative,bootstrap_differences):
    discordant=int(np.sum((reference>=20)!=(alternative>=20)))
    if discordant:
        return np.quantile(bootstrap_differences,[.025,.975]).tolist(),'type-stratified paired bootstrap',discordant
    # No discordances does not establish zero risk. |rate difference| cannot
    # exceed the probability of a discordance; use its exact one-sided95% bound.
    bound=float(-np.expm1(np.log(.05)/len(reference)))
    return [-bound,bound],'exact upper bound on unseen discordances',discordant


def stability(rows):
    n=max(r['sample'] for r in rows)+1
    whole=sim.summary(rows);half=sim.summary([r for r in rows if r['sample']<n//2])
    separate=[sim.summary([r for r in rows if r['seed']==seed]) for seed in sorted({r['seed'] for r in rows})]
    mixed=len({r['type'] for r in rows})>1
    p95=whole['error_deg']['p95'];p95limit=max(2. if mixed else 4.,p95*(.1 if mixed else .2))
    delta=abs(p95-half['error_deg']['p95']);span=max(r['error_deg']['p95'] for r in separate)-min(r['error_deg']['p95'] for r in separate)
    rate=whole['large_error']['20'];change=abs(rate['fraction']-half['large_error']['20']['fraction'])
    ratespan=max(r['large_error']['20']['fraction'] for r in separate)-min(r['large_error']['20']['fraction'] for r in separate)
    width=(rate['wilson_95_interval'][1]-rate['wilson_95_interval'][0])/2
    ratepassed=change<=(.03 if mixed else .07) and ratespan<=(.07 if mixed else .15) and width<=(.04 if mixed else .065)
    return {'passed':bool(delta<=p95limit and span<=p95limit and ratepassed),'rate_checks_passed':bool(ratepassed),
            'samples':len(rows),'half_to_full_p95_change_deg':delta,'independent_seed_p95_span_deg':span,
            'p95_tolerance_deg':p95limit,'half_to_full_rate_change':change,'independent_seed_rate_span':ratespan,
            'rate_wilson_half_width':width}


def main():
    data=read(OUT/'final.json.gz');selection=json.loads((OUT/'selection.json').read_text())
    audit=json.loads((OUT/'capture-audit.json').read_text());assert audit['final_sha256']==digest(OUT/'final.json.gz')
    groups={};summaries=[];comparisons=[];stable=[]
    for r in data['scenarios']:groups.setdefault((r['geometry'],r['snr_db']),[]).append(r)
    names=list(data['settings']['geometries']);levels=sorted({r['snr_db'] for r in data['scenarios']})
    for snr in levels:
        for kind in ['mixture',*TYPES]:
            selected={name:sorted((r for r in groups[name,snr] if kind=='mixture' or r['type']==kind),key=lambda r:r['call_id']) for name in names}
            ids=[r['call_id'] for r in selected[names[0]]]
            assert all([r['call_id'] for r in selected[name]]==ids for name in names)
            index=draws([r['type'] for r in selected[names[0]]]);replicated={};errors={}
            for name,rows in selected.items():
                e=np.array([r['error_deg'] for r in rows]);errors[name]=e
                boot=metrics(e,index);replicated[name]=boot
                intervals={k:np.quantile(v,[.025,.975]).tolist() for k,v in boot.items()}
                summary=sim.summary(rows)
                summaries.append({'geometry':name,'snr_db':snr,'type':kind,**summary,'rms_deg':values(e)['rms_deg'],
                                  'bootstrap_95_intervals':intervals,'rate_ge20_wilson_95_interval':summary['large_error']['20']['wilson_95_interval']})
                stable.append({'geometry':name,'snr_db':snr,'type':kind,**stability(rows)})
            for reference in ['current-split','x-stretch-140-mixed-jacks']:
                for alternative in selection['finalists']:
                    point={k:values(errors[alternative])[k]-values(errors[reference])[k] for k in replicated[reference]}
                    intervals={k:np.quantile(replicated[alternative][k]-replicated[reference][k],[.025,.975]).tolist() for k in replicated[reference]}
                    rate_interval,rate_method,discordant=paired_rate_interval(errors[reference],errors[alternative],replicated[alternative]['rate_ge20']-replicated[reference]['rate_ge20'])
                    corrected={**intervals,'rate_ge20':rate_interval}
                    comparisons.append({'reference':reference,'alternative':alternative,'snr_db':snr,'type':kind,
                                        'calls':len(ids),'difference_alternative_minus_reference':point,
                                        'paired_bootstrap_95_intervals':intervals,'paired_95_intervals':corrected,
                                        'paired_rate_interval_method':rate_method,'discordant_call_count':discordant})
        print('analyzed SNR',snr,flush=True)
    primary=selection['primary']
    primary_comparison=lambda snr:next(r for r in comparisons if r['reference']=='current-split' and r['alternative']==primary and r['type']=='mixture' and r['snr_db']==snr)
    moderate=primary_comparison(-10);weak=primary_comparison(-15)
    primary_stability=[r for r in stable if r['geometry'] in [primary,'current-split'] and r['type']=='mixture' and r['snr_db'] in [-15,-10]]
    gates={'training_weak_gate':selection['primary_training_gate_passed'],
           'heldout_moderate_p95_improvement':moderate['paired_95_intervals']['p95_deg'][1]<0,
           'heldout_weak_rate_upper_delta_within_0_5pp':weak['paired_95_intervals']['rate_ge20'][1]<=.005,
           'numerical_audit':audit['passed'],'primary_mixture_population_stability':all(r['passed'] for r in primary_stability)}
    report={'final_sha256':digest(OUT/'final.json.gz'),'selection_sha256':digest(OUT/'selection.json'),
            'analysis_source_sha256':digest(HERE/'analyze.py'),'primary':primary,'secondary':selection['secondary'],
            'primary_acceptance_gates':gates,'recommend_primary':all(gates.values()),
            'bootstrap':{'replicates':1000,'seed':752431,'paired_by_call':True,'stratified_by_type':True,
                         'interpretation':'Individual nominal 95% intervals; secondary and per-type contrasts are descriptive, with no simultaneous coverage claim.'},
            'summaries':summaries,'comparisons':comparisons,'population_stability':stable,
            'population_groups_passed':sum(r['passed'] for r in stable),'population_groups_total':len(stable),
            'limitations':['Ideal far-field upper-hemisphere single source, independent band-limited microphone noise.',
                           'Does not simulate wind, reverberation, fixture scattering, microphone mismatch, clock jitter or geometric measurement errors.',
                           'Optimized acoustic proposal; printed supports and actual harness bends remain unqualified.']}
    save(OUT/'assessment.json',report)
    with (OUT/'heldout-summary.csv').open('w',newline='') as handle:
        writer=csv.writer(handle,lineterminator='\n');writer.writerow(['geometry','snr_db','call_type','samples','p50_deg','p95_deg','p99_deg','rms_deg','rate_ge20','p95_95lo','p95_95hi','rate_ge20_wilson95lo','rate_ge20_wilson95hi'])
        for r in summaries:
            writer.writerow([r['geometry'],r['snr_db'],r['type'],r['samples'],*[r['error_deg'][k] for k in ['p50','p95','p99']],r['rms_deg'],r['large_error']['20']['fraction'],*r['bootstrap_95_intervals']['p95_deg'],*r['rate_ge20_wilson_95_interval']])
    with (OUT/'optimizer-summary.csv').open('w',newline='') as handle:
        writer=csv.writer(handle,lineterminator='\n');writer.writerow(['id','start_family','initial_local_rad2','final_local_rad2','local_fraction_improvement','physical_feasible','coarse_ambiguity_feasible','dense_ambiguity_feasible','stages_solver_success','max_cable_allowance_mm'])
        dense={r['id']:r for r in json.loads((OUT/'dense-ambiguity.json').read_text())['geometries']}
        starts={r['id']:r for r in json.loads((OUT/'starts-60.json').read_text())['candidates']}
        for r in json.loads((OUT/'optimization.json').read_text())['completed_starts']:
            maximum=r['physical']['route_max_mm']
            writer.writerow([r['id'],starts[r['start_id']].get('family','reference'),r['initial_local_rad2'],r['final_local_rad2'],r['local_fraction_improvement'],r['physical']['feasible'],r['global_ambiguity_feasible'],dense[r['id']]['dense_ambiguity_feasible'],sum(s['solver_success'] for s in r['stages']),maximum])
    print('Primary',primary,'gates',gates,flush=True)


if __name__=='__main__':main()
