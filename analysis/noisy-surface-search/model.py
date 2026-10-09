"""Smooth mass-distance loss on actual finite-waveform noisy SRP surfaces."""
import ctypes
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time
import numpy as np

HERE=Path(__file__).resolve().parent
ROOT=HERE.parent.parent
OUT=HERE/'results'
CACHE=Path('/root/workspace/noisy-surface-cache')
sys.path.insert(0,str(HERE.parent/'gradient-layout-search'))
from core import save, digest, EXTENT, SCALE, SPEED, TARGET, UPSAMPLE
from corridor import Corridor, physical_screen
import simulate as sim
from artifacts import read, write

TRAIN_SEEDS=(531101,531109)
SCREEN_SEEDS=(641101,641119,641131)
CONFIRM_SEEDS=(751001,751019,751037,751043,751061,751067)
TRAIN_COUNT=10
TRAIN_SNRS=(-18.,-15.,-10.)
NOISE_REPS=2
LIB=None
FLAGS=['-O3','-march=native','-ffp-contract=off','-fPIC','-shared','-std=c99']

def grid(count):
    """Equal-solid-angle Fibonacci midpoint quadrature on the upper hemisphere."""
    j=np.arange(count);z=(j+.5)/count;az=j*np.pi*(3-np.sqrt(5))
    r=np.sqrt(1-z*z)
    return np.ascontiguousarray(np.c_[r*np.cos(az),r*np.sin(az),z])

def library():
    global LIB
    if LIB is None:
        CACHE.mkdir(exist_ok=True)
        source=HERE/'surface_kernel.c'
        key=hashlib.sha256(source.read_bytes()+repr(FLAGS).encode()).hexdigest()[:16]
        path=CACHE/('surface-'+key+'.so')
        if not path.exists():
            temporary=path.with_suffix(f'.{os.getpid()}.pending')
            subprocess.run(['cc',*FLAGS,str(source),'-o',str(temporary),'-lm'],check=True)
            temporary.replace(path)
        LIB=ctypes.CDLL(str(path));ptr=ctypes.POINTER(ctypes.c_double)
        LIB.surface_loss.argtypes=[ctypes.c_int]*4+[ctypes.c_double]*3+[ptr]*8
        LIB.surface_loss.restype=ctypes.c_int
        LIB.surface_scores.argtypes=[ctypes.c_int]*3+[ctypes.c_double]*2+[ptr]*6
        LIB.surface_scores.restype=ctypes.c_int
    return LIB

def pointer(a):return a.ctypes.data_as(ctypes.POINTER(ctypes.c_double))

def realization(seed,sample,ti,rep=0):
    rng=np.random.default_rng(np.random.SeedSequence([seed,sample,ti]))
    spectrum,f,mask,meta,_=sim.make_call(sim.TYPES[ti],rng)
    u=sim.unit_direction(rng.uniform(0,360),np.rad2deg(np.arcsin(rng.random())))
    if rep: rng=np.random.default_rng(np.random.SeedSequence([seed,sample,ti,rep,9781]))
    nfft=(len(spectrum)-1)*2;record=meta['active_samples']+384
    noise=np.fft.rfft(rng.normal(size=(8,record)),nfft)*mask
    noise/=np.sqrt(np.sum(np.fft.irfft(noise,nfft)**2,axis=1)/record)[:,None]
    rms=np.sqrt(np.sum(np.fft.irfft(spectrum,nfft)**2)/meta['active_samples'])
    meta.update(id=f'{seed}-{sample}-{ti}',seed=seed,sample=sample,source=u.tolist(),noise_rep=rep)
    return spectrum,f,noise,rms,meta

