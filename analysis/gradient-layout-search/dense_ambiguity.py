"""Recheck all proposals on a finer independent direction grid, using all calls."""
from concurrent.futures import ProcessPoolExecutor, as_completed
import json
import multiprocessing
import time
import numpy as np
from core import HERE, ROOT, OUT, FixedLoss, hemisphere_grid, save, digest

LOSS=GRID=CONE=None


def initialize():
    global LOSS,GRID,CONE
    LOSS=FixedLoss();GRID=hemisphere_grid(2.5)
    phase=np.arange(32)*2*np.pi/32
    tangent=np.cos(phase)[None,:,None]*LOSS.tangents[:,:,0][:,None,:]+np.sin(phase)[None,:,None]*LOSS.tangents[:,:,1][:,None,:]
    angle=np.deg2rad(20.0001)
    CONE=np.cos(angle)*LOSS.sources[:,None,:]+np.sin(angle)*tangent
    CONE[:,:,2]=np.maximum(CONE[:,:,2],0)
    CONE/=np.linalg.norm(CONE,axis=-1)[:,:,None]


def work(candidate):
    began=time.perf_counter();positions=np.array(candidate['positions_mm'])
    hard,_=LOSS.global_peaks(positions,GRID,top=1)
    response=LOSS.responses(positions,CONE)
    allowed=np.einsum('nd,nkd->nk',LOSS.sources,CONE)<=np.cos(np.deg2rad(20))+1e-12
    hard=np.maximum(hard,np.where(allowed,response,-1e4).max(axis=1))
    record={'id':candidate['id'],'mean_competitor_response':float(hard.mean()),
            'worst10_mean_competitor_response':float(np.sort(hard)[-len(hard)//10:].mean()),
            'max_competitor_response':float(hard.max()),'calls':len(hard),
            'elapsed_seconds':time.perf_counter()-began}
    return record


def main():
    data=json.loads((OUT/'optimization.json').read_text())
    assert len(data['completed_starts'])==60
    catalog=json.loads((ROOT/'analysis/full-width-search/results/catalog.json').read_text())
    references=[c for c in catalog['candidates'] if c['id'] in ['current-split','x-stretch-140-mixed-jacks']]
    candidates=references+data['completed_starts']
    bindings={str(p.relative_to(ROOT)):digest(p) for p in [HERE/'dense_ambiguity.py',HERE/'core.py',OUT/'optimization.json',
                OUT/'training-calls.json',OUT/'training-kernels.npz']}
    path=OUT/'dense-ambiguity.json';completed={}
    if path.exists():
        prior=json.loads(path.read_text());assert prior['source_sha256']==bindings
        completed={r['id']:r for r in prior['geometries']}
    def checkpoint():
        reference=completed.get('current-split')
        for c in candidates:
            if c['id'] not in completed:continue
            r=completed[c['id']]
            r['admissible']=bool(reference and c.get('physical',{'feasible':True})['feasible'] and
                c.get('global_ambiguity_feasible',True) and
                r['mean_competitor_response']<=reference['mean_competitor_response']+.005+1e-7 and
                r['worst10_mean_competitor_response']<=reference['worst10_mean_competitor_response']+.005+1e-7)
        save(path,{'source_sha256':bindings,'grid_deg':2.5,'cone_samples':32,'source_exclusion_deg':20,
                   'calls':3000,'margin':.005,'complete':len(completed)==len(candidates),
                   'interpretation':'Grid-based noiseless competing-response audit; not a bound on failure probability.',
                   'geometries':[completed[c['id']] for c in candidates if c['id'] in completed]})
    with ProcessPoolExecutor(max_workers=2,mp_context=multiprocessing.get_context('fork'),initializer=initialize) as pool:
        futures={pool.submit(work,c):c['id'] for c in candidates if c['id'] not in completed}
        for future in as_completed(futures):
            record=future.result();completed[record['id']]=record;checkpoint()
            print('dense',len(completed),'/',len(candidates),record['id'],record['mean_competitor_response'],
                  record['worst10_mean_competitor_response'],'seconds',round(record['elapsed_seconds'],1),flush=True)
    checkpoint();print('dense audit complete',sum(r['admissible'] for r in completed.values()),'admissible including references',flush=True)


if __name__=='__main__':main()
