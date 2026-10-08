"""Matched finite-waveform noise simulations for selection and fresh holdout."""
import argparse
import json
from pathlib import Path
import sys
import time
import numpy as np
from core import (HERE, ROOT, OUT, TRAIN_SEEDS, HOLDOUT_SEEDS, TYPES, COUNT, save, digest)
sys.path.insert(0,str(HERE.parent/'call-localization'))
import simulate as sim
from artifacts import read, write


def geometries(stage):
    catalog=json.loads((ROOT/'analysis/full-width-search/results/catalog.json').read_text())
    original={c['id']:c for c in catalog['candidates']}
    selected=[original['current-split'],original['x-stretch-140-mixed-jacks']]
    if stage=='screen':
        optimization=json.loads((OUT/'optimization.json').read_text())
        dense=json.loads((OUT/'dense-ambiguity.json').read_text())
        allowed={r['id'] for r in dense['geometries'] if r['admissible']}
        selected.extend(c for c in optimization['completed_starts'] if c['physical']['feasible'] and c['global_ambiguity_feasible'] and c['id'] in allowed)
    else:
        selection=json.loads((OUT/'selection.json').read_text())
        selected.extend(json.loads((OUT/(name+'.json')).read_text()) for name in selection['finalists'])
    return {c['id']:c for c in selected}


def snapshot(mapping):
    return {name:{k:c[k] for k in ['positions_mm','module_yaw_deg','controller_bottom_face_xyz_mm']} for name,c in mapping.items()}


def summarize(rows, names):
    groups={}
    for r in rows:groups.setdefault((r['geometry'],r['snr_db']),[]).append(r)
    summaries={name:{} for name in names}
    for (name,snr),subset in groups.items():
        group=sim.summary(subset);group['rms_deg']=float(np.sqrt(np.mean([r['error_deg']**2 for r in subset])))
        summaries[name][str(snr)]={'mixture':group,'types':{kind:sim.summary([r for r in subset if r['type']==kind])
                                       for kind in TYPES if any(r['type']==kind for r in subset)}}
    return summaries


def run(stage,part=None,parts=1):
    mapping=geometries(stage)
    if part is not None:
        if not 0<=part<parts:raise ValueError('Invalid capture partition')
        mapping={name:mapping[name] for name in list(mapping)[part::parts]}
    seeds=TRAIN_SEEDS if stage=='screen' else HOLDOUT_SEEDS
    count=20 if stage=='screen' else COUNT
    snrs=[-15.,-10.] if stage=='screen' else [-15.,-10.,0.]
    output=OUT/(stage+(f'-part{part}' if part is not None else '')+'.json.gz')
    settings={'stage':stage,'seeds':list(seeds),'samples_per_type_per_seed':count,'snr_db':snrs,
              'stress_snr_db':-20 if stage=='final' else None,'stress_seeds':list(seeds[:5]) if stage=='final' else [],
              'stress_samples_per_type_seed':40 if stage=='final' else 0,
              'geometries':snapshot(mapping),'sample_rate_hz':sim.FS,'sound_speed_m_s':sim.SPEED,
              'estimator':'Existing whole-call energy SRP; 2--10.5 kHz,3deg grid,12 refined maxima,4096 compressed bins,8x lag interpolation',
              'snr_definition':'Active-call signal RMS / per-mic analysis-band noise RMS, in dB',
              'partition':part,'partitions':parts}
    bindings={str(p.relative_to(ROOT)):digest(p) for p in [Path(__file__).resolve(),HERE.parent/'call-localization/simulate.py',
                HERE.parent/'narrowband-array/narrowband.py',HERE/'artifacts.py',
                OUT/('optimization.json' if stage=='screen' else 'selection.json')]}
    if stage=='screen':bindings[str((OUT/'dense-ambiguity.json').relative_to(ROOT))]=digest(OUT/'dense-ambiguity.json')
    rows=[];calls=[];prior_elapsed=0
    if output.exists():
        old=read(output)
        if old['settings']!=settings or old['source_sha256']!=bindings:raise ValueError('Resume binding differs')
        rows=old['scenarios'];calls=old['calls'];prior_elapsed=old['elapsed_seconds']
    completed={(r['call_id'],r['geometry'],r['snr_db']) for r in rows};recorded={c['id'] for c in calls}
    searchers={name:sim.CorrelationSearch(c['positions_mm']) for name,c in mapping.items()}
    began=time.perf_counter();done=0
    def checkpoint():
        summaries=summarize(rows,mapping)
        report={'settings':settings,'source_sha256':bindings,'calls':calls,'scenarios':rows,'summaries':summaries,
                'elapsed_seconds':prior_elapsed+time.perf_counter()-began}
        write(output,report)
        return report
    for seed in seeds:
        for sample in range(count):
            for ti,kind in enumerate(TYPES):
                call_id=f'{seed}-{sample}-{ti}'
                levels=snrs+([-20.] if stage=='final' and seed in seeds[:5] and sample<40 else [])
                if all((call_id,name,snr) in completed for name in mapping for snr in levels):continue
                rng=np.random.default_rng(np.random.SeedSequence([seed,sample,ti]))
                spectrum,f,mask,meta,_=sim.make_call(kind,rng)
                source=sim.unit_direction(rng.uniform(0,360),np.rad2deg(np.arcsin(rng.random())))
                meta.update(id=call_id,seed=seed,sample=sample,source=source.tolist())
                if call_id not in recorded:calls.append(meta);recorded.add(call_id)
                nfft=(len(spectrum)-1)*2;record=meta['active_samples']+384
                noise=np.fft.rfft(rng.normal(size=(8,record)),nfft)*mask
                noise/=np.sqrt(np.sum(np.fft.irfft(noise,nfft)**2,axis=1)/record)[:,None]
                rms=np.sqrt(np.sum(np.fft.irfft(spectrum,nfft)**2)/meta['active_samples'])
                for name,searcher in searchers.items():
                    signal=spectrum[None,:]*np.exp(2j*np.pi*f*(searcher.positions_m@source/sim.SPEED)[:,None])
                    for snr in levels:
                        if (call_id,name,snr) in completed:continue
                        channels=signal+noise*rms*10**(-snr/20)
                        searcher.set_channels(channels);estimate,score,peaks=searcher.estimate()
                        rows.append({'call_id':call_id,'type':kind,'seed':seed,'sample':sample,'geometry':name,'snr_db':snr,
                                     'estimated_direction':estimate.tolist(),'error_deg':float(sim.angle_deg(estimate,source))})
                        completed.add((call_id,name,snr))
                done+=1
                if done%50==0:
                    checkpoint();print(stage,'calls',len(calls),'rows',len(rows),'elapsed',round(prior_elapsed+time.perf_counter()-began,1),flush=True)
        if done:checkpoint()
    report=checkpoint() if done or not output.exists() else old
    print(stage,'complete calls',len(calls),'estimates',len(rows),flush=True)
    return report


