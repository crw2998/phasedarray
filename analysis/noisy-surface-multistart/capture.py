"""Independent new-call hard-peak screen, frozen selection, and confirmation."""
import argparse
import json
from pathlib import Path
import time
import numpy as np
from population import HERE,ROOT,OUT,save,digest,sim,realization,physical_screen,SNRS,pilot_model
from protocol import SCREEN_SEEDS,CONFIRM_SEEDS
from artifacts import read,write

def references():
    current=pilot_model.starting_layouts()[0]
    middle=json.loads((ROOT/'analysis/noisy-surface-search/results/surface-0-t0.03-tail1.json').read_text())
    return {current['id']:current,'pilot-middle-tail':{**middle,'id':'pilot-middle-tail'}}

def layouts(stage):
    result=references()
    if stage=='screen':
        for phase,selection in [('fine','fine-selection.json'),('hyper_fine','hyper-selection.json')]:
            for name in json.loads((OUT/selection).read_text())['selected']:
                result[name]=json.loads((OUT/phase/(name+'.json')).read_text())
    elif stage=='confirm':
        for name in json.loads((OUT/'selection.json').read_text())['finalists']:
            result[name]=layouts('screen')[name]
    else:raise ValueError(stage)
    assert all(physical_screen(c)['feasible'] for c in result.values())
    return result

def summary(rows):
    value=sim.summary(rows);errors=np.array([r['error_deg'] for r in rows])
    value['rms_deg']=float(np.sqrt(np.mean(errors**2)))
    value['errors_ge90']=int(np.sum(errors>=90))
    return value

def run(stage,worker,workers):
    mapping={name:c for i,(name,c) in enumerate(layouts(stage).items()) if i%workers==worker}
    seeds=SCREEN_SEEDS if stage=='screen' else CONFIRM_SEEDS;count=100 if stage=='screen' else 200
    settings={'stage':stage,'seeds':list(seeds),'samples_per_type_seed':count,'snr_db':list(SNRS),
              'worker':worker,'workers':workers,'layouts':mapping,'plan_sha256':digest(OUT/'plan.json')}
    sources={str(p.relative_to(ROOT)):digest(p) for p in [HERE/'capture.py',Path(sim.__file__),
              HERE.parent/'noisy-surface-search/model.py']}
    output=OUT/(stage+f'-part{worker}.json.gz');rows=[];calls=[];elapsed=0.
    if output.exists():
        old=read(output);assert old['settings']==settings and old['source_sha256']==sources
        rows=old['rows'];calls=old['calls'];elapsed=old['elapsed_seconds']
    done={(r['call_id'],r['geometry'],r['snr_db']) for r in rows};recorded={c['id'] for c in calls}
    searches={name:sim.CorrelationSearch(c['positions_mm']) for name,c in mapping.items()}
    began=time.perf_counter();added=0
    def checkpoint():
        write(output,{'settings':settings,'source_sha256':sources,'rows':rows,'calls':calls,
                      'elapsed_seconds':elapsed+time.perf_counter()-began})
    for seed in seeds:
        for sample in range(count):
            for ti in range(5):
                call_id=f'{seed}-{sample}-{ti}'
                if all((call_id,name,snr) in done for name in mapping for snr in SNRS):continue
                spectrum,f,noise,rms,meta=realization(seed,sample,ti)
                u=np.array(meta['source'])
                if call_id not in recorded:calls.append(meta);recorded.add(call_id)
                for name,search in searches.items():
                    signal=spectrum[None]*np.exp(2j*np.pi*f*(search.positions_m@u/sim.SPEED)[:,None])
                    for snr in SNRS:
                        if (call_id,name,snr) in done:continue
                        channels=signal+noise*rms*10**(-snr/20)
                        search.set_channels(channels);estimate,score,peaks=search.estimate()
                        rows.append({'call_id':call_id,'seed':seed,'sample':sample,'type':sim.TYPES[ti],
                          'geometry':name,'snr_db':snr,'error_deg':float(sim.angle_deg(estimate,u)),
                          'estimated_direction':estimate.tolist()})
                        done.add((call_id,name,snr))
                added+=1
                if added%50==0:
                    checkpoint();print(stage,'worker',worker,'calls',len(calls),'estimates',len(rows),
                                       'seconds',round(elapsed+time.perf_counter()-began,1),flush=True)
    if added or not output.exists():checkpoint()
    print('capture complete',stage,'worker',worker,len(rows),flush=True)

