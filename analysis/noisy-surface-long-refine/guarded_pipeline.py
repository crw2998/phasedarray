"""Two-worker guarded continuation followed by the unchanged blinded evaluation."""
from concurrent.futures import ThreadPoolExecutor,as_completed
import importlib.util
import subprocess
import sys
from guarded import HERE,OUT,GOUT,freeze_guard

def main():
    plan=freeze_guard()
    spec=importlib.util.spec_from_file_location('continuation_pipeline',HERE/'pipeline.py')
    pipeline=importlib.util.module_from_spec(spec);spec.loader.exec_module(pipeline)
    def train(index):
        seed=plan['starting_poses'][index]
        if (GOUT/'candidates'/(seed['id']+'.json')).exists():return
        with (OUT/(seed['id']+'-guarded.log')).open('a') as log:
            print('START GUARDED',seed['id'],flush=True)
            subprocess.run([sys.executable,'-u',str(HERE/'guarded.py'),'train','--index',str(index)],
                cwd=HERE,env=pipeline.ENV,stdout=log,stderr=subprocess.STDOUT,check=True)
        print('FINISHED GUARDED',seed['id'],flush=True)
    with ThreadPoolExecutor(max_workers=2) as executor:
        futures=[executor.submit(train,i) for i in range(8)]
        for future in as_completed(futures):future.result()
    pipeline.execute('guarded.py','collect');print('GUARDED TRAINING COMPLETE',flush=True)
    pipeline.parallel('guarded.py','score')
    pipeline.parallel('guarded.py','evaluate');pipeline.execute('guarded.py','evaluate','--merge','--workers','2')
    pipeline.execute('report.py');print('GUARDED REFINEMENT STUDY COMPLETE',flush=True)

if __name__=='__main__':main()
