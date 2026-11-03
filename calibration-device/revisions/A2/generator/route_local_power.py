#!/usr/bin/env python3
"""Explicit local converter connections; each mutation is clearance-guarded."""
from pathlib import Path
import json,subprocess,sys
root=Path(__file__).resolve().parents[1];exe='/root/workspace/kicad-rs-target/debug/pcbr';board=root/'hardware/cal-source-a2.kicad_pcb';reports=[]
for net,x,y in [('GND',26.7,12),('GND',24,10.8),('GND',32.1,9.8),('VDD',31.7,12.7),('+BATT',25.8,12)]:
 args=[exe,'via','--board',str(board),'--at',f'{x},{y}','--net',net,'--via-size','.6','--via-drill','.3','--json'];p=subprocess.run(args,text=True,capture_output=True);reports.append(dict(command=args,stdout=p.stdout,stderr=p.stderr));assert p.returncode==0,p.stdout+p.stderr
paths=[
('Net-(U3-LX1)',.25,'28.3,10.65;28.3,9.8;26.815,8.315;26.815,7.5'),
('Net-(U3-LX2)',.25,'29.3,10.65;29.3,10.1;29.185,9.985;29.185,7.5'),
('+BATT',.25,'27.8,10.65;27.3,10.65;27.15,10.8;26.475,10.8'),
('+BATT',.15,'26.475,10.8;26.475,11;25.8,11.675;25.8,12;26.05,12.25;26.05,12.6;26.4,12.95;27.8,12.95;28.3,12.95'),
('VDD',.25,'29.8,10.65;30.3,10.65;31.1,11.45;31.1,11.575'),
('GND',.25,'28.8,11.8;27.4,11.8;27.2,12;26.7,12'),
('GND',.20,'28.8,11.8;28.8,10.65'),
('GND',.25,'24.925,10.8;24,10.8'),
('GND',.25,'31.1,10.025;31.875,10.025;32.1,9.8'),
('VDD',.25,'31.1,11.575;31.1,12.1;31.7,12.7'),
]
for net,w,pts in paths:
 args=[sys.executable,str(root/'generator/manual_copper.py'),net,'F.Cu',str(w),pts];p=subprocess.run(args,text=True,capture_output=True);reports.append(dict(net=net,points=pts,stdout=p.stdout,stderr=p.stderr));(root/'review/local-power-routing.json').write_text(json.dumps(reports,indent=2)+'\n');assert p.returncode==0,p.stdout+p.stderr;print('Connected',net,flush=True)
