"""Losslessly factor repeated direction data across the sixty-start archives."""
import hashlib
import json
from pathlib import Path
import time
import numpy as np
from core import OUT, save
from loss import hemisphere_grid

SHARED=OUT/'shared-constraint-directions.npz'


def atomic_npz(path,**arrays):
    tmp=path.with_suffix('.pending')
    with tmp.open('wb') as f:np.savez_compressed(f,**arrays)
    tmp.replace(path)


def factor(path):
    old=np.load(path)
    if 'active_directions' not in old:return None
    active=old['active_directions'];hard=old['hard_ambiguity'];old.close()
    if not SHARED.exists():
        atomic_npz(SHARED,reference=active[:,:8],cone=active[:,16:24],random=active[:,24:32],grid=hemisphere_grid(5))
    shared=np.load(SHARED)
    for name,a in [('reference',active[:,:8]),('cone',active[:,16:24]),('random',active[:,24:32])]:
        if not np.array_equal(a,shared[name]):raise ValueError('Common directions differ: '+name)
    variable=np.concatenate((active[:,8:16],active[:,32:]),axis=1)
    elevation=np.rint(np.rad2deg(np.arcsin(np.clip(variable[:,:,2],-1,1)))/5).astype(int)
    azimuth=np.rint(np.rad2deg(np.arctan2(variable[:,:,1],variable[:,:,0]))/5).astype(int)%72
    indices=elevation*72+azimuth;indices[elevation==18]=1296
    if not np.array_equal(shared['grid'][indices],variable):raise ValueError('Variable direction is not on the fixed grid')
    raw_hash=hashlib.sha256(active.tobytes()).hexdigest()
    before=path.stat().st_size
    atomic_npz(path,grid_indices=indices.astype(np.uint16),hard_ambiguity=hard,
               format=np.array('factored-fixed-grid-v1'),active_array_sha256=np.array(raw_hash))
    restored,_=load(path)
    if not np.array_equal(restored,active):raise ValueError('Lossless factorization failed')
    return {'file':path.name,'original_bytes':before,'factored_bytes':path.stat().st_size,'active_array_sha256':raw_hash}


def load(path):
    data=np.load(path)
    if 'active_directions' in data:return data['active_directions'],data['hard_ambiguity']
    shared=np.load(SHARED);variable=shared['grid'][data['grid_indices']]
    active=np.concatenate((shared['reference'],variable[:,:8],shared['cone'],shared['random'],variable[:,8:]),axis=1)
    if hashlib.sha256(active.tobytes()).hexdigest()!=str(data['active_array_sha256']):raise ValueError('Corrupt reconstructed directions')
    return active,data['hard_ambiguity']


def main():
    log=[];done=set()
    if (OUT/'constraint-archive.json').exists():log=json.loads((OUT/'constraint-archive.json').read_text())['files'];done={r['file'] for r in log}
    while True:
        path=OUT/'optimization.json'
        if path.exists():
            report=json.loads(path.read_text())
            for record in report['completed_starts']:
                archive=OUT/(record['id']+'-constraints.npz')
                if archive.name in done:continue
                result=factor(archive)
                if result is not None:log.append(result);done.add(archive.name)
                save(OUT/'constraint-archive.json',{'method':'Repeated common directions stored once; all other directions represented by exact fixed-grid indices.',
                     'lossless':True,'files':log})
                print('factored',archive.name,flush=True)
            if len(report['completed_starts'])==60:break
        time.sleep(10)


if __name__=='__main__':main()
