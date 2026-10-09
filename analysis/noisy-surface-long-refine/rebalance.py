"""Schedule remaining fixed candidates on two workers; scientific inputs unchanged."""
from concurrent.futures import ThreadPoolExecutor,as_completed
import importlib.util
import subprocess
import sys
from experiment import HERE,OUT,freeze

def main():
    plan=freeze()
    spec=importlib.util.spec_from_file_location('continuation_pipeline',HERE/'pipeline.py')
    pipeline=importlib.util.module_from_spec(spec);spec.loader.exec_module(pipeline)
    def candidate(index):
        seed=plan['starts'][index]
        if (OUT/'candidates'/(seed['id']+'.json')).exists():return
        path=OUT/(seed['id']+'-rebalanced.log')
        with path.open('a') as log:
            print('START REMAINING CANDIDATE',seed['id'],flush=True)
            subprocess.run([sys.executable,'-u',str(HERE/'refine.py'),'train','--worker',str(index),'--workers','8'],
                cwd=HERE,env=pipeline.ENV,stdout=log,stderr=subprocess.STDOUT,check=True)
        print('FINISHED REMAINING CANDIDATE',seed['id'],flush=True)
    with ThreadPoolExecutor(max_workers=2) as executor:
        futures=[executor.submit(candidate,i) for i,c in enumerate(plan['starts'])
                 if not (OUT/'candidates'/(c['id']+'.json')).exists()]
        for future in as_completed(futures):future.result()
    pipeline.execute('refine.py','collect');print('LONG TRAINING COMPLETE',flush=True)
    pipeline.parallel('refine.py','score')
    pipeline.parallel('evaluate.py');pipeline.execute('evaluate.py','--merge','--workers','2')
    pipeline.execute('report.py');print('LONG REFINEMENT STUDY COMPLETE',flush=True)

if __name__=='__main__':main()
