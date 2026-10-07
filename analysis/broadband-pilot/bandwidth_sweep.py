"""Exploratory whole-event energy response; not a finite-window/noise simulation.

Broadband power is integrated BEFORE finding local maxima. Uniform-band kernels
are exact, not discrete-frequency quadrature; arbitrary mixtures can represent
uneven spectra and harmonics. Narrowband geometry/reports remain unchanged.
"""
import argparse
import json
import math
import sys
import time
from pathlib import Path
import numpy as np
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / 'narrowband-array'))
from narrowband import HemisphereSearch, angle_deg, summarize, unit_direction

PROFILES = [
    {'name':'tone-7500', 'terms':[[1.,7500.,0.]]},
    {'name':'band-7250-7750', 'terms':[[1.,7500.,500.]]},
    {'name':'band-7000-8000', 'terms':[[1.,7500.,1000.]]},
    {'name':'band-6500-8500', 'terms':[[1.,7500.,2000.]]},
    {'name':'band-5000-10000', 'terms':[[1.,7500.,5000.]]},
    {'name':'harmonics-5000-10000', 'terms':[[.5,5000.,0.],[.5,10000.,0.]]},
    {'name':'90pct-tone-10pct-wide', 'terms':[[.9,7500.,0.],[.1,7500.,5000.]]},
]

