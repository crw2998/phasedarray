"""Cross-check the finished artifacts against their inputs and each other."""
import csv
import json
from pathlib import Path
from assess import load_final
from extend_contrast import rows_digest
from search import OUT, HERE, load_catalog, physical_screen, save, digest, sim


def main():
    r=load_final();catalog=load_catalog();ids=list(r['settings']['geometry_positions_mm'])
    byid={c['id']:c for c in catalog['candidates']};final_hash=digest(OUT/'final.json')
    for c in catalog['candidates']:
        if physical_screen(c)!=c['physical']:raise ValueError('Packaging inputs/results changed')
    extension=json.loads((OUT/'contrast-extension.json').read_text())
    old=extension['retained_geometry_ids']
    prefix=extension['existing_rows']//(len(old)*len(r['settings']['snr_db'])*len(r['settings']['seeds'])*len(sim.TYPES))
    retained=[v for v in r['scenarios'] if v['geometry'] in old and v['sample']<prefix]
    if len(retained)!=extension['existing_rows'] or rows_digest(retained)!=extension['retained_rows_sha256']:
        raise ValueError('The existing paired scenarios were changed by extension')
    assessment=json.loads((OUT/'assessment.json').read_text())
    convergence=json.loads((OUT/'convergence.json').read_text())
    dense=json.loads((OUT/'dense-search-audit.json').read_text())
    for a in [assessment,convergence,dense]:
        if a['final_sha256']!=final_hash:raise ValueError('Stale final analysis')
    for a in [assessment,dense]:
        if a['analysis_script_sha256']!=digest(HERE/'assess.py'):raise ValueError('Analysis source changed')
    if not convergence['numerical_checks_passed'] or not dense['passed']:
        raise ValueError('Numerical search audit failed')
    boundary=json.loads((OUT/'boundary-audit.json').read_text())
    if boundary['catalog_sha256']!=digest(OUT/'catalog.json') or not boundary['passed']:
        raise ValueError('Boundary audit failed or stale')
    if boundary['script_sha256']!=digest(HERE/'boundary.py'):raise ValueError('Boundary audit source changed')
    if {v['geometry'] for v in boundary['checks']}!=set(ids):raise ValueError('Boundary layouts incomplete')
    rows=list(csv.DictReader((OUT/'summary.csv').open()))
    if len(rows)!=len(ids)*len(r['settings']['snr_db'])*6:raise ValueError('Incomplete CSV')
    for row in rows:
        group=assessment['summaries'][row['geometry']][str(float(row['snr_db']))]
        d=group['mixture'] if row['call_type']=='mixture' else group['types'][row['call_type']]
        expected={'samples':d['samples'],'error_p50_deg':d['error_deg']['p50'],'error_p95_deg':d['error_deg']['p95'],
            'p95_ci_low':d['error_deg']['p95_bootstrap_95_interval'][0],
            'p95_ci_high':d['error_deg']['p95_bootstrap_95_interval'][1],
            'error_ge20_fraction':d['large_error']['20']['fraction'],
            'rate_ci_low':d['large_error']['20']['wilson_95_interval'][0],
            'rate_ci_high':d['large_error']['20']['wilson_95_interval'][1]}
        if any(float(row[k])!=v for k,v in expected.items()):raise ValueError('CSV differs from assessment')
    narrow=json.loads((OUT/'narrowband-comparison.json').read_text())
    if narrow['catalog_sha256']!=digest(OUT/'catalog.json') or set(narrow['summaries'])!=set(ids):
        raise ValueError('Narrowband inputs stale or incomplete')
    narrow_script='extend_narrowband.py' if 'extension_prior_report_sha256' in narrow else 'assess.py'
    if narrow['analysis_script_sha256']!=digest(HERE/narrow_script):raise ValueError('Narrowband analysis source changed')
    for name in ids:
        a=json.loads((OUT/(name+'-narrowband.json')).read_text())
        if a['geometry']['positions_mm']!=byid[name]['positions_mm'] or a['summary']!=narrow['summaries'][name]['summary']:
            raise ValueError('Narrowband geometry/summary changed')
        if a['settings']['samples_per_seed']!=narrow['common_samples_per_seed'] or a['settings']['seeds']!=narrow['seeds']:
            raise ValueError('Narrowband populations are not matched')
        if not narrow['summaries'][name]['search_stable']:raise ValueError('Narrowband search audit failed')
    positions=list(csv.DictReader((OUT/'target-positions.csv').open()))
    if len(positions)!=len(ids)*8:raise ValueError('Target-coordinate CSV incomplete')
    for row in positions:
        c=byid[row['layout']];i=int(row['microphone'])-1
        if [float(row[k]) for k in ['target_acoustic_x_mm','target_acoustic_y_mm','target_acoustic_z_mm']]!=c['positions_mm'][i]:
            raise ValueError('Target-coordinate CSV changed acoustic position')
        if float(row['module_yaw_deg'])!=c['module_yaw_deg'][i]:raise ValueError('Target-coordinate CSV changed board yaw')
        cables=c['physical'].get('cables',[]);expected_port=cables[i]['controller_port'] if i<len(cables) else ''
        if row['proposed_controller_port']!=expected_port:raise ValueError('Provisional port assignment changed')
    directional=json.loads((OUT/'directional-assessment.json').read_text())
    if directional['final_sha256']!=final_hash or directional['script_sha256']!=digest(HERE/'directions.py'):
        raise ValueError('Directional analysis stale')
    unsettled=[{'geometry':g['geometry'],'snr_db':g['snr_db'],'type':g['type']} for g in convergence['groups'] if not g['passed']]
    save(OUT/'validation.json',{'script_sha256':digest(Path(__file__)),'final_sha256':final_hash,
        'catalog_sha256':digest(OUT/'catalog.json'),'source_and_call_reconstruction_passed':True,
        'packaging_recalculation_passed':True,'retained_paired_scenarios_unchanged':True,
        'csv_matches_assessment':True,'target_coordinates_match_catalog':True,'numerical_audits_passed':True,'narrowband_populations_matched':True,
        'unsettled_call_groups':unsettled,'unsettled_narrowband_layouts':[n for n,v in narrow['summaries'].items()
            if not v['pooled_stable'] or not v['frequency_bins_stable']],
        'sampling_note':'Numerical correctness and population stability are distinct. Unsettled groups retain explicit uncertainty.'})
    print('Artifact validation passed;',len(unsettled),'unsettled call groups',flush=True)


if __name__=='__main__':main()
