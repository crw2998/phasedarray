"""Two-worker continuation, full-population quadrature check and new-call capture."""
import argparse
import os
import subprocess
import sys
import time
from experiment import HERE,OUT,freeze

ENV={**os.environ,'OPENBLAS_NUM_THREADS':'1','PYTHONDONTWRITEBYTECODE':'1','PYTHONPATH':'/tmp/gradient-scipy'}

def execute(script,*args):
    subprocess.run([sys.executable,'-u',str(HERE/script),*args],cwd=HERE,env=ENV,check=True)

def parallel(script,*args):
    processes=[];handles=[];paths=[]
    for worker in range(2):
        path=OUT/(script.removesuffix('.py')+'-'+('-'.join(args) or 'run')+f'-worker{worker}.log')
        handle=path.open('a');handles.append(handle);paths.append(path)
        processes.append(subprocess.Popen([sys.executable,'-u',str(HERE/script),*args,'--worker',str(worker),'--workers','2'],
            cwd=HERE,env=ENV,stdout=handle,stderr=subprocess.STDOUT))
    previous=['','']
    try:
        while any(p.poll() is None for p in processes):
            time.sleep(10)
            for i,path in enumerate(paths):
                lines=path.read_text().splitlines();last=lines[-1] if lines else ''
                if last!=previous[i]:print(last,flush=True);previous[i]=last
            if any(p.poll() not in (None,0) for p in processes):
                raise RuntimeError('Worker failed: '+str(paths))
        assert all(p.returncode==0 for p in processes)
    finally:
        for p in processes:
            if p.poll() is None:p.terminate()
        for h in handles:h.close()

def main():
    p=argparse.ArgumentParser();p.add_argument('stage',choices=['train','evaluate','all']);a=p.parse_args();freeze()
    if a.stage in ['train','all']:
        parallel('refine.py','train');execute('refine.py','collect')
        print('LONG TRAINING COMPLETE',flush=True)
        parallel('refine.py','score')
    if a.stage in ['evaluate','all']:
        parallel('evaluate.py');execute('evaluate.py','--merge','--workers','2')
        execute('report.py');print('LONG REFINEMENT STUDY COMPLETE',flush=True)

if __name__=='__main__':main()
