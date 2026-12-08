#!/usr/bin/env python3
"""Guarded local critical routes; persisted PCB is final authority."""
from pathlib import Path
import subprocess,json,os
p=os.environ.get('A4_BOARD','/root/workspace/.calibration-routing-a4/cal-source-a4.kicad_pcb');exe='/root/workspace/kicad-rs-target/debug/pcbr';out=Path('/root/workspace/.calibration-routing-a4');logs=[]
def route(a,b,w=.2,layer='B.Cu'):
 r=subprocess.run([exe,'route','--board',p,'--from',a,'--to',b,'--width',str(w),'--layer',layer,'--no-retry','--timeout','10','--json'],capture_output=True,text=True)
 try:d=json.loads(r.stdout)
 except:d={'error':r.stderr,'raw':r.stdout}
 logs.append(dict(a=a,b=b,width=w,**d));print(a,b,d.get('status'),d.get('completed'),d.get('length_mm'),flush=True)
for a,b,w in [
 ('U3.3','L1.1',.3),('U3.2','L1.2',.3),('U3.4','C4.1',.3),('U3.1','C5.1',.3),('C5.1','C6.1',.5),
 ('U3.8','R16.1',.15),('R16.1','R10.2',.15),('C5.1','R10.1',.15),('C4.1','U3.6',.15),('U3.7','R16.2',.2),
 ('C12.1','U1.3',.3),('C11.1','C12.1',.4),
 ('C22.1','U4.7',.3),('U4.7','U4.8',.3),('C21.1','C22.1',.4),('U4.2','R23.1',.15),('U4.4','R21.2',.15),
 ('U2.2','U2.3',.24),('C2.1','U2.2',.3),('U2.10','U2.11',.24),('C3.1','U2.10',.3),('C1.1','U2.13',.3),
 ('U2.16','R1.1',.15),('U2.12','R2.1',.15),('R6.2','U2.1',.15),
 ('C31.1','U1.12',.15),('C32.1','U1.13',.15),('C10.1','U1.6',.15),
]:route(a,b,w)
(out/'critical-routes.json').write_text(json.dumps(logs,indent=2)+'\n')
