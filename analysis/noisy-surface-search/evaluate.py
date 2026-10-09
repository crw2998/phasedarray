"""Independent matched hard-peak capture for every pilot layout and finalists."""
import argparse
import json
import time
import numpy as np
from model import (HERE,OUT,ROOT,read,write,save,digest,sim,realization,
                   starting_layouts,SCREEN_SEEDS,CONFIRM_SEEDS)
from pilot import variants

def layouts(stage):
    base={c['id']:c for c in starting_layouts()}
    if stage=='screen':
        base.update({c['id']:json.loads((OUT/(c['id']+'.json')).read_text()) for c in variants()})
    else:
        selection=json.loads((OUT/'selection.json').read_text())
        base.update({name:json.loads((OUT/(name+'.json')).read_text()) for name in selection['finalists']})
    return base

def summary(rows):
    r=sim.summary(rows)
    r['rms_deg']=float(np.sqrt(np.mean([a['error_deg']**2 for a in rows])))
    return r

def run(stage,worker,workers):
    mapping={k:v for i,(k,v) in enumerate(layouts(stage).items()) if i%workers==worker}
    count=40 if stage=='screen' else 100
    seeds=SCREEN_SEEDS if stage=='screen' else CONFIRM_SEEDS
    snrs=(-18.,-15.,-10.) if stage=='screen' else (-15.,-10.)
    settings={'stage':stage,'worker':worker,'workers':workers,'seeds':list(seeds),'samples_per_type_seed':count,
              'snr_db':list(snrs),'layouts':{k:{f:v[f] for f in ['positions_mm','module_yaw_deg','controller_bottom_face_xyz_mm']} for k,v in mapping.items()},
              'estimator':'Whole-call conventional energy SRP,3deg grid,12 refined maxima,4096 FFT grid,8x lag interpolation',
              'snr_definition':'Active signal RMS divided by each microphone analysis-band noise RMS'}
    sources={str(p.relative_to(ROOT)):digest(p) for p in [HERE/'evaluate.py',HERE/'model.py',PathSim(),OUT/'plan.json']}
    if stage=='confirm':sources['selection_sha256']=digest(OUT/'selection.json')
    output=OUT/(stage+f'-part{worker}.json.gz')
    rows=[];calls=[];elapsed=0
    if output.exists():
        previous=read(output)
        if previous['settings']!=settings or previous['source_sha256']!=sources:raise ValueError('Capture resume binding differs')
        rows=previous['rows'];calls=previous['calls'];elapsed=previous['elapsed_seconds']
    done={(r['call_id'],r['geometry'],r['snr_db']) for r in rows};recorded={c['id'] for c in calls}
    searches={k:sim.CorrelationSearch(v['positions_mm']) for k,v in mapping.items()}
    began=time.perf_counter();added=0
    def checkpoint():
        write(output,{'settings':settings,'source_sha256':sources,'calls':calls,'rows':rows,
                      'elapsed_seconds':elapsed+time.perf_counter()-began})
    for seed in seeds:
        for sample in range(count):
            for ti in range(5):
                call_id=f'{seed}-{sample}-{ti}'
                if all((call_id,name,snr) in done for name in mapping for snr in snrs):continue
                spectrum,f,noise,rms,meta=realization(seed,sample,ti)
                source=np.array(meta['source'])
                if call_id not in recorded:calls.append(meta);recorded.add(call_id)
                for name,search in searches.items():
                    signal=spectrum[None]*np.exp(2j*np.pi*f*(search.positions_m@source/sim.SPEED)[:,None])
                    for snr in snrs:
                        if (call_id,name,snr) in done:continue
                        channels=signal+noise*rms*10**(-snr/20)
                        search.set_channels(channels);estimate,score,peaks=search.estimate()
                        rows.append({'call_id':call_id,'seed':seed,'sample':sample,'type':sim.TYPES[ti],
                            'geometry':name,'snr_db':snr,'estimated_direction':estimate.tolist(),
                            'error_deg':float(sim.angle_deg(estimate,source))})
                        done.add((call_id,name,snr))
                added+=1
                if added%50==0:
                    checkpoint();print(stage,'worker',worker,'calls',len(calls),'estimates',len(rows),'elapsed',round(elapsed+time.perf_counter()-began,1),flush=True)
    if added or not output.exists():checkpoint()
    print(stage,'worker',worker,'complete',len(rows),flush=True)

def PathSim():
    from pathlib import Path
    return Path(sim.__file__)

def merge(stage,workers):
    reports=[read(OUT/(stage+f'-part{i}.json.gz')) for i in range(workers)]
    rows=[];calls={};mapping={};signatures=[]
    for report in reports:
        rows.extend(report['rows'])
        for c in report['calls']:
            if c['id'] in calls:assert calls[c['id']]==c
            calls[c['id']]=c
        assert not set(mapping)&set(report['settings']['layouts'])
        mapping.update(report['settings']['layouts'])
        signatures.append({k:v for k,v in report['settings'].items() if k not in ['worker','workers','layouts']})
    assert all(s==signatures[0] for s in signatures)
    assert all(r['source_sha256']==reports[0]['source_sha256'] for r in reports)
    assert len(rows)==len({(r['call_id'],r['geometry'],r['snr_db']) for r in rows})
    expected=600 if stage=='screen' else 3000
    assert len(calls)==expected and set(mapping)==set(layouts(stage))
    assert len(rows)==expected*len(mapping)*len(signatures[0]['snr_db'])
    summaries=[]
    for name in mapping:
        for snr in signatures[0]['snr_db']:
            subset=[r for r in rows if r['geometry']==name and r['snr_db']==snr]
            assert len(subset)==expected
            for kind in ['mixture',*sim.TYPES]:
                sample=subset if kind=='mixture' else [r for r in subset if r['type']==kind]
                summaries.append({'geometry':name,'snr_db':snr,'type':kind,**summary(sample)})
    write(OUT/(stage+'.json.gz'),{'settings':{**signatures[0],'layouts':mapping},'source_sha256':reports[0]['source_sha256'],
           'rows':rows,'calls':list(calls.values()),'summaries':summaries,
           'elapsed_seconds':max(r['elapsed_seconds'] for r in reports)})
    print('merged',stage,len(rows),flush=True)

def select():
    data=read(OUT/'screen.json.gz');scores={}
    for c in variants():
        group=[r['error_deg']**2 for r in data['rows'] if r['geometry']==c['id'] and r['snr_db'] in [-18.,-15.]]
        scores[c['id']]=float(np.mean(group))
    finalists=[min((c for c in variants() if c['start_index']==si),key=lambda c:scores[c['id']])['id'] for si in range(2)]
    value={'screen_sha256':digest(OUT/'screen.json.gz'),'finalists':finalists,'screen_weak_mse_deg2':scores,
           'rule':'Minimum matched weak (-18 and -15 dB) mean squared angular error within each starting-layout family; frozen before fresh confirmation.'}
    if (OUT/'selection.json').exists() and json.loads((OUT/'selection.json').read_text())!=value:raise ValueError('Frozen selection changed')
    save(OUT/'selection.json',value);print('selected',finalists,flush=True)

def main():
    ap=argparse.ArgumentParser();ap.add_argument('stage',choices=['screen','confirm','select'])
    ap.add_argument('--worker',type=int,default=0);ap.add_argument('--workers',type=int,default=1);ap.add_argument('--merge',action='store_true')
    a=ap.parse_args()
    if a.stage=='select':select()
    elif a.merge:merge(a.stage,a.workers)
    else:run(a.stage,a.worker,a.workers)

if __name__=='__main__':main()
