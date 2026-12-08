"""Run the frozen phase schedule with a qualified memoization-only trainer."""
import pipeline

original_execute=pipeline.execute
original_parallel=pipeline.parallel

def execute(script,*args):return original_execute('train_fast.py' if script=='train.py' else script,*args)
def parallel(script,*args):return original_parallel('train_fast.py' if script=='train.py' else script,*args)

if __name__=='__main__':
    pipeline.execute=execute;pipeline.parallel=parallel;pipeline.main()