def merge(stage,workers):
    reports=[read(OUT/(stage+f'-part{i}.json.gz')) for i in range(workers)]
    rows=[];calls={};mapping={};settings=[]
    for r in reports:
        assert r['source_sha256']==reports[0]['source_sha256']
        rows.extend(r['rows']);assert not set(mapping)&set(r['settings']['layouts']);mapping.update(r['settings']['layouts'])
        settings.append({k:v for k,v in r['settings'].items() if k not in ['worker','workers','layouts']})
        for c in r['calls']:
            if c['id'] in calls:assert calls[c['id']]==c
            calls[c['id']]=c
    assert all(s==settings[0] for s in settings)
    expected=1500 if stage=='screen' else 6000
    assert len(calls)==expected and set(mapping)==set(layouts(stage))
    assert len(rows)==expected*len(mapping)*3
    assert len(rows)==len({(r['call_id'],r['geometry'],r['snr_db']) for r in rows})
    summaries=[]
    for name in mapping:
        for snr in SNRS:
            subset=[r for r in rows if r['geometry']==name and r['snr_db']==snr];assert len(subset)==expected
            for kind in ['mixture',*sim.TYPES]:
                sample=subset if kind=='mixture' else [r for r in subset if r['type']==kind]
                assert len(sample)==(expected if kind=='mixture' else expected//5)
                summaries.append({'geometry':name,'snr_db':snr,'type':kind,**summary(sample)})
    write(OUT/(stage+'.json.gz'),{'settings':{**settings[0],'layouts':mapping},'source_sha256':reports[0]['source_sha256'],
      'rows':rows,'calls':list(calls.values()),'summaries':summaries,'elapsed_seconds':max(r['elapsed_seconds'] for r in reports)})
    print('merged',stage,len(rows),'hard-peak estimates',flush=True)

def select():
    data=read(OUT/'screen.json.gz');names=[n for n in layouts('screen') if n not in references()]
    metrics={(r['geometry'],r['snr_db']):r for r in data['summaries'] if r['type']=='mixture'}
    ref=lambda snr:metrics['current-split',snr]
    guarded=[n for n in names if metrics[n,-10.]['error_deg']['p95']<=1.1*ref(-10.)['error_deg']['p95'] and
             metrics[n,-15.]['large_error']['20']['count']<=ref(-15.)['large_error']['20']['count']+int(np.ceil(.005*1500))]
    selected=[];labels=[]
    for label,snr,criterion in [('primary-rate',-15.,'rate'),('stress-rate',-18.,'rate'),('primary-rms',-15.,'rms')]:
        available=[n for n in guarded if n not in selected] or [n for n in names if n not in selected]
        key=(lambda n:(metrics[n,snr]['large_error']['20']['count'],metrics[n,snr]['rms_deg'])) if criterion=='rate' else (
             lambda n:(metrics[n,snr]['rms_deg'],metrics[n,snr]['large_error']['20']['count']))
        chosen=min(available,key=key);selected.append(chosen);labels.append({'id':chosen,'role':label})
    value={'screen_sha256':digest(OUT/'screen.json.gz'),'finalists':selected,'roles':labels,
           'guarded_candidates':guarded,'selected_guard_failures':[n for n in selected if n not in guarded],
           'rule':json.loads((OUT/'plan.json').read_text())['screen']['select'],
           'mixture_screen_metrics':[r for r in data['summaries'] if r['type']=='mixture']}
    path=OUT/'selection.json'
    if path.exists():assert json.loads(path.read_text())==value
    else:save(path,value)
    print('Frozen fresh-call finalists',selected,flush=True)

def main():
    p=argparse.ArgumentParser();p.add_argument('stage',choices=['screen','confirm','select'])
    p.add_argument('--worker',type=int,default=0);p.add_argument('--workers',type=int,default=1);p.add_argument('--merge',action='store_true')
    a=p.parse_args()
    if a.stage=='select':select()
    elif a.merge:merge(a.stage,a.workers)
    else:run(a.stage,a.worker,a.workers)

if __name__=='__main__':main()
