"""Add a prespecified wide-baseline contrast to the same held-out call set.

Existing rows are retained only when all code, catalog, coordinates, seeds and
call-model bindings match. New geometry rows use identical indexed RNG streams.
Run after the initial final study has finished; never mutate an active run.
"""
import argparse
import hashlib
import json
import search
from assess import load_final
from search import OUT, digest, save, load_catalog, run_study, FINAL_SEEDS, FINAL_SNRS


def rows_digest(rows):
    ordered=sorted(rows,key=lambda v:(v['call_id'],v['geometry'],v['snr_db']))
    return hashlib.sha256(json.dumps(ordered,sort_keys=True,separators=(',',':')).encode()).hexdigest()


def add_contrast(name='wide-irregular-corners'):
    catalog=load_catalog();mapping={c['id']:c for c in catalog['candidates']}
    selection=json.loads((OUT/'selection.json').read_text());r=load_final()
    old_ids=selection['ids']
    old_binding={'sources':search.bindings(),'catalog_sha256':digest(OUT/'catalog.json'),'geometry_ids':old_ids}
    if r['experiment_binding']!=old_binding:raise ValueError('Cannot extend stale study')
    if name in old_ids:return
    if not mapping[name]['physical']['feasible']:raise ValueError('Contrast failed packaging screen')
    targets=r['settings']['samples_per_type_per_seed_by_snr']
    if len(set(targets.values()))!=1:raise ValueError('Add contrast before selective population extensions')
    # Verify the complete old population before rebinding to its superset.
    for snr,n in r['settings']['samples_per_type_per_seed_by_snr'].items():
        for g in old_ids:
            if sum(v['geometry']==g and v['snr_db']==float(snr) for v in r['scenarios'])!=n*10:
                raise ValueError('Old population incomplete')
    ids=old_ids[:-1]+[name]+old_ids[-1:]
    selection['automatic_ids']=old_ids;selection['ids']=ids
    selection['additional_contrast']={'id':name,'reason':'Prespecified deliberate maximum-baseline comparison; not selected using holdout outcomes.'}
    save(OUT/'selection.json',selection)
    r['settings']['geometry_positions_mm'][name]=mapping[name]['positions_mm']
    r['experiment_binding']['geometry_ids']=ids
    r['extension_provenance']={'retained_geometry_ids':old_ids,'added':name,'existing_rows':len(r['scenarios']),
                               'original_final_sha256':digest(OUT/'final.json'),
                               'retained_rows_sha256':rows_digest(r['scenarios'])}
    save(OUT/'contrast-extension.json',r['extension_provenance'])
    save(OUT/'final.json',r)
    report=run_study(ids,OUT/'final.json',next(iter(targets.values())),FINAL_SEEDS,FINAL_SNRS,resume=True)
    retained=[v for v in report['scenarios'] if v['geometry'] in old_ids]
    if rows_digest(retained)!=r['extension_provenance']['retained_rows_sha256']:
        raise ValueError('Existing scenario values changed while extending')
    report['extension_provenance']=r['extension_provenance'];save(OUT/'final.json',report)
    print('Added contrast',name,'final estimates',len(report['scenarios']),flush=True)


if __name__=='__main__':
    ap=argparse.ArgumentParser();ap.add_argument('--name',default='wide-irregular-corners');args=ap.parse_args();add_contrast(args.name)
