"""Checked streaming implementation of the NumPy dense audit; same arithmetic."""
import ctypes
import fcntl
import hashlib
import os
from pathlib import Path
import subprocess
import tempfile
import numpy as np
from core import HERE, EXTENT, SCALE, SPEED

LIBRARY=None
FLAGS=['-O3','-march=native','-ffp-contract=off','-fPIC','-shared','-std=c99']


def library():
    global LIBRARY
    if LIBRARY is not None:return LIBRARY
    source=HERE/'dense_kernel.c'
    key=hashlib.sha256(source.read_bytes()+repr(FLAGS).encode()).hexdigest()[:16]
    path=Path(tempfile.gettempdir())/('gradient-dense-'+key+'.so')
    with path.with_suffix('.lock').open('w') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        if not path.exists():
            temporary=path.with_suffix(f'.{os.getpid()}.pending')
            subprocess.run(['cc',*FLAGS,str(source),'-o',str(temporary),'-lm'],check=True)
            temporary.replace(path)
    LIBRARY=ctypes.CDLL(str(path))
    double_pointer=ctypes.POINTER(ctypes.c_double)
    LIBRARY.maximum_responses.argtypes=[ctypes.c_int]*5+[ctypes.c_double]*2+[double_pointer]*5
    LIBRARY.maximum_responses.restype=ctypes.c_int
    return LIBRARY


def maxima(loss,positions,directions):
    p=np.ascontiguousarray(positions,dtype=np.float64).reshape(8,3)
    u=np.ascontiguousarray(loss.sources,dtype=np.float64)
    v=np.ascontiguousarray(directions,dtype=np.float64)
    curves=np.ascontiguousarray(loss.kernels,dtype=np.float64)
    n=len(u);per_call=int(v.ndim==3)
    if v.ndim not in [2,3] or v.shape[-1]!=3 or per_call and len(v)!=n:raise ValueError('Invalid direction array')
    if u.shape!=(n,3) or curves.shape!=(n,2*EXTENT+5):raise ValueError('Invalid autocorrelation cache shape')
    if not all(np.all(np.isfinite(a)) for a in [p,u,v,curves]):raise ValueError('Nonfinite native audit input')
    k=v.shape[-2]
    if not n or not k:raise ValueError('Empty native audit input')
    output=np.empty(n,dtype=np.float64)
    pointer=lambda a:a.ctypes.data_as(ctypes.POINTER(ctypes.c_double))
    status=library().maximum_responses(n,k,per_call,curves.shape[1],EXTENT,SCALE/(SPEED*1000),
             np.cos(np.deg2rad(20))+1e-12,pointer(p),pointer(u),pointer(v),pointer(curves),pointer(output))
    if status:raise ValueError('Native cache-lag domain check failed: '+str(status))
    return output
