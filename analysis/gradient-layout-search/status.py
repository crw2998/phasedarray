"""Small dependency-free progress report for the resumable experiment."""
import json
import re
from pathlib import Path

out=Path(__file__).resolve().parent/'results'
data=json.loads((out/'optimization.json').read_text())
completed=data['completed_starts']
report={'phase':'optimization','starts_complete':len(completed),'starts_target':60,
        'global_random_complete':sum(r['start_id'].startswith('global-random-') for r in completed),
        'coarse_admissible':sum(r['global_ambiguity_feasible'] for r in completed)}
if (out/'pipeline-status.json').exists():report['phase']=json.loads((out/'pipeline-status.json').read_text())['stage']
if (out/'dense-ambiguity.json').exists():
    d=json.loads((out/'dense-ambiguity.json').read_text())
    report['dense_complete']=len(d['geometries']);report['dense_admissible']=sum(r['admissible'] for r in d['geometries'])
for stage in ['screen','final']:
    for part in range(2):
        path=out/(stage+f'-part{part}.log')
        if path.exists():
            matches=re.findall(r'calls (\d+) (?:rows|estimates) (\d+)',path.read_text())
            if matches:report[stage+f'_part{part}_calls']=int(matches[-1][0])
if (out/'assessment.json').exists():
    d=json.loads((out/'assessment.json').read_text());report['recommend_primary']=d['recommend_primary']
print(json.dumps(report,separators=(',',':')))
