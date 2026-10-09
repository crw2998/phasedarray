"""Factored, streaming finite-waveform noisy-surface population."""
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
CACHE=Path('/root/workspace/noisy-multistart-cache')
sys.path.insert(0,str(HERE.parent/'noisy-surface-search'))
import model as pilot_model
from model import realization,cache_curves,grid,sim,save,digest,EXTENT,SCALE,SPEED,Corridor,physical_screen
sys.path.insert(0,str(HERE))
SNRS=(-15.,-18.,-10.)
TRAIN_SEEDS=(861101,861109,861127,861143,861157,861163)
COUNT=100
REPS=2
LIB=None
FLAGS=['-O3','-march=native','-ffp-contract=off','-fPIC','-shared','-std=c99']

def pointer(a,kind=ctypes.c_double):return a.ctypes.data_as(ctypes.POINTER(kind))

def library():
    global LIB
    if LIB is None:
        CACHE.mkdir(exist_ok=True)
        key=hashlib.sha256((HERE/'kernel.c').read_bytes()+repr(FLAGS).encode()).hexdigest()[:16]
        path=CACHE/('kernel-'+key+'.so')
        if not path.exists():
            temp=path.with_suffix(f'.{os.getpid()}.pending')
            subprocess.run(['cc',*FLAGS,str(HERE/'kernel.c'),'-o',str(temp),'-lm'],check=True)
            temp.replace(path)
        LIB=ctypes.CDLL(str(path));d=ctypes.POINTER(ctypes.c_double);f=ctypes.POINTER(ctypes.c_float)
        LIB.mass_loss.argtypes=[ctypes.c_int]*5+[ctypes.c_double]*3+[d]*3+[f]+[d]*5
        LIB.mass_loss.restype=ctypes.c_int
    return LIB

class Population:
    def __init__(self,curves,sources,amplitudes,cases=None,indices=None):
        self.curves=curves
        self.sources=np.ascontiguousarray(sources,dtype=np.float64)
        self.amplitudes=np.ascontiguousarray(amplitudes,dtype=np.float64)
        self.cases=cases
        self.indices=np.arange(len(sources)) if indices is None else np.asarray(indices,dtype=int)
        if curves.shape!=(len(sources),37,2*EXTENT+5) or self.sources.shape!=(len(sources),3):
            raise ValueError('Invalid factored population shapes')
        if curves.dtype!=np.float32 or not len(self.indices) or len(set(self.indices))!=len(self.indices):
            raise ValueError('Invalid curve storage or subset')
        if not np.isfinite(self.sources).all() or not np.isfinite(self.amplitudes).all():
            raise ValueError('Nonfinite sources or amplitudes')
        if np.any(self.amplitudes<0) or not np.allclose(np.linalg.norm(self.sources,axis=1),1,atol=1e-12):
            raise ValueError('Invalid source directions or amplitudes')
        if self.indices.min()<0 or self.indices.max()>=len(sources):raise ValueError('Invalid subset indices')

    def subset(self,indices):
        return Population(self.curves,self.sources,self.amplitudes,self.cases,self.indices[np.asarray(indices)])

    def evaluate(self,positions,directions,temperature=.03,tail_penalty=1.,batch_size=50):
        p=np.ascontiguousarray(positions,dtype=np.float64).reshape(8,3)
        v=np.ascontiguousarray(directions,dtype=np.float64)
        if v.ndim!=2 or v.shape[1]!=3 or not len(v) or not np.isfinite(v).all() or not np.isfinite(p).all():
            raise ValueError('Invalid positions or grid')
        if temperature<=0 or not np.isfinite(temperature) or tail_penalty<0 or not np.isfinite(tail_penalty):
            raise ValueError('Invalid temperature or tail penalty')
        if not np.allclose(np.linalg.norm(v,axis=1),1,atol=1e-12):raise ValueError('Invalid quadrature directions')
        if batch_size<=0:raise ValueError('Invalid streaming batch size')
        factors=np.ascontiguousarray(10**(-np.array(SNRS)/20))
        loss=np.zeros(3);gradient=np.zeros((3,24));cases=np.empty((len(self.indices),3,2))
        for start in range(0,len(self.indices),batch_size):
            index=self.indices[start:start+batch_size]
            # Selecting only this small batch keeps the full 1.43 GB cache out
            # of Python heap and shares file-backed pages between workers.
            c=np.ascontiguousarray(self.curves[index],dtype=np.float32)
            u=np.ascontiguousarray(self.sources[index]);a=np.ascontiguousarray(self.amplitudes[index])
            if not np.isfinite(c).all():raise ValueError('Nonfinite curve cache')
            l=np.zeros(3);g=np.zeros((3,24));part=np.empty((len(index),3,2))
            status=library().mass_loss(len(index),len(v),3,c.shape[-1],EXTENT,
                 SCALE/(SPEED*1000),temperature,tail_penalty,
                 pointer(p),pointer(u),pointer(v),pointer(c,ctypes.c_float),pointer(a),pointer(factors),
                 pointer(l),pointer(g),pointer(part))
            if status:raise ValueError('Native surface domain failure '+str(status))
            loss+=l*len(index)/len(self.indices);gradient+=g*len(index)/len(self.indices)
            cases[start:start+len(index)]=part
        if not np.isfinite(loss).all() or not np.isfinite(gradient).all():raise ValueError('Nonfinite objective')
        return loss,gradient,cases