class SpectralSearch(HemisphereSearch):
    def __init__(self, positions, terms, grid_deg=3., refine_top=16, speed_m_s=343.):
        super().__init__(positions, grid_deg, speed_m_s, refine_top)
        t = np.asarray(terms, dtype=float)
        if t.ndim != 2 or t.shape[1] != 3 or not np.isfinite(t).all():
            raise ValueError('Terms must be finite [weight, center_Hz, width_Hz]')
        if (t[:,0]<0).any() or t[:,0].sum()<=0 or (t[:,2]<0).any() or (t[:,1]-t[:,2]/2<=0).any():
            raise ValueError('Positive total weight and positive frequency support required')
        t[:,0] /= t[:,0].sum()
        self.terms = t
        a,b = np.triu_indices(len(self.positions_m),1)
        self.pairs = (self.positions_m[a]-self.positions_m[b])/self.speed
        self.pair_projected = self.flat @ self.pairs.T

    def kernel_power(self, tau):
        kernel = np.zeros_like(tau)
        for weight, center, width in self.terms:
            kernel += weight*np.cos(2*np.pi*center*tau)*np.sinc(width*tau)
        n = len(self.positions_m)
        return np.clip((n+2*kernel.sum(axis=-1))/(n*n),0,1)

    def vector_response(self, source, steering):
        return self.kernel_power((np.asarray(steering)-source) @ self.pairs.T)

    def response(self, source, frequency):
        return self.kernel_power(self.pair_projected-source @ self.pairs.T)

    def refine(self, source, frequency, start):
        # Same tangent search as the narrowband harness, with the spectral response.
        point = np.array(start,dtype=float)
        best = float(self.vector_response(source,point))
        step = np.deg2rad(self.step)
        for _ in range(192):
            if step<=np.deg2rad(.0125): break
            axis = np.array([0.,0.,1.]) if abs(point[2])<.9 else np.array([1.,0.,0.])
            a=np.cross(point,axis); a/=np.linalg.norm(a); b=np.cross(point,a)
            phases=np.arange(8)*np.pi/4
            tangents=np.cos(phases)[:,None]*a+np.sin(phases)[:,None]*b
            candidates=np.cos(step)*point+np.sin(step)*tangents
            candidates[:,2]=np.maximum(candidates[:,2],0)
            candidates/=np.linalg.norm(candidates,axis=1)[:,None]
            powers=self.vector_response(source,candidates); index=int(powers.argmax())
            if powers[index]>best+1e-12:
                point,best=candidates[index],float(powers[index])
            else: step/=2
        return point,best


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--samples-per-seed',type=int,default=64)
    parser.add_argument('--output',type=Path,default=HERE/'results.json')
    args=parser.parse_args()
    seeds=[35117,82601]; sources=[]
    for seed in seeds:
        rng=np.random.default_rng(seed)
        uniform=rng.random((args.samples_per_seed,2))
        for xy in uniform:
            sources.append((seed,unit_direction(360*xy[0],np.rad2deg(np.arcsin(xy[1])))))
    ids=['fixture-v2-baseline','split-irregular-banks-0047','staggered-interleaved-0257']
    results=[];start=time.perf_counter()
    for name in ids:
        c=json.loads((HERE.parent/'geometry-search/results'/f'{name}.json').read_text())
        for profile in PROFILES:
            search=SpectralSearch(c['positions_mm'],profile['terms']); rows=[]
            for seed,source in sources:
                row=search.assess(source,7500.);row.update(source=source.tolist(),seed=seed)
                rows.append(row)
            # Separate mesh accuracy probes; no assertion of population convergence.
            order=np.argsort([r['competitor_db'] if r['competitor_db'] is not None else -150 for r in rows])[::-1]
            chosen=list(dict.fromkeys(list(map(int,order[:3]))+[int(np.argmax([r['main_lobe_equivalent_diameter_deg'] for r in rows]))]))
            fine=SpectralSearch(c['positions_mm'],profile['terms'],grid_deg=1.5,refine_top=32)
            checks=[]
            for i in chosen:
                old=rows[i];new=fine.assess(old['source'],7500.)
                delta=abs((old['competitor_db'] if old['competitor_db'] is not None else -150)-(new['competitor_db'] if new['competitor_db'] is not None else -150))
                checks.append({'index':i,'peak_delta_db':delta,'area_delta_sr':abs(old['connected_half_power_area_sr']-new['connected_half_power_area_sr'])})
            endpoints=[search.assess(unit_direction(a,e),7500.) for a,e in [(0,0),(45,0),(123,45),(270,75),(0,90)]]
            entry={'geometry':name,'positions_mm':c['positions_mm'],'profile':profile,'summary':summarize(rows),
                   'per_seed':{str(seed):summarize([r for r in rows if r['seed']==seed]) for seed in seeds},
                   'boundary_summary':summarize(endpoints),'fine_search_checks':checks,
                   'checked_search_stable':all(q['peak_delta_db']<=.15 and q['area_delta_sr']<=.03 for q in checks),
                   'scenarios':rows}
            results.append(entry)
            print(name,profile['name'],'p95',round(entry['summary']['competing_peak_db']['p95'],3),'width',round(entry['summary']['main_lobe_equivalent_diameter_deg']['p95'],1),'fine',entry['checked_search_stable'],flush=True)
    report={'model':'Ideal complete-event, spectrum-weighted delay-and-sum energy, upper hemisphere',
            'formula':'P(v)= [N+2 sum_i<j sum_terms w cos(2*pi*fc*tau_ij) sinc(B*tau_ij)]/N^2; tau_ij=(ri-rj).(v-u)/c',
            'settings':{'seeds':seeds,'samples_per_seed':args.samples_per_seed,'random_directions':len(sources),'speed_m_s':343.,'grid_deg':3.,'fine_grid_deg':1.5,'refine_top':16},
            'population_convergence_established':False,
            'limitations':['Synthetic spectra, not the measured distribution of flight calls.',
                           'Exploratory fixed population: rare-event rates and p95 estimates have not passed an adaptive convergence audit.',
                           'Complete-event energy is assumed; short windows, signal clipping, motion, noise and microphone/channel error are not modeled.',
                           'No reflections, fixture scattering, propagation attenuation or multiple simultaneous sources.',
                           'Strong-peak rates are not localization failure probabilities. Beam diameter is not bearing error.'],
            'results':results,'elapsed_seconds':time.perf_counter()-start}
    args.output.write_text(json.dumps(report,indent=2,allow_nan=False)+'\n')
    print('saved',args.output,'seconds',report['elapsed_seconds'],flush=True)

if __name__=='__main__':main()