def compress(values,nfft,energy):
    coordinate=np.arange(values.shape[-1])*TARGET/nfft
    low=coordinate.astype(int);fraction=coordinate-low;high=np.minimum(low+1,TARGET//2)
    result=[]
    for x in np.atleast_2d(values):
        deposited=(np.bincount(low,weights=(x*(1-fraction)).real,minlength=TARGET//2+1)
             +np.bincount(high,weights=(x*fraction).real,minlength=TARGET//2+1)
             +1j*np.bincount(low,weights=(x*(1-fraction)).imag,minlength=TARGET//2+1)
             +1j*np.bincount(high,weights=(x*fraction).imag,minlength=TARGET//2+1))/energy
        curve=np.fft.irfft(deposited,TARGET*UPSAMPLE)*(TARGET*UPSAMPLE/2)
        result.append(np.r_[curve[-EXTENT-2:],curve[:EXTENT+3]])
    return np.ascontiguousarray(result)

def cache_curves(spectrum,noise):
    a,b=np.triu_indices(8,1)
    values=np.concatenate((np.abs(spectrum)[None,:]**2,
                          spectrum[None,:]*noise.conj(),noise[a]*noise[b].conj()))
    return compress(values,(len(spectrum)-1)*2,np.sum(np.abs(spectrum)**2))

class Surface:
    def __init__(self,curves,sources,amplitudes,calls=None):
        self.curves=np.ascontiguousarray(curves,dtype=np.float64)
        self.sources=np.ascontiguousarray(sources,dtype=np.float64)
        self.amplitudes=np.ascontiguousarray(amplitudes,dtype=np.float64)
        self.calls=calls
        n=len(self.curves)
        if self.curves.shape!=(n,37,2*EXTENT+5) or self.sources.shape!=(n,3) or self.amplitudes.shape!=(n,):
            raise ValueError('Invalid surface population shape')
        if not n or not all(np.isfinite(x).all() for x in (self.curves,self.sources,self.amplitudes)):
            raise ValueError('Empty or nonfinite surface population')
        if np.any(self.amplitudes<0) or not np.allclose(np.linalg.norm(self.sources,axis=1),1,atol=1e-12):
            raise ValueError('Invalid noise amplitude or source directions')

    def subset(self,indices):
        return Surface(self.curves[indices],self.sources[indices],self.amplitudes[indices])

    def evaluate(self,positions,directions,temperature,tail_penalty=0):
        p=np.ascontiguousarray(positions,dtype=np.float64).reshape(8,3)
        v=np.ascontiguousarray(directions,dtype=np.float64)
        if v.ndim!=2 or v.shape[1]!=3 or not len(v) or not np.isfinite(v).all() or not np.isfinite(p).all():
            raise ValueError('Invalid positions or grid')
        if temperature<=0 or not np.isfinite(temperature) or tail_penalty<0 or not np.isfinite(tail_penalty):
            raise ValueError('Invalid temperature or tail penalty')
        if not np.allclose(np.linalg.norm(v,axis=1),1,atol=1e-12):raise ValueError('Grid is not on unit sphere')
        value=np.zeros(1);gradient=np.empty(24);cases=np.empty((len(self.sources),2))
        args=(p,self.sources,v,self.curves,self.amplitudes,value,gradient,cases)
        status=library().surface_loss(len(self.sources),len(v),self.curves.shape[-1],EXTENT,
                 SCALE/(SPEED*1000),temperature,tail_penalty,*map(pointer,args))
        if status:raise ValueError('Native surface domain failure: '+str(status))
        if not np.isfinite(value).all() or not np.isfinite(gradient).all():raise ValueError('Nonfinite surface result')
        return float(value[0]),gradient,cases

    def scores(self,positions,directions,index=0):
        p=np.ascontiguousarray(positions,dtype=np.float64).reshape(8,3)
        v=np.ascontiguousarray(directions,dtype=np.float64).reshape(-1,3)
        scores=np.empty(len(v));jac=np.empty((len(v),24))
        args=(p,self.sources[index],v,self.curves[index],scores,jac)
        status=library().surface_scores(len(v),self.curves.shape[-1],EXTENT,
                 SCALE/(SPEED*1000),float(self.amplitudes[index]),*map(pointer,args))
        if status:raise ValueError('Native score domain failure: '+str(status))
        return scores,jac

def prepare():
    CACHE.mkdir(exist_ok=True);OUT.mkdir(exist_ok=True)
    settings={'seeds':TRAIN_SEEDS,'samples_per_type_seed':TRAIN_COUNT,'noise_repetitions':NOISE_REPS,
              'snr_db':TRAIN_SNRS,'simulator_sha256':digest(Path(sim.__file__)),
              'model_sha256':digest(HERE/'model.py')}
    key=hashlib.sha256(json.dumps(settings,sort_keys=True).encode()).hexdigest()[:16]
    path=CACHE/(key+'.npz');metadata=CACHE/(key+'.json')
    if not path.exists():
        began=time.perf_counter();curves=[];sources=[];amplitudes=[];calls=[]
        for seed in TRAIN_SEEDS:
            for sample in range(TRAIN_COUNT):
                for ti in range(5):
                    for rep in range(NOISE_REPS):
                        s,f,noise,rms,meta=realization(seed,sample,ti,rep)
                        c=cache_curves(s,noise)
                        for snr in TRAIN_SNRS:
                            curves.append(c);sources.append(meta['source']);amplitudes.append(rms*10**(-snr/20))
                            calls.append({**meta,'snr_db':snr})
            print('prepared noisy surfaces seed',seed,'cases',len(calls),flush=True)
        np.savez_compressed(path,curves=np.array(curves),sources=np.array(sources),amplitudes=np.array(amplitudes))
        save(metadata,{'settings':settings,'cases':calls,'elapsed_seconds':time.perf_counter()-began})
    data=np.load(path);record=json.loads(metadata.read_text())
    if not (OUT/'training-calls.json').exists() or json.loads((OUT/'training-calls.json').read_text())!=record:
        save(OUT/'training-calls.json',record)
    return Surface(data['curves'],data['sources'],data['amplitudes'],record['cases'])

def starting_layouts():
    catalog=json.loads((ROOT/'analysis/full-width-search/results/catalog.json').read_text())
    current=next(c for c in catalog['candidates'] if c['id']=='current-split')
    old=json.loads((ROOT/'analysis/gradient-layout-search/results/gradient-global-random-07.json').read_text())
    return [current,old]
