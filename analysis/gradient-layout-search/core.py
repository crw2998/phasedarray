"""Fixed 3,000-call losses with cached waveform autocorrelations and gradients."""
import hashlib
import json
from pathlib import Path
import sys
import time
import numpy as np

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
OUT = HERE/'results'
sys.path.insert(0, str(HERE.parent/'call-localization'))
sys.path.insert(0, str(HERE.parent/'analytical-array-loss'))
from simulate import FS, SPEED, TYPES, make_call, unit_direction
from loss import tangent_basis, information_scale, hemisphere_grid

TRAIN_SEEDS = (100873, 100907, 100913, 100927, 100931, 100943)
SELECT_SEEDS = TRAIN_SEEDS
HOLDOUT_SEEDS = (201007, 201019, 201031, 201037, 201049, 201073)
COUNT = 100  # per type per seed: 6*5*100 = 3000
TARGET, UPSAMPLE = 4096, 8
SCALE = FS*UPSAMPLE
EXTENT = 800  # +/-2.08 ms, exceeds maximum lag in the allowed frame.
PA, PB = np.triu_indices(8, 1)
INCIDENCE = np.zeros((28, 8))
INCIDENCE[np.arange(28), PA] = 1
INCIDENCE[np.arange(28), PB] = -1


def digest(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def save(path, value):
    path = Path(path); path.parent.mkdir(exist_ok=True, parents=True)
    tmp = path.with_suffix(path.suffix+'.pending')
    tmp.write_text(json.dumps(value, indent=2, allow_nan=False)+'\n')
    tmp.replace(path)


def source_bindings():
    paths = [HERE/'core.py', HERE/'corridor.py', HERE/'optimize.py',
             HERE.parent/'analytical-array-loss/loss.py', HERE.parent/'call-localization/simulate.py',
             HERE.parent/'narrowband-array/narrowband.py', HERE.parent/'geometry-search/physical.py',
             HERE.parent/'geometry-search/hardware_constraints.json',
             ROOT/'mechanical/prototype-fixture-v5/inputs/operating-pose.json',
             HERE.parent/'full-width-search/results/catalog.json']
    paths.extend([OUT/'training-calls.json',OUT/'training-kernels.npz'])
    return {str(p.relative_to(ROOT)): digest(p) for p in paths}


def compress_kernel(spectrum, nfft):
    energy = np.abs(spectrum)**2
    energy /= energy.sum()
    coordinate = np.arange(len(energy))*TARGET/nfft
    low = coordinate.astype(int); fraction = coordinate-low
    high = np.minimum(low+1, TARGET//2)
    deposited = (np.bincount(low, weights=energy*(1-fraction), minlength=TARGET//2+1)
                 + np.bincount(high, weights=energy*fraction, minlength=TARGET//2+1))
    autocorrelation = np.fft.irfft(deposited, TARGET*UPSAMPLE)*(TARGET*UPSAMPLE/2)
    return np.r_[autocorrelation[-EXTENT-2:], autocorrelation[:EXTENT+3]]


def prepare():
    OUT.mkdir(exist_ok=True)
    calls, kernels = [], []
    for seed in TRAIN_SEEDS:
        for sample in range(COUNT):
            for ti, kind in enumerate(TYPES):
                rng = np.random.default_rng(np.random.SeedSequence([seed, sample, ti]))
                spectrum, f, mask, meta, _ = make_call(kind, rng)
                source = unit_direction(rng.uniform(0,360), np.rad2deg(np.arcsin(rng.random())))
                energy = np.abs(spectrum)**2
                meta.update(id=f'{seed}-{sample}-{ti}', seed=seed, sample=sample, source=source.tolist(),
                    frequency_second_moment_hz2=float(np.sum(energy*f**2)/energy.sum()),
                    observation_duration_s=(meta['active_samples']+384)/FS)
                calls.append(meta)
                kernels.append(compress_kernel(spectrum, (len(spectrum)-1)*2))
        print('prepared seed',seed,flush=True)
    assert len(calls)==3000
    save(OUT/'training-calls.json',{'seeds':TRAIN_SEEDS,'per_type_seed':COUNT,'calls':calls,
          'waveform_source_sha256':digest(HERE.parent/'call-localization/simulate.py'),
          'settings':{'frequency_target':TARGET,'upsample':UPSAMPLE,'lag_extent':EXTENT}})
    np.savez_compressed(OUT/'training-kernels.npz', kernels=np.asarray(kernels))
    print('prepared',len(calls),'calls',flush=True)


class FixedLoss:
    def __init__(self, calls=None, kernels=None, snr_db=-10):
        self.calls = calls or json.loads((OUT/'training-calls.json').read_text())['calls']
        self.kernels = np.load(OUT/'training-kernels.npz')['kernels'] if kernels is None else kernels
        self.sources = np.array([c['source'] for c in self.calls])
        self.tangents = np.array([tangent_basis(u) for u in self.sources])
        coefficients=[]
        for c in self.calls:
            kappa=information_scale(c['duration_s'],c['frequency_second_moment_hz2'],snr_db)
            mean_noise_f2=(10500**3-2000**3)/(3*8500)
            eta=c['observation_duration_s']/c['duration_s']*mean_noise_f2/(8*10**(snr_db/10)*c['frequency_second_moment_hz2'])
            coefficients.append((1+eta)/kappa)
        self.coefficients=np.array(coefficients)

    def local(self, vector):
        p=np.asarray(vector).reshape(8,3);q=(p-p.mean(axis=0))/1000
        g=q.T@q;t=self.tangents
        b=np.einsum('nji,jk,nkl->nil',t,g,t)
        eigen=np.linalg.eigvalsh(b)
        if np.any(eigen[:,0]<=eigen[:,1]*1e-12):
            return 1e8,np.zeros(24)
        inv=np.linalg.inv(b)
        values=np.trace(inv,axis1=1,axis2=2)*self.coefficients
        tensor=np.einsum('nji,nik,nkl,nml,n->jm',t,inv,inv,t,self.coefficients)/len(t)
        gradient=-2*q@tensor/1000
        return float(values.mean()),gradient.ravel()

    def _block(self, p, directions, indices, gradient=False):
        u=self.sources[indices]
        v=np.asarray(directions)
        delta=u[:,None,:]-(v[None,:,:] if v.ndim==2 else v)
        pair=p[PA]-p[PB]
        lag=np.einsum('nkd,jd->nkj',delta,pair)*(SCALE/(SPEED*1000))
        if np.max(np.abs(lag))>EXTENT-2:
            raise ValueError('Lag exceeds qualified autocorrelation cache')
        low=np.floor(lag).astype(int);frac=lag-low
        low+=EXTENT+2
        curves=self.kernels[indices]
        row=np.arange(len(indices))[:,None,None]
        p0=curves[row,low-1];p1=curves[row,low];p2=curves[row,low+1];p3=curves[row,low+2]
        a=p2-p0;b=2*p0-5*p1+4*p2-p3;c=3*(p1-p2)+p3-p0
        correlation=p1+.5*frac*(a+frac*(b+frac*c))
        score=1/8+2/64*correlation.sum(axis=-1)
        if not gradient:return score
        derivative=.5*(a+2*frac*b+3*frac**2*c)
        # d(response)/d(p_i): coefficient_i times (u-v), in millimetres.
        coefficient=(derivative@INCIDENCE)*(2/64*SCALE/(SPEED*1000))
        return score,coefficient,delta

    def responses(self, vector, directions, indices=None):
        p=np.asarray(vector).reshape(8,3)
        indices=np.arange(len(self.calls)) if indices is None else np.asarray(indices)
        out=[]
        for first in range(0,len(indices),16):
            ix=indices[first:first+16]
            dirs=directions if np.asarray(directions).ndim==2 else directions[first:first+len(ix)]
            out.append(self._block(p,dirs,ix))
        return np.concatenate(out)

    def ambiguity(self, vector, directions, temperature=.002, gradient=True):
        p=np.asarray(vector).reshape(8,3);n=len(self.calls)
        values=np.empty(n);jac=np.zeros((n,24)) if gradient else None;hard=np.empty(n)
        for first in range(0,n,64):
            ix=np.arange(first,min(first+64,n));v=directions if np.asarray(directions).ndim==2 else directions[ix]
            if gradient:score,coefficient,delta=self._block(p,v,ix,True)
            else:score=self._block(p,v,ix)
            score=np.where(np.einsum('nk,njk->nj',self.sources[ix],np.broadcast_to(v,(len(ix),*v.shape)) if v.ndim==2 else v)
                           <=np.cos(np.deg2rad(20))+1e-12,score,-1e4)
            top=score.max(axis=1);weights=np.exp((score-top[:,None])/temperature)
            values[ix]=top+temperature*np.log(weights.sum(axis=1));hard[ix]=top
            if gradient:
                weights/=weights.sum(axis=1)[:,None]
                jac[ix]=np.einsum('nk,nkj,nkd->njd',weights,coefficient,delta).reshape(len(ix),24)
        tail=np.argsort(values)[-max(1,n//10):]
        stats=np.array([values.mean(),values[tail].mean()])
        gradients=np.stack((jac.mean(axis=0),jac[tail].mean(axis=0))) if gradient else None
        return stats,gradients,hard

    def global_peaks(self, vector, grid=None, top=8):
        grid=hemisphere_grid(5) if grid is None else grid
        p=np.asarray(vector).reshape(8,3);n=len(self.calls)
        maxima=np.empty(n);directions=np.empty((n,top,3))
        for first in range(0,n,16):
            ix=np.arange(first,min(first+16,n));score=self._block(p,grid,ix)
            allowed=self.sources[ix]@grid.T<=np.cos(np.deg2rad(20))+1e-12
            score=np.where(allowed,score,-1e4)
            indices=np.argpartition(score,-top,axis=1)[:,-top:]
            maxima[ix]=score.max(axis=1)
            directions[ix]=grid[indices]
        return maxima,directions


def main():
    prepare()


if __name__=='__main__':main()