def merge(stage,parts):
    reports=[read(OUT/(stage+f'-part{i}.json.gz')) for i in range(parts)]
    settings={k:v for k,v in reports[0]['settings'].items() if k not in ['geometries','partition','partitions']}
    mapping={};calls={};rows=[]
    for report in reports:
        assert settings=={k:v for k,v in report['settings'].items() if k not in ['geometries','partition','partitions']}
        assert report['source_sha256']==reports[0]['source_sha256']
        assert not set(mapping)&set(report['settings']['geometries'])
        mapping.update(report['settings']['geometries'])
        for call in report['calls']:
            if call['id'] in calls:assert calls[call['id']]==call
            calls[call['id']]=call
        rows.extend(report['scenarios'])
    assert len(rows)==len({(r['call_id'],r['geometry'],r['snr_db']) for r in rows})
    assert set(mapping)==set(geometries(stage))
    expected_calls=(600 if stage=='screen' else 3000)
    expected_rows=len(mapping)*(expected_calls*(2 if stage=='screen' else 3)+(1000 if stage=='final' else 0))
    assert len(calls)==expected_calls and len(rows)==expected_rows
    merged={'settings':{**settings,'geometries':mapping,'partition':None,'partitions':parts},
            'source_sha256':reports[0]['source_sha256'],'calls':list(calls.values()),'scenarios':rows,
            'summaries':summarize(rows,mapping),'elapsed_seconds':max(r['elapsed_seconds'] for r in reports),
            'cpu_worker_seconds':sum(r['elapsed_seconds'] for r in reports)}
    output=OUT/(stage+'.json.gz')
    if not output.exists() or read(output)!=merged:write(output,merged)
    print('merged',stage,len(calls),'calls',len(rows),'estimates',flush=True)


def main():
    ap=argparse.ArgumentParser();ap.add_argument('stage',choices=['screen','final']);ap.add_argument('--part',type=int)
    ap.add_argument('--parts',type=int,default=1);ap.add_argument('--merge',action='store_true');args=ap.parse_args()
    if args.merge:merge(args.stage,args.parts)
    else:run(args.stage,args.part,args.parts)


if __name__=='__main__':main()