def prepare():
    OUT.mkdir(exist_ok=True);CACHE.mkdir(exist_ok=True)
    settings={'seeds':TRAIN_SEEDS,'count_per_type_seed':COUNT,'noise_reps':REPS,'snr_db':SNRS,
              'model_sha256':digest(Path(pilot_model.__file__)),'simulator_sha256':digest(Path(sim.__file__)),
              'storage':'float32 factored SS/SN/NN; double arithmetic; streamed batches'}
    key=hashlib.sha256(json.dumps(settings,sort_keys=True).encode()).hexdigest()[:16]
    cache=CACHE/(key+'.npy');metadata=CACHE/(key+'.json')
    total=len(TRAIN_SEEDS)*COUNT*5*REPS
    if metadata.exists():
        record=json.loads(metadata.read_text());assert record['settings']==json.loads(json.dumps(settings))
        cases=record['cases']
    else:cases=[]
    if len(cases)==total and cache.exists() and (OUT/'training-calls.json').exists():
        curves=np.load(cache,mmap_mode='r')
        return Population(curves,[c['source'] for c in cases],[c['noise_rms_scale'] for c in cases],cases)
    if cache.exists():curves=np.lib.format.open_memmap(cache,mode='r+')
    else:curves=np.lib.format.open_memmap(cache,mode='w+',dtype=np.float32,shape=(total,37,2*EXTENT+5))
    assert curves.shape==(total,37,2*EXTENT+5) and curves.dtype==np.float32
    began=time.perf_counter();index=0
    for seed in TRAIN_SEEDS:
        for sample in range(COUNT):
            for ti in range(5):
                for rep in range(REPS):
                    if index>=len(cases):
                        s,f,n,rms,meta=realization(seed,sample,ti,rep)
                        curves[index]=cache_curves(s,n)
                        cases.append({**meta,'noise_rms_scale':float(rms)})
                    index+=1
                if index%200==0:
                    curves.flush();save(metadata,{'settings':settings,'cases':cases})
                    print('prepared',index,'/',total,'noise realizations',flush=True)
    curves.flush();save(metadata,{'settings':settings,'cases':cases})
    save(OUT/'training-calls.json',{'settings':settings,'unique_calls':total//REPS,'cases':cases})
    del curves
    curves=np.load(cache,mmap_mode='r')
    print('training cache ready',total//REPS,'calls',total,'noise draws; bytes',curves.nbytes,flush=True)
    return Population(curves,[c['source'] for c in cases],[c['noise_rms_scale'] for c in cases],cases)

if __name__=='__main__':prepare()
