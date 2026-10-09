"""One predeclared middle-temperature fresh comparison, kept separate from selection.

Added after the screening phase but before inspecting confirmation results.
The original two-finalist selection and its capture artifacts stay unchanged.
This checks a temperature/tail tradeoff not represented by the two warm winners.
"""
import json
import time
from pathlib import Path
import numpy as np
from model import HERE,ROOT,OUT,read,write,save,digest,realization,sim,CONFIRM_SEEDS

NAME='surface-0-t0.03-tail1'
PLAN=OUT/'supplement-plan.json'
OUTPUT=OUT/'supplement-confirm.json.gz'

def freeze():
    value={'geometry':NAME,'geometry_sha256':digest(OUT/(NAME+'.json')),
           'screen_sha256':digest(OUT/'screen.json.gz'),
           'seeds':list(CONFIRM_SEEDS),'samples_per_type_seed':100,'snr_db':[-15.,-10.],
           'reason':'A fixed middle-temperature/tail-enabled current-start representative to check the precision tradeoff absent from the original two warmest no-tail finalists.',
           'declared_before_confirmation_results_inspected':True,
           'does_not_change_original_selection':True,
           'source_sha256':digest(HERE/'supplement.py')}
    if PLAN.exists() and json.loads(PLAN.read_text())!=value:raise ValueError('Supplement declaration differs')
    if not PLAN.exists():save(PLAN,value)
    return value

def run():
    declaration=freeze();c=json.loads((OUT/(NAME+'.json')).read_text())
    search=sim.CorrelationSearch(c['positions_mm']);rows=[];calls=[];elapsed=0
    if OUTPUT.exists():
        old=read(OUTPUT)
        if old['declaration']!=declaration:raise ValueError('Supplement resume differs')
        rows=old['rows'];calls=old['calls'];elapsed=old['elapsed_seconds']
    done={(r['call_id'],r['snr_db']) for r in rows};recorded={c['id'] for c in calls};began=time.perf_counter();added=0
    def checkpoint():write(OUTPUT,{'declaration':declaration,'rows':rows,'calls':calls,
             'elapsed_seconds':elapsed+time.perf_counter()-began})
    for seed in CONFIRM_SEEDS:
        for sample in range(100):
            for ti in range(5):
                call_id=f'{seed}-{sample}-{ti}'
                if all((call_id,snr) in done for snr in [-15.,-10.]):continue
                spectrum,f,noise,rms,meta=realization(seed,sample,ti);u=np.array(meta['source'])
                if call_id not in recorded:calls.append(meta);recorded.add(call_id)
                signal=spectrum[None]*np.exp(2j*np.pi*f*(search.positions_m@u/sim.SPEED)[:,None])
                for snr in [-15.,-10.]:
                    if (call_id,snr) in done:continue
                    search.set_channels(signal+noise*rms*10**(-snr/20));estimate,_,_=search.estimate()
                    rows.append({'call_id':call_id,'seed':seed,'sample':sample,'type':sim.TYPES[ti],
                        'geometry':NAME,'snr_db':snr,'estimated_direction':estimate.tolist(),
                        'error_deg':float(sim.angle_deg(estimate,u))});done.add((call_id,snr))
                added+=1
                if added%100==0:
                    checkpoint();print('supplement calls',len(calls),'estimates',len(rows),'elapsed',round(elapsed+time.perf_counter()-began,1),flush=True)
    if added or not OUTPUT.exists():checkpoint()
    assert len(rows)==6000 and len(calls)==3000
    print('supplement complete',NAME,flush=True)

def main():
    import argparse
    ap=argparse.ArgumentParser();ap.add_argument('--freeze',action='store_true');a=ap.parse_args()
    if a.freeze:freeze();print('middle-temperature supplement frozen',flush=True)
    else:run()

if __name__=='__main__':main()
