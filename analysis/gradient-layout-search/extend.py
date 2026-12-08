"""Extend the unchanged six-start method to sixty starts using two CPU workers."""
from concurrent.futures import ProcessPoolExecutor, as_completed
import json
import multiprocessing
from pathlib import Path
import time
import numpy as np
from core import FixedLoss, OUT, ROOT, HERE, save, digest
from optimize import optimize_one

LOSS=REFERENCE=REFERENCE_STATS=REFERENCE_PEAKS=CONE=None


def initialize():
    global LOSS,REFERENCE,REFERENCE_STATS,REFERENCE_PEAKS,CONE
    LOSS=FixedLoss()
    catalog=json.loads((ROOT/'analysis/full-width-search/results/catalog.json').read_text())
    reference=next(c for c in catalog['candidates'] if c['id']=='current-split')
    REFERENCE=np.array(reference['positions_mm']).ravel()
    cache=np.load(OUT/'reference-ambiguity.npz')
    REFERENCE_PEAKS=cache['peaks'];CONE=cache['cone']
    REFERENCE_STATS=np.array(json.loads((OUT/'plan-v1.json').read_text())['reference_global_ambiguity'])


def work(seed):
    record=optimize_one(seed,LOSS,REFERENCE,REFERENCE_STATS,REFERENCE_PEAKS,CONE,stages=3,maxiter=60)
    record['start_family']=seed.get('family','reference')
    record['protocol_version']=2
    save(OUT/(record['id']+'.json'),record)
    return record


def main():
    while True:
        startfile=OUT/'starts-60.json';oldfile=OUT/'optimization.json'
        if startfile.exists() and oldfile.exists():
            starts=json.loads(startfile.read_text());old=json.loads(oldfile.read_text())
            if len(starts['candidates'])==60 and len(old['completed_starts'])>=6:break
        time.sleep(10)
    if not (OUT/'plan-v1.json').exists():save(OUT/'plan-v1.json',old['plan'])
    if not (OUT/'optimization-v1.json').exists():save(OUT/'optimization-v1.json',old)
    original=json.loads((OUT/'plan-v1.json').read_text())
    for relative,sha in original['source_sha256'].items():
        if digest(ROOT/relative)!=sha:raise ValueError('Original optimizer source or dataset changed: '+relative)
    candidates=starts['candidates']
    assert len(candidates)==60
    assert sum(c.get('family')=='independent-global-random' for c in candidates)==30
    sources=original['source_sha256'].copy()
    for p in [Path(__file__).resolve(),HERE/'random_starts.py',OUT/'starts-60.json']:
        sources[str(p.relative_to(ROOT))]=digest(p)
    plan={**original,'protocol_version':2,'source_sha256':sources,
          'starting_layouts':[c['id'] for c in candidates],
          'start_counts':{'original':6,'feasible_random_perturbations':24,'independent_global_random':30,'total':60},
          'workers':2,'expansion_reason':'User requested60 starts and at least30 totally randomized layouts.',
          'noisy_screen_policy':'All physically and dense-ambiguity-admissible optimized starts plus two references on600 training calls; select two before3000 fresh holdout calls.'}
    if (OUT/'plan.json').exists():
        existing=json.loads((OUT/'plan.json').read_text())
        if existing.get('protocol_version')==2 and existing!=plan:raise ValueError('Changed extended experiment bindings')
    save(OUT/'plan.json',plan)
    completed={}
    for seed in candidates:
        path=OUT/('gradient-'+seed['id']+'.json')
        if path.exists():completed[seed['id']]=json.loads(path.read_text())
    def checkpoint():
        save(OUT/'optimization.json',{'plan':plan,'completed_starts':[completed[c['id']] for c in candidates if c['id'] in completed]})
    checkpoint()
    todo=[c for c in candidates if c['id'] not in completed]
    print('extended round: completed',len(completed),'remaining',len(todo),'global random30',flush=True)
    with ProcessPoolExecutor(max_workers=2,mp_context=multiprocessing.get_context('fork'),initializer=initialize) as pool:
        futures={pool.submit(work,c):c['id'] for c in todo}
        for future in as_completed(futures):
            name=futures[future];record=future.result();completed[name]=record;checkpoint()
            print('completed',len(completed),'/60',name,'local gain',round(record['local_fraction_improvement']*100,2),'ambiguityOK',record['global_ambiguity_feasible'],flush=True)
    print('sixty-start optimization complete',flush=True)


if __name__=='__main__':main()
