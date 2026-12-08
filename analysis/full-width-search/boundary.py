"""Deterministic noiseless horizon/zenith checks, outside probability estimates."""
import json
from pathlib import Path
import numpy as np
from search import OUT, sim, load_catalog, save, digest


def main():
    catalog=load_catalog();mapping={c['id']:c for c in catalog['candidates']}
    ids=json.loads((OUT/'selection.json').read_text())['ids']
    if 'wide-irregular-corners' not in ids:ids.insert(-1,'wide-irregular-corners')
    probes=[(a,0.) for a in np.arange(22.5,360.,45.)]+[(0.,90.)]
    waveforms={}
    for ti,kind in enumerate(sim.TYPES):
        waveforms[kind]=sim.make_call(kind,np.random.default_rng(np.random.SeedSequence([94612,ti])))
    rows=[]
    for name in ids:
        searcher=sim.CorrelationSearch(mapping[name]['positions_mm'],3.,12)
        for kind,(spec,f,mask,meta,_) in waveforms.items():
            for az,el in probes:
                source=sim.unit_direction(az,el)
                channels=spec[None]*np.exp(2j*np.pi*f*(searcher.positions_m@source/sim.SPEED)[:,None])
                searcher.set_channels(channels);estimate,_,_=searcher.estimate()
                scores=sim.direct_scores(searcher,channels,[source,estimate])
                row={'geometry':name,'type':kind,'azimuth_deg':float(az),'elevation_deg':el,
                     'error_deg':float(sim.angle_deg(estimate,source)),
                     'direct_objective_deficit_relative_to_source':max(0.,float(scores[0]-scores[1]))/max(abs(float(scores[0])),1.)}
                rows.append(row)
        selected=[r for r in rows if r['geometry']==name]
        print('Boundary',name,'max error',max(r['error_deg'] for r in selected),flush=True)
    save(OUT/'boundary-audit.json',{'catalog_sha256':digest(OUT/'catalog.json'),
        'script_sha256':digest(Path(__file__)),'seed':94612,'noise':'none',
        'description':'One call per type; eight off-grid horizon directions and zenith; diagnostic, not a population rate.',
        'checks':rows,'passed':all(r['error_deg']<.5 and r['direct_objective_deficit_relative_to_source']<.001 for r in rows)})


if __name__=='__main__':main()
