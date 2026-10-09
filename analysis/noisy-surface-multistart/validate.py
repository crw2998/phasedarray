"""Population, source provenance, mechanical and numerical release checks."""
import hashlib
import json
from pathlib import Path
import platform
import sys
import numpy as np
from population import HERE,ROOT,OUT,save,digest,physical_screen,TRAIN_SEEDS,COUNT,REPS,pilot_model
from artifacts import read

def validate_training():
    plan=json.loads((OUT/'plan.json').read_text())
    for name,sha in plan['source_sha256'].items():assert digest(ROOT/name)==sha,name
    amendment=json.loads((OUT/'implementation-amendment.json').read_text())
    assert amendment['original_protocol_sha256']==digest(OUT/'plan.json')
    for name,sha in amendment['source_sha256'].items():assert digest(HERE/name)==sha
    data=json.loads((OUT/'training-calls.json').read_text());cases=data['cases']
    assert len(cases)==6000 and len({c['id'] for c in cases})==3000
    keys={(c['seed'],c['sample'],pilot_model.sim.TYPES.index(c['type']),c['noise_rep']) for c in cases}
    expected={(seed,sample,ti,rep) for seed in TRAIN_SEEDS for sample in range(COUNT) for ti in range(5) for rep in range(REPS)}
    assert keys==expected and len(keys)==len(cases)
    assert len(plan['starts'])==60 and sum(c['family']=='independent-global-random' for c in plan['starts'])==30
    records={};physical=[]
    for phase,count in [('broad',60),('refine',8),('fine',4),('hyper',8),('hyper_fine',2)]:
        paths=sorted((OUT/phase).glob('*.json'));assert len(paths)==count,(phase,len(paths))
        records[phase]=[json.loads(p.read_text()) for p in paths]
        for p,c in zip(paths,records[phase]):
            assert c['source_plan_sha256']==digest(OUT/'plan.json')
            result=physical_screen(c);assert result['feasible'],str(p)
            assert abs(result['route_max_mm']-c['physical']['route_max_mm'])<1e-7
            if c['parent_sha256'] is not None:
                assert digest(OUT/c['parent_phase']/(c['id']+'.json'))==c['parent_sha256']
            for s in c['stages']:
                if 'execution_sha256' in s:assert s['execution_sha256']==digest(HERE/'train_fast.py')
            physical.append({'phase':phase,'id':c['id'],'route_max_mm':result['route_max_mm']})
    stages=[s for group in records.values() for c in group for s in c['stages']]
    assert len(stages)==142
    value={'passed':True,'study_source_sha256':plan['source_sha256'],'plan_sha256':digest(OUT/'plan.json'),
           'training_unique_calls':3000,'noise_realizations':6000,'starts':60,'global_random_starts':30,
           'physical_checks':physical,'successful_optimizer_stages':sum(s['solver_success'] for s in stages),
           'optimizer_stages':142,'interpretation':'Training provenance and mechanical checks; not acoustic superiority or convergence.'}
    save(OUT/'training-validation.json',value)
    return value

def final():
    validate_training();screen=read(OUT/'screen.json.gz');confirm=read(OUT/'confirm.json.gz')
    training=json.loads((OUT/'training-calls.json').read_text())['cases']
    populations=[{c['id'] for c in x} for x in [training,screen['calls'],confirm['calls']]]
    assert list(map(len,populations))==[3000,1500,6000]
    assert not any(a&b for i,a in enumerate(populations) for b in populations[i+1:])
    for report,expected in [(screen,1500),(confirm,6000)]:
        names=set(report['settings']['layouts'])
        assert report['settings']['plan_sha256']==digest(OUT/'plan.json')
        for name,sha in report['source_sha256'].items():assert digest(ROOT/name)==sha,name
        seeds=report['settings']['seeds'];count=report['settings']['samples_per_type_seed']
        expected_ids={f'{seed}-{sample}-{ti}' for seed in seeds for sample in range(count) for ti in range(5)}
        assert {c['id'] for c in report['calls']}==expected_ids and len(report['calls'])==expected
        assert len(report['rows'])==expected*len(names)*3
        assert len(report['rows'])==len({(r['call_id'],r['geometry'],r['snr_db']) for r in report['rows']})
        for name in names:
            assert physical_screen(report['settings']['layouts'][name])['feasible']
            for snr in [-15.,-18.,-10.]:
                rows=[r for r in report['rows'] if r['geometry']==name and r['snr_db']==snr]
                assert len(rows)==expected and all(np.isfinite(r['error_deg']) and 0<=r['error_deg']<=180 for r in rows)
                assert {r['call_id'] for r in rows}==expected_ids
                assert all(sum(r['type']==kind for r in rows)==expected//5 for kind in pilot_model.sim.TYPES)
    audit=json.loads((OUT/'numerical-audit.json').read_text());assert audit['passed'] and len(audit['checks'])==75
    assert audit['confirm_sha256']==digest(OUT/'confirm.json.gz')
    selection=json.loads((OUT/'selection.json').read_text());assert selection['screen_sha256']==digest(OUT/'screen.json.gz')
    assessment=json.loads((OUT/'assessment.json').read_text());assert assessment['confirm_sha256']==digest(OUT/'confirm.json.gz')
    quadrature=json.loads((OUT/'quadrature-audit.json').read_text());assert len(quadrature['checks'])==5
    assert all([r['directions'] for r in c['records']]==[2048,4096,8192] and c['cases']==120 for c in quadrature['checks'])
    completion=json.loads((OUT/'evaluation-done.json').read_text());assert completion['completed']
    assert completion['hard_peak_estimates']==len(screen['rows'])+len(confirm['rows'])==126000
    for name,sha in completion['source_and_result_sha256'].items():assert digest(ROOT/name)==sha,name
    import scipy
    save(OUT/'software.json',{'python':sys.version,'platform':platform.platform(),'numpy':np.__version__,'scipy':scipy.__version__})
    paths=sorted(p for p in HERE.rglob('*') if p.is_file() and p.suffix not in ['.log','.pid'] and
                 p.name not in ['validation.json'] and '__pycache__' not in p.parts and not p.name.endswith('.pending'))
    bindings={str(p.relative_to(ROOT)):digest(p) for p in paths}
    save(OUT/'validation.json',{'passed':True,'source_and_artifact_sha256':bindings,
        'population_sizes':[3000,1500,6000],'hard_peak_estimates':len(screen['rows'])+len(confirm['rows']),
        'interpretation':'Provenance, balanced independent populations, exact mechanical checks, numerical audit. Does not establish global optimization convergence or real-world performance.'})
    print('Validated',len(bindings),'source/artifact hashes;',len(screen['rows'])+len(confirm['rows']),'independent estimates',flush=True)

if __name__=='__main__':
    if len(sys.argv)>1 and sys.argv[1]=='training':validate_training()
    else:final()
