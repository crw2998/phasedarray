"""Verify populations, frozen inputs, mechanical feasibility and file provenance."""
import json
from collections import Counter
import numpy as np
from model import HERE,ROOT,OUT,read,save,digest,physical_screen,starting_layouts,sim
from pilot import variants

def main():
    plan=json.loads((OUT/'plan.json').read_text());training=json.loads((OUT/'training-calls.json').read_text())
    screen=read(OUT/'screen.json.gz');confirm=read(OUT/'confirm.json.gz')
    selection=json.loads((OUT/'selection.json').read_text());assessment=json.loads((OUT/'assessment.json').read_text())
    for p,h in plan['source_sha256'].items():assert digest(ROOT/p)==h
    assert assessment['plan_sha256']==digest(OUT/'plan.json')
    assert selection['screen_sha256']==digest(OUT/'screen.json.gz')
    assert assessment['screen_sha256']==digest(OUT/'screen.json.gz')
    assert assessment['original_confirmation_sha256']==digest(OUT/'confirm.json.gz')
    assert assessment['confirmation_sha256']==digest(OUT/'combined-confirm.json.gz')
    supplement=json.loads((OUT/'supplement-plan.json').read_text())
    extra=read(OUT/'supplement-confirm.json.gz');combined=read(OUT/'combined-confirm.json.gz')
    assert extra['declaration']==supplement and len(extra['rows'])==6000
    assert supplement['screen_sha256']==digest(OUT/'screen.json.gz')
    assert supplement['source_sha256']==digest(HERE/'supplement.py')
    assert combined['source_sha256']['original_confirmation_sha256']==digest(OUT/'confirm.json.gz')
    assert combined['source_sha256']['supplement_confirmation_sha256']==digest(OUT/'supplement-confirm.json.gz')
    assert len(combined['rows'])==30000 and len(combined['calls'])==3000
    assert len(training['cases'])==600 and len({c['id'] for c in training['cases']})==100
    assert Counter(c['type'] for c in training['cases'])==dict.fromkeys(sim.TYPES,120)
    assert Counter(c['snr_db'] for c in training['cases'])=={-18.:200,-15.:200,-10.:200}
    assert Counter(c['noise_rep'] for c in training['cases'])=={0:300,1:300}
    refs=starting_layouts();reference_ids={c['id'] for c in refs}
    physical=[]
    for config in variants():
        c=json.loads((OUT/(config['id']+'.json')).read_text())
        assert all(c[k]==v for k,v in config.items()) and c['source_plan_sha256']==digest(OUT/'plan.json')
        seed=refs[c['start_index']]
        assert c['module_yaw_deg']==seed['module_yaw_deg']
        assert c['controller_bottom_face_xyz_mm']==seed['controller_bottom_face_xyz_mm']
        assert np.max(np.abs(np.array(c['positions_mm'])-seed['positions_mm']))<=20+1e-7
        result=physical_screen(c);assert result['feasible']
        assert abs(result['route_max_mm']-c['physical']['route_max_mm'])<1e-8
        physical.append({'geometry':c['id'],'feasible':True,'max_cable_allowance_mm':result['route_max_mm']})
    ids={}
    for stage,data,count,names,snrs in [('screen',screen,600,reference_ids|{c['id'] for c in variants()},[-18.,-15.,-10.]),
                                     ('confirm',confirm,3000,reference_ids|set(selection['finalists']),[-15.,-10.])]:
        assert set(data['settings']['layouts'])==names
        assert len(data['rows'])==count*len(names)*len(snrs)
        ids[stage]={c['id'] for c in data['calls']};assert len(ids[stage])==count
        assert len({(r['call_id'],r['geometry'],r['snr_db']) for r in data['rows']})==len(data['rows'])
        assert Counter(c['type'] for c in data['calls'])==dict.fromkeys(sim.TYPES,count//5)
        for name in names:
            for snr in snrs:
                group=[r for r in data['rows'] if r['geometry']==name and r['snr_db']==snr]
                assert {r['call_id'] for r in group}==ids[stage]
                assert all(np.isfinite(r['error_deg']) and 0<=r['error_deg']<=180 for r in group)
        numerical=json.loads((OUT/(stage+'-numerical-audit.json')).read_text())
        assert numerical['capture_sha256']==digest(OUT/(stage+'.json.gz'))
    assert not ids['screen']&ids['confirm']
    assert not {c['id'] for c in training['cases']}&(ids['screen']|ids['confirm'])
    assert {c['id'] for c in extra['calls']}==ids['confirm']
    assert {r['call_id'] for r in extra['rows'] if r['snr_db']==-15.}==ids['confirm']
    assert {r['call_id'] for r in extra['rows'] if r['snr_db']==-10.}==ids['confirm']
    assert len({(r['call_id'],r['geometry'],r['snr_db']) for r in combined['rows']})==30000
    supplementary=json.loads((OUT/'supplement-numerical-audit.json').read_text())
    assert supplementary['capture_sha256']==digest(OUT/'combined-confirm.json.gz')
    independent=[ROOT/'analysis/gradient-layout-search/analyze.py',ROOT/'analysis/geometry-search/physical.py',
                 ROOT/'analysis/geometry-search/hardware_constraints.json',ROOT/'analysis/narrowband-array/narrowband.py']
    files=sorted(p for p in HERE.rglob('*') if p.is_file() and p.name!='validation.json' and p.suffix not in ['.log','.pid'] and '__pycache__' not in p.parts)
    manifest={str(p.relative_to(ROOT)):digest(p) for p in files+independent}
    report={'passed':True,'interpretation':'Checks provenance, populations and mechanical constraints; does not certify acoustic superiority, optimizer convergence or printable fixture readiness.',
            'unique_training_calls':100,'training_noisy_conditions':600,'screen_calls_per_layout_per_snr':600,
            'screen_estimates':len(screen['rows']),'confirmation_calls_per_layout_per_snr':3000,
            'confirmation_estimates':len(confirm['rows']),'physical':physical,
            'supplement_confirmation_estimates':len(extra['rows']),
            'total_confirmation_estimates':len(combined['rows']),
            'numerical_audits_passed':{stage:json.loads((OUT/(stage+'-numerical-audit.json')).read_text())['passed'] for stage in ['screen','confirm']},
            'file_sha256':manifest}
    save(OUT/'validation.json',report)
    print('validated',len(files),'study files; all 12 geometries feasible; populations disjoint',flush=True)

if __name__=='__main__':main()
