"""Initial A4 placement; final routed PCB is authoritative, not this seed."""
from pathlib import Path
import sys,json
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'generator'))
from sexpr import *
root=Path(__file__).resolve().parents[1]
b=parse(Path('/root/workspace/.calibration-routing-a4/cal-source-a4.kicad_pcb').read_text())
# Absolute bottom-side angles.180 preserves manufacturer +Y after L/R mirror.
pos={
'U1':(16.5,2.9,180),'J2':(10.45,19.2,90),'J1':(30.8,28.8,270),
'S2':(18.5,18.2,90),'S3':(25.5,18.2,90),'S1':(30.9,40,270),
'U2':(18,27,0),'U3':(20,34,90),'U4':(12,40,270),'U6':(23,43.5,180),
'L1':(20,36.8,0),'C4':(17.5,32.8,90),'C5':(24.3,36.7,0),'C6':(24.3,39.5,0),'R10':(21.2,30,0),'R16':(21.2,31.7,180),
'C1':(17.8,29.7,180),'C2':(13,26.5,180),'C3':(22.3,23.8,0),'C9':(19.5,46,0),
'R1':(13,29,180),'R2':(14.2,24.575,180),'R4':(6,26.5,0),'R5':(6,28.3,180),'R6':(10,29.5,0),'J3':(4.5,31,0),
'R3':(13,31,0),'R7':(30,19.3,0),'D2':(30.1,21.05,180),
'C11':(25.8,5.3,0),'C12':(25.8,3.1,0),'C13':(25.8,10.5,0),
'R11':(29.5,3.1,0),'R12':(29.5,5.3,180),'R13':(4,4,0),'R14':(4,6,0),'R15':(4,8,0),
'R37':(7.5,8,0),'R38':(7.5,9.8,0),
'D1':(23.5,27.3,180),'R31':(30,15.8,0),'R32':(30,17.6,0),
'R33':(17.6,12.9,90),'R35':(19.5,12.9,90),'C31':(21.3,12.9,270),'R34':(26.6,12.9,90),'R36':(24.8,12.9,90),'C32':(23,12.9,270),
'R17':(29.5,10.8,180),'R18':(27.6,7.9,90),'C10':(25.8,7.9,90),
'R8':(26.5,44,90),'R9':(28.8,45.4,0),
'R21':(9,36,0),'R22':(3,38,90),'R23':(11.75,36.4,90),
'U7':(6,39,0),'C23':(8.9,40.5,270),'R24':(13.9,36.3,90),'C21':(16,43.5,0),'C22':(15.6,40.8,0),'LS1':(16.5,34,180),
}
# Probes are copper only on front; kept above independent cup cap for access.
rows=[['TP1','TP5','TP2','TP9','TP3','TP14','TP4','TP17','TP6','TP7','TP8','TP13','TP16','TP32'],['TP10','TP11','TP12','TP20','TP24','TP21','TP22','TP23','TP25','TP28','TP26','TP27','TP30','TP31']]
for j,row in enumerate(rows):
 for i,r in enumerate(row):pos[r]=(2.2+2.2*i,15.8+2.2*j,0)
pos.update({'TP30':(9,12.8,0),'TP31':(6.8,12.8,0),'TP32':(4.6,12.8,0),'TP25':(13,44.8,0),'TP26':(10.8,44.8,0),'TP28':(15.2,44.8,0)})
refs={str(next(p[2]for p in children(f,'property')if p[1]=='Reference'))for f in children(b,'footprint')}
assert refs==set(pos),(refs-set(pos),set(pos)-refs)
plan=[dict(ref=r,x=x,y=y,rot=a,side='top'if r.startswith('TP')else'bottom')for r,(x,y,a)in pos.items()]
(root/'layout/placement.json').write_text(json.dumps(plan,indent=2)+'\n')
print(len(plan))
