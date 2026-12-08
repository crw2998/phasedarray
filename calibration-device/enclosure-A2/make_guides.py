"""Generate the test-pad access table from the bound electronics interface."""
from pathlib import Path
import csv,json
R=Path(__file__).resolve().parent;c=json.loads((R/'interface.json').read_text())
with (R/'output/probe-access.csv').open('w') as f:
 w=csv.writer(f);w.writerow(['reference','net','x_mm','y_mm','access'])
 for p in sorted(c['probes'],key=lambda p:int(p['ref'][2:])):w.writerow([p['ref'],p['net'],*p['xy'],'Remove cover; probe front PCB face'])
print('Wrote',len(c['probes']),'probe positions')
