"""Two-worker resumable training; keeps every completed phase checkpoint."""
import argparse
import os
from pathlib import Path
import subprocess
import sys
import time
from population import HERE,OUT,save,digest

ENV={**os.environ,'PYTHONDONTWRITEBYTECODE':'1','OPENBLAS_NUM_THREADS':'1','PYTHONPATH':'/tmp/gradient-scipy'}

def execute(script,*args):
    subprocess.run([sys.executable,'-u',str(HERE/script),*args],cwd=HERE,env=ENV,check=True)

def parallel(script,*args):
    handles=[];processes=[];paths=[]
    for worker in range(2):
        path=OUT/('-'.join(args)+f'-worker{worker}.log');handle=path.open('a');handles.append(handle);paths.append(path)
        processes.append(subprocess.Popen([sys.executable,'-u',str(HERE/script),*args,
            '--worker',str(worker),'--workers','2'],cwd=HERE,env=ENV,stdout=handle,stderr=subprocess.STDOUT))
    previous=['','']
    try:
        while any(p.poll() is None for p in processes):
            time.sleep(10)
            for i,path in enumerate(paths):
                lines=path.read_text().splitlines();line=lines[-1] if lines else ''
                if line!=previous[i]:print(line,flush=True);previous[i]=line
            if any(p.poll() not in (None,0) for p in processes):
                for p in processes:
                    if p.poll() is None:p.terminate()
                raise RuntimeError('Worker failed; inspect '+str(paths))
        for p in processes:
            if p.returncode:raise RuntimeError('Worker failed '+str(p.returncode))
    finally:
        for h in handles:h.close()

def train():
    execute('population.py')
    for phase in ['broad','refine','fine','hyper','hyper_fine']:
        print('START',phase,flush=True);parallel('train.py','optimize',phase)
        parallel('train.py','score',phase)
        if phase!='hyper_fine':execute('train.py','select',phase)
        save(OUT/(phase+'-done.json'),{'phase':phase,'completed_utc':time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime()),
             'plan_sha256':digest(OUT/'plan.json')})
        print('DONE',phase,flush=True)
    save(OUT/'training-done.json',{'completed_utc':time.strftime('%Y-%m-%dT%H:%M:%SZ',time.gmtime()),
         'starts':60,'global_random_starts':30,'full_training_unique_calls':3000,'noise_repetitions':2,
         'snr_db':[-15.,-18.,-10.],'plan_sha256':digest(OUT/'plan.json'),
         'interpretation':'Training complete. New-call hard-peak evaluation is still needed; these are fitted smooth losses.'})
    print('TRAINING COMPLETE',flush=True)

def main():
    parser=argparse.ArgumentParser();parser.add_argument('stage',choices=['train','capture']);a=parser.parse_args()
    if a.stage=='train':train()
    else:
        parallel('capture.py','screen');execute('capture.py','screen','--merge','--workers','2')
        execute('capture.py','select')
        parallel('capture.py','confirm');execute('capture.py','confirm','--merge','--workers','2')
        execute('report.py')

if __name__=='__main__':main()
