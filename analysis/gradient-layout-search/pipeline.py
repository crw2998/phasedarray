"""Continue selection and holdout after all optimizer checkpoints are complete."""
import json
import subprocess
import sys
import time
from core import HERE, OUT, save


def main():
    while True:
        path=OUT/'optimization.json'
        if path.exists():
            data=json.loads(path.read_text())
            if len(data['completed_starts'])==len(data['plan']['starting_layouts']):break
        time.sleep(10)
    def execute(script,args):
        print('starting',script,args,flush=True)
        completed=subprocess.run([sys.executable,str(HERE/script),*args])
        if completed.returncode:
            save(OUT/'pipeline-status.json',{'stage':'failed','script':script,'arguments':args,'returncode':completed.returncode})
            raise SystemExit(completed.returncode)
        save(OUT/'pipeline-status.json',{'stage':'completed','script':script,'arguments':args})
    save(OUT/'pipeline-status.json',{'stage':'dense_ambiguity_audit'})
    execute('dense_ambiguity.py',[])
    for stage in ['screen','final']:
        save(OUT/'pipeline-status.json',{'stage':stage+'_noise_capture'})
        workers=[]
        for part in range(2):
            log=(OUT/(stage+f'-part{part}.log')).open('a')
            worker=subprocess.Popen([sys.executable,str(HERE/'capture.py'),stage,'--part',str(part),'--parts','2'],stdout=log,stderr=subprocess.STDOUT)
            workers.append(worker);log.close()
        statuses=[w.wait() for w in workers]
        if any(statuses):
            save(OUT/'pipeline-status.json',{'stage':'failed','capture_stage':stage,'returncodes':statuses})
            raise SystemExit(1)
        execute('capture.py',[stage,'--merge','--parts','2'])
        if stage=='screen':execute('select.py',[])
    save(OUT/'pipeline-status.json',{'stage':'holdout_complete'})
    execute('audit_capture.py',[])
    execute('analyze.py',[])
    execute('export.py',[])
    execute('plots.py',[])
    execute('validate.py',[])
    save(OUT/'pipeline-status.json',{'stage':'analysis_complete'})


if __name__=='__main__':main()
