"""Combine unchanged primary confirmation with its predeclared supplement."""
import json
import time
import numpy as np
from model import OUT,read,write,save,digest,realization,sim,Surface,cache_curves,grid
from supplement import NAME

def build():
    while not (OUT/'supplement-confirm.json.gz').exists() or len(read(OUT/'supplement-confirm.json.gz')['rows'])<6000:
        print('waiting for middle-temperature confirmation checkpoint',flush=True);time.sleep(30)
    primary=read(OUT/'confirm.json.gz');extra=read(OUT/'supplement-confirm.json.gz')
    declaration=json.loads((OUT/'supplement-plan.json').read_text())
    assert extra['declaration']==declaration
    assert declaration['geometry_sha256']==digest(OUT/(NAME+'.json'))
    assert declaration['source_sha256']==digest(OUT.parent/'supplement.py')
    assert len(primary['rows'])==24000 and len(extra['rows'])==6000
    callmap={c['id']:c for c in primary['calls']}
    assert all(callmap[c['id']]==c for c in extra['calls'])
    c=json.loads((OUT/(NAME+'.json')).read_text())
    settings={**primary['settings'],'layouts':{**primary['settings']['layouts'],NAME:{k:c[k] for k in ['positions_mm','module_yaw_deg','controller_bottom_face_xyz_mm']}}}
    rows=primary['rows']+extra['rows'];summaries=[]
    for name in settings['layouts']:
        for snr in [-15.,-10.]:
            subset=[r for r in rows if r['geometry']==name and r['snr_db']==snr]
            assert len(subset)==3000
            for kind in ['mixture',*sim.TYPES]:
                group=subset if kind=='mixture' else [r for r in subset if r['type']==kind]
                s=sim.summary(group);s['rms_deg']=float(np.sqrt(np.mean([r['error_deg']**2 for r in group])))
                summaries.append({'geometry':name,'snr_db':snr,'type':kind,**s})
    bindings={'original_confirmation_sha256':digest(OUT/'confirm.json.gz'),
              'supplement_confirmation_sha256':digest(OUT/'supplement-confirm.json.gz'),
              'supplement_plan_sha256':digest(OUT/'supplement-plan.json')}
    report={'settings':settings,'rows':rows,'calls':primary['calls'],'summaries':summaries,
            'source_sha256':bindings,'supplement_geometry':NAME,
            'original_two_finalists_unchanged':True}
    path=OUT/'combined-confirm.json.gz'
    if not path.exists() or read(path)!=report:write(path,report)
    print('combined fresh confirmation',len(rows),'estimates',flush=True)
    return report

def audit(data):
    path=OUT/'supplement-numerical-audit.json';binding=digest(OUT/'combined-confirm.json.gz')
    if path.exists() and json.loads(path.read_text())['capture_sha256']==binding:return
    c=json.loads((OUT/(NAME+'.json')).read_text());checks=[]
    for kind in sim.TYPES:
        row=max((r for r in data['rows'] if r['geometry']==NAME and r['type']==kind and r['snr_db']==-15.),key=lambda r:r['error_deg'])
        seed,sample,ti=map(int,row['call_id'].split('-'))
        spectrum,f,noise,rms,meta=realization(seed,sample,ti)
        p=np.array(c['positions_mm']);p=(p-p.mean(axis=0))/1000;u=np.array(meta['source']);amplitude=rms*10**(.75)
        channels=spectrum[None]*np.exp(2j*np.pi*f*(p@u/sim.SPEED)[:,None])+noise*amplitude
        fine=sim.CorrelationSearch(c['positions_mm'],1.,32,target=8192,upsample=16)
        fine.set_channels(channels);estimate,_,_=fine.estimate();old=np.array(row['estimated_direction'])
        scores=sim.direct_scores(fine,channels,[old,estimate]);norm=max(float(np.max(np.abs(scores))),1.)
        surface=Surface(cache_curves(spectrum,noise)[None],[u],[amplitude]);v=np.r_[grid(24),u[None],old[None],estimate[None]]
        exact=sim.direct_scores(fine,channels,v)/(32*np.sum(np.abs(spectrum)**2))
        checks.append({'geometry':NAME,'call_id':row['call_id'],'type':kind,'original_error_deg':row['error_deg'],
            'fine_error_deg':float(sim.angle_deg(estimate,u)),'fine_direction_change_deg':float(sim.angle_deg(estimate,old)),
            'relative_direct_objective_deficit':max(0.,float(scores[1]-scores[0]))/norm,
            'maximum_noisy_surface_vs_direct_score_error':float(np.max(np.abs(surface.scores(c['positions_mm'],v)[0]-exact)))})
    passed=all(r['fine_direction_change_deg']<.5 and r['relative_direct_objective_deficit']<.001 and
               r['maximum_noisy_surface_vs_direct_score_error']<.001 for r in checks)
    save(path,{'capture_sha256':binding,'checks':checks,'passed':passed})
    print('middle-temperature numerical audit',passed,flush=True)

if __name__=='__main__':audit(build())
