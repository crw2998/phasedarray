"""Compact status from atomic checkpoints; safe while workers are running."""
import json
from pathlib import Path

HERE=Path(__file__).resolve().parent
OUT=HERE/'results'

def main():
    targets={'broad':60,'refine':8,'fine':4,'hyper':8,'hyper_fine':2}
    for phase,count in targets.items():
        done=[p for p in (OUT/phase).glob('*.json') if not p.stem.endswith('-checkpoint')]
        scored=list((OUT/(phase+'-scores')).glob('*.json'))
        checkpoints=list((OUT/phase).glob('*-checkpoint.json'))
        print(f'{phase}: optimized {len(done)}/{count}, scored {len(scored)}/{count}')
        for p in sorted(checkpoints):
            value=json.loads(p.read_text());trace=value.get('trace',[])
            if trace:
                last=trace[-1];print(f'  {p.stem}: stage {last["stage"]}, iter {last["iteration"]}, objective {last["objective"]:.6f}')
    print('Training complete:',(OUT/'training-done.json').exists())
    if (OUT/'selection.json').exists():print('Frozen finalists:',json.loads((OUT/'selection.json').read_text())['finalists'])

if __name__=='__main__':main()
