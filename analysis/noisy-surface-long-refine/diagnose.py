"""Post hoc exact-score diagnosis; does not alter training or the fresh comparison."""
import numpy as np
from scipy.optimize import minimize
from report import OUT, ROOT, layouts, sim, save, digest
from artifacts import read as compressed
from population import realization


def direction(angles):
    azimuth, elevation = angles
    return np.array([np.cos(elevation)*np.cos(azimuth),
                     np.cos(elevation)*np.sin(azimuth), np.sin(elevation)])


def angles(v):
    return np.array([np.arctan2(v[1], v[0]), np.arcsin(np.clip(v[2], -1, 1))])


def main():
    data = compressed(OUT/'confirm.json.gz')
    row = max((r for r in data['rows'] if r['geometry']=='long-05' and r['snr_db']==-10),
              key=lambda r: r['error_deg'])
    seed, sample, kind = map(int, row['call_id'].split('-'))
    spectrum, frequencies, noise, rms, meta = realization(seed, sample, kind)
    true = np.array(meta['source'])
    wrong = np.array(row['estimated_direction'])
    normalizer = 32*np.sum(np.abs(spectrum)**2)
    records = []
    for name in ['previous-mass-04', 'long-05']:
        search = sim.CorrelationSearch(layouts()[name]['positions_mm'])
        channels = spectrum[None]*np.exp(2j*np.pi*frequencies*(search.positions_m@true/sim.SPEED)[:, None])
        channels += noise*rms*10**(.5)
        maxima = {}
        for label, start in [('true_basin', true), ('rival_basin', wrong)]:
            initial = angles(start)
            radius = np.deg2rad(6)
            result = minimize(lambda x: -sim.direct_scores(search, channels, direction(x))[0]/normalizer,
                              initial, method='L-BFGS-B',
                              bounds=[(initial[0]-radius, initial[0]+radius),
                                      (max(0, initial[1]-radius), min(np.pi/2, initial[1]+radius))],
                              options={'maxiter':500, 'ftol':1e-13, 'gtol':1e-8})
            estimate = direction(result.x)
            maxima[label] = {'direction':estimate.tolist(), 'error_deg':float(sim.angle_deg(estimate, true)),
                             'normalized_exact_score':float(-result.fun), 'solver_success':bool(result.success)}
        observed = next(r for r in data['rows'] if r['geometry']==name and r['snr_db']==-10
                        and r['call_id']==row['call_id'])
        records.append({'geometry':name, 'recorded_error_deg':observed['error_deg'], 'local_maxima':maxima,
                        'rival_minus_true_exact_score':maxima['rival_basin']['normalized_exact_score']-
                                                        maxima['true_basin']['normalized_exact_score']})
    assert all(m['solver_success'] for r in records for m in r['local_maxima'].values())
    save(OUT/'strong-call-counterexample.json',
         {'post_hoc':True, 'purpose':'Explain the rare strong-call error; no new optimization or selection rule.',
          'call':meta, 'snr_db':-10, 'records':records,
          'confirm_sha256':digest(OUT/'confirm.json.gz'),
          'diagnostic_source_sha256':digest(ROOT/'analysis/noisy-surface-long-refine/diagnose.py'),
          'method':'Independent full-frequency cross power; locally maximize within +-6 degrees of true and rival angle seeds. This is not a proof of global optimality.'})
    for r in records:
        print(r['geometry'], r['local_maxima'], 'rival-minus-true', r['rival_minus_true_exact_score'])


if __name__=='__main__':
    main()
