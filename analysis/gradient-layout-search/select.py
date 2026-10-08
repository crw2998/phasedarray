"""Preselect two gradient candidates using training calls only."""
import json
from core import OUT, save, digest, TRAIN_SEEDS, HOLDOUT_SEEDS
from artifacts import read


def main():
    data=read(OUT/'screen.json.gz')
    assert data['settings']['stage']=='screen' and data['settings']['seeds']==list(TRAIN_SEEDS)
    assert not set(TRAIN_SEEDS)&set(HOLDOUT_SEEDS)
    summaries=data['summaries'];base=summaries['current-split']
    rate=base['-15.0']['mixture']['large_error']['20']['fraction']
    rows=[]
    for name,values in summaries.items():
        if not name.startswith('gradient-'):continue
        weak=values['-15.0']['mixture']['large_error']['20']['fraction']
        moderate=values['-10.0']['mixture']['error_deg']['p95']
        rows.append({'id':name,'weak_rate':weak,'moderate_p95_deg':moderate,'passes_training_weak_gate':weak<=rate+.005})
    eligible=sorted([r for r in rows if r['passes_training_weak_gate']],key=lambda r:(r['moderate_p95_deg'],r['weak_rate'],r['id']))
    if not eligible:
        eligible=sorted(rows,key=lambda r:(r['weak_rate'],r['moderate_p95_deg'],r['id']))
    if not eligible:raise ValueError('No physically and globally admissible optimized candidate')
    chosen=eligible[:2]
    if len(chosen)==1:
        other=sorted([r for r in rows if r not in chosen],key=lambda r:(r['weak_rate'],r['moderate_p95_deg']))
        if other:chosen+=other[:1]
    report={'screen_sha256':digest(OUT/'screen.json.gz'),'training_calls':600,
            'selection_uses_holdout':False,'reference_weak_rate':rate,'candidate_screen':rows,
            'primary':chosen[0]['id'],'secondary':chosen[1]['id'] if len(chosen)>1 else None,
            'finalists':[r['id'] for r in chosen],
            'policy':'Lowest -10dB p95 among training -15dB >=20deg rates within0.5pp of current. Secondary is next eligible; otherwise a weak-rate contrast.',
            'primary_training_gate_passed':chosen[0]['passes_training_weak_gate'],
            'holdout_acceptance_policy':'Assess paired95% intervals. Primary should improve -10dB p95 and have -15dB >=20deg difference upper bound <=+0.5pp; otherwise report inconclusive or decline recommendation.'}
    if (OUT/'selection.json').exists() and json.loads((OUT/'selection.json').read_text())!=report:
        raise ValueError('Refusing changed selection after it was frozen')
    save(OUT/'selection.json',report);print(json.dumps(report),flush=True)


if __name__=='__main__':main()
