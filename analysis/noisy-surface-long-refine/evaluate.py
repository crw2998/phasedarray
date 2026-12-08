"""Use the unchanged qualified hard-peak capture implementation on new calls."""
import argparse
from experiment import OUT,CONFIRM_SEEDS,layouts,freeze
import capture

def main():
    p=argparse.ArgumentParser();p.add_argument('--worker',type=int,default=0)
    p.add_argument('--workers',type=int,default=2);p.add_argument('--merge',action='store_true');a=p.parse_args()
    freeze();capture.OUT=OUT;capture.CONFIRM_SEEDS=CONFIRM_SEEDS
    capture.layouts=lambda stage:layouts()
    if a.merge:capture.merge('confirm',a.workers)
    else:capture.run('confirm',a.worker,a.workers)

if __name__=='__main__':main()
