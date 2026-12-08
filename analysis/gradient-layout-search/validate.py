"""Provenance, population, physical and export checks for the completed round."""
import csv
import hashlib
import json
import platform
from collections import Counter
import numpy as np
from core import HERE, ROOT, OUT, TRAIN_SEEDS, HOLDOUT_SEEDS, TYPES, digest, save
from artifacts import read
from corridor import physical_screen
from constraint_archive import load


def main():
    plan=json.loads((OUT/'plan.json').read_text());starts=json.loads((OUT/'starts-60.json').read_text())['candidates']
    optimization=json.loads((OUT/'optimization.json').read_text());records=optimization['completed_starts']
    assert len(starts)==len(records)==60 and len({r['start_id'] for r in records})==60
    assert Counter(r.get('family','reference') for r in starts)['independent-global-random']==30
    assert {r['start_id'] for r in records}=={r['id'] for r in starts}
    for relative,sha in plan['source_sha256'].items():assert digest(ROOT/relative)==sha,relative
    training=json.loads((OUT/'training-calls.json').read_text())['calls']
    assert len(training)==3000 and len({r['id'] for r in training})==3000
    assert Counter(c['type'] for c in training)==dict.fromkeys(TYPES,600)
    assert not set(TRAIN_SEEDS)&set(HOLDOUT_SEEDS)
    archives=0
    for record in records:
        assert np.array(record['positions_mm']).shape==(8,3)
        checked=physical_screen(record)
        assert checked['feasible']==record['physical']['feasible'],record['id']
        assert checked['route_max_mm']==record['physical']['route_max_mm'],record['id']
        active,hard=load(OUT/(record['id']+'-constraints.npz'))
        assert active.shape==(3000,44,3) and hard.shape==(3000,)
        assert np.allclose(np.linalg.norm(active,axis=-1),1,atol=1e-12)
        assert len(record['stages'])==3
        archives+=1
    dense=json.loads((OUT/'dense-ambiguity.json').read_text());assert dense['complete'] and len(dense['geometries'])==62
    assert all(r['admissible']==(r['physical_feasible'] and r['coarse_ambiguity_feasible'] and r['dense_ambiguity_feasible']) for r in dense['geometries'])
    selection=json.loads((OUT/'selection.json').read_text())
    screen=read(OUT/'screen.json.gz');final=read(OUT/'final.json.gz')
    assert selection['screen_sha256']==digest(OUT/'screen.json.gz') and not selection['selection_uses_holdout']
    if (OUT/'selection-gate-audit.json').exists():
        gate=json.loads((OUT/'selection-gate-audit.json').read_text())
        assert gate['frozen_selection_sha256']==digest(OUT/'selection.json') and gate['screen_sha256']==digest(OUT/'screen.json.gz')
        assert gate['finalists_unchanged'] and not gate['uses_holdout_results']
        base=screen['summaries']['current-split']['-15.0']['mixture']
        for row in gate['corrected_candidate_screen']:
            group=screen['summaries'][row['id']]['-15.0']['mixture']
            expected=200*(group['large_error']['20']['count']-base['large_error']['20']['count'])<=group['samples']
            assert expected==row['passes_training_weak_gate']
        ranked=sorted((r for r in gate['corrected_candidate_screen'] if r['passes_training_weak_gate']),key=lambda r:(r['moderate_p95_deg'],r['weak_rate'],r['id']))
        assert [r['id'] for r in ranked[:2]]==selection['finalists']
    assert set(selection['finalists'])<=set(screen['settings']['geometries'])
    assert set(final['settings']['geometries'])==set(selection['finalists'])|{'current-split','x-stretch-140-mixed-jacks'}
    populations={}
    for stage,data,seeds,n in [('screen',screen,TRAIN_SEEDS,20),('final',final,HOLDOUT_SEEDS,100)]:
        assert data['settings']['seeds']==list(seeds)
        assert len(data['calls'])==len(seeds)*n*5
        ids={c['id'] for c in data['calls']};assert len(ids)==len(data['calls'])
        assert Counter(c['type'] for c in data['calls'])==dict.fromkeys(TYPES,len(seeds)*n)
        rows=data['scenarios'];keys={(r['call_id'],r['geometry'],r['snr_db']) for r in rows}
        assert len(keys)==len(rows)
        for c in data['calls']:
            levels=data['settings']['snr_db']+([-20] if stage=='final' and c['seed'] in HOLDOUT_SEEDS[:5] and c['sample']<40 else [])
            for name in data['settings']['geometries']:
                for snr in levels:assert (c['id'],name,snr) in keys
        for relative,sha in data['source_sha256'].items():assert digest(ROOT/relative)==sha,relative
        for r in rows:assert r['call_id'] in ids and np.isfinite(r['error_deg']) and 0<=r['error_deg']<=180
        populations[stage]={'calls':len(ids),'geometries':len(data['settings']['geometries']),'estimates':len(rows)}
    assert not {c['id'] for c in screen['calls']}&{c['id'] for c in final['calls']}
    for name in selection['finalists']:
        exported=OUT/(name+'-coordinates.csv')
        with exported.open(newline='') as handle:coords=list(csv.DictReader(handle))
        original=next(r for r in records if r['id']==name)
        assert np.array_equal(np.array([[float(c[k]) for k in ['x_mm','y_mm','z_mm']] for c in coords]),original['positions_mm'])
    assessment=json.loads((OUT/'assessment.json').read_text());audit=json.loads((OUT/'capture-audit.json').read_text())
    assert assessment['final_sha256']==audit['final_sha256']==digest(OUT/'final.json.gz')
    assert assessment['selection_sha256']==audit['selection_sha256']==digest(OUT/'selection.json')
    assert len(audit['capture_checks'])>=15*len(final['settings']['geometries'])
    assert len(audit['noiseless_boundary_checks'])==45*len(final['settings']['geometries'])
    manifest={str(p.relative_to(HERE)):digest(p) for p in sorted(HERE.rglob('*')) if p.is_file() and
              p.suffix not in ['.log','.pending','.pyc','.pid'] and p.name not in ['validation.json','pipeline-status.json'] and
              '-part0.json.gz' not in p.name and '-part1.json.gz' not in p.name and '__pycache__' not in p.parts}
    result={'passed':True,'starts':60,'independent_global_random':30,'constraint_archives_reconstructed':archives,
            'training_loss_calls':3000,'capture_populations':populations,'fresh_holdout':True,
            'numerical_audit_passed':audit['passed'],'primary_acceptance_gates':assessment['primary_acceptance_gates'],
            'python_version':platform.python_version(),'numpy_version':np.__version__,'sha256':manifest}
    save(OUT/'validation.json',result);print(json.dumps({k:v for k,v in result.items() if k!='sha256'}),flush=True)


if __name__=='__main__':main()
