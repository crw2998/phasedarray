"""Resume the two-process capture and reporting pipeline after refinement."""
import os
from pathlib import Path
import subprocess
import sys
import time

HERE=Path(__file__).resolve().parent
OUT=HERE/'results'
ENV={**os.environ,'PYTHONDONTWRITEBYTECODE':'1','OPENBLAS_NUM_THREADS':'1',
     'PYTHONPATH':'/tmp/gradient-scipy'}

def execute(script,*args,environment=None):
    subprocess.run([sys.executable,'-u',str(HERE/script),*args],cwd=HERE,
                   env=ENV if environment is None else environment,check=True)

def captures(stage):
    processes=[];handles=[];paths=[]
    for worker in range(2):
        path=OUT/(stage+f'-worker{worker}.log');handle=path.open('a')
        paths.append(path);handles.append(handle)
        processes.append(subprocess.Popen([sys.executable,'-u',str(HERE/'evaluate.py'),stage,
                   '--worker',str(worker),'--workers','2'],cwd=HERE,env=ENV,stdout=handle,stderr=subprocess.STDOUT))
    previous=['','']
    try:
        while any(p.poll() is None for p in processes):
            time.sleep(10)
            for i,path in enumerate(paths):
                lines=path.read_text().splitlines()
                line=lines[-1] if lines else ''
                if line!=previous[i]:print(line,flush=True);previous[i]=line
        for p in processes:
            if p.returncode:raise RuntimeError(f'{stage} capture process failed: {p.returncode}; inspect worker logs')
    finally:
        for handle in handles:handle.close()
    execute('evaluate.py',stage,'--workers','2','--merge')

def main():
    names=[f'surface-{si}-t{t:g}-tail{tail:g}.json' for si in range(2) for t in [.01,.03,.10] for tail in [0.,1.]]
    while any(not (OUT/name).exists() for name in names):
        print('waiting for optimized layouts',sum((OUT/name).exists() for name in names),'/12',flush=True)
        time.sleep(30)
    execute('normalize_records.py')
    captures('screen');execute('evaluate.py','select')
    captures('confirm')
    execute('numerics.py','quadrature')
    execute('numerics.py','screen')
    execute('numerics.py','confirm')
    execute('assess.py')
    plotenv={**ENV,'PYTHONPATH':'/tmp/gradient-scipy:/tmp/wide-plot-deps',
             'MPLCONFIGDIR':'/root/workspace/noisy-surface-cache/matplotlib-config'}
    execute('figures.py',environment=plotenv)
    print('pilot simulations, audits, assessment and figures complete',flush=True)

if __name__=='__main__':main()
