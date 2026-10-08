"""Add the prespecified contrast, retaining validated matched narrowband results."""
import json
import argparse
from pathlib import Path
from assess import assess_until_stable, assess_geometry
from search import OUT, load_catalog, digest, save


def main(minimum_common_samples=1024):
    catalog=load_catalog();mapping={c['id']:c for c in catalog['candidates']}
    prior=json.loads((OUT/'narrowband-comparison.json').read_text())
    if prior['catalog_sha256']!=digest(OUT/'catalog.json'):
        raise ValueError('Stale narrowband catalog')
    ids=json.loads((OUT/'selection.json').read_text())['ids'];results={}
    opts=dict(seeds=(77111,97217),grid_deg=3.,refine_top=16,search_check_samples=16,include_scenarios=False)
    if prior['seeds']!=list(opts['seeds']):raise ValueError('Changed narrowband seeds')
    for name in ids:
        if name in prior['summaries']:
            r=json.loads((OUT/(name+'-narrowband.json')).read_text())
            if r['geometry']['positions_mm']!=mapping[name]['positions_mm']:
                raise ValueError('Changed narrowband geometry')
            for key,expected in [('seeds',list(opts['seeds'])),('grid_deg',3.),('refine_top',16),
                                 ('samples_per_seed',prior['common_samples_per_seed']),
                                 ('frequency_hz',[3000,10000]),('speed_m_s',343.)]:
                if r['settings'][key]!=expected:raise ValueError('Changed narrowband settings')
            if r['summary']!=prior['summaries'][name]['summary']:raise ValueError('Unbound prior summary')
            results[name]=r
        else:
            results[name]=assess_until_stable(mapping[name]['positions_mm'],min_samples=512,max_samples=2048,**opts)
            save(OUT/(name+'-narrowband.json'),results[name])
            print('Added narrowband',name,'samples/seed',results[name]['settings']['samples_per_seed'],flush=True)
    common=max(minimum_common_samples,max(r['settings']['samples_per_seed'] for r in results.values()))
    for name,r in list(results.items()):
        if r['settings']['samples_per_seed']!=common:
            results[name]=assess_geometry(mapping[name]['positions_mm'],samples=common,**opts)
            save(OUT/(name+'-narrowband.json'),results[name])
    report={'catalog_sha256':digest(OUT/'catalog.json'),'analysis_script_sha256':digest(Path(__file__)),
            'extension_prior_report_sha256':digest(OUT/'narrowband-comparison.json'),
            'common_samples_per_seed':common,'seeds':list(opts['seeds']),
            'summaries':{name:{'summary':r['summary'],'frequency_bins':r['frequency_bins'],
                'pooled_stable':r['monte_carlo_stability']['monte_carlo_stable'],
                'frequency_bins_stable':r['frequency_band_stability']['stable'],
                'search_stable':r['search_convergence']['stable']} for name,r in results.items()}}
    save(OUT/'narrowband-comparison-before-contrast.json',prior)
    save(OUT/'narrowband-comparison.json',report)
    print('Saved matched narrowband comparison',common*2,'scenarios/layout',flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--minimum-common-samples',type=int,default=1024)
    main(parser.parse_args().minimum_common_samples)
