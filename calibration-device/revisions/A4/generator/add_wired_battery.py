#!/usr/bin/env python3
"""One-time A4 wired-pack addition; retain every copied schematic identity."""
from pathlib import Path
import copy,json,uuid
from sexpr import A,parse,dump,child,children
ROOT=Path(__file__).resolve().parents[1];HW=ROOT/'hardware'
def fresh():return str(uuid.uuid4())
def ids(n):
 if not isinstance(n,list):return set()
 return ({str(n[1])} if n and n[0]=='uuid' else set()).union(*(ids(v) for v in n if isinstance(v,list)))
def props(n):return {str(v[1]):v for v in children(n,'property')}
def setprop(n,k,v):
 p=props(n)
 if k in p:out=p[k]
 else:out=copy.deepcopy(p.get('MPN',p['Footprint']));out[1]=k;n.append(out)
 out[2]=v

def wire(d,p,q):d.append([A('wire'),[A('pts'),[A('xy'),A(str(p[0])),A(str(p[1]))],[A('xy'),A(str(q[0])),A(str(q[1]))]],[A('stroke'),[A('width'),A('0')],[A('type'),A('default')]],[A('uuid'),fresh()]])
files={p.name:parse(p.read_text()) for p in HW.glob('*.kicad_sch')};old={p:ids(d) for p,d in files.items()}
d=files['power.kicad_sch'];j=next(s for s in children(d,'symbol') if props(s).get('Reference',['','',''])[2]=='J2')
assert not any(props(s).get('Reference',['','',''])[2]=='BT1' for s in children(d,'symbol')),'Already applied'
# Draw the same physical J2 socket to the right of its explicitly wired pack.
# This is schematic placement only: its PCB footprint pose and identity remain untouched.
for s in children(d,'symbol'):
 p0=child(s,'at');pos=tuple(round(float(v),2) for v in p0[1:3]);rf=str(props(s).get('Reference',['','',''])[2])
 if rf=='J2' or pos in {(27.94,55.88),(27.94,58.42)}:
  for item in [s,*children(s,'property')]:
   a=child(item,'at')
   if a:a[1]=A(str(round(float(a[1])+25.4,5)))
for w in children(d,'wire'):
 ps=children(child(w,'pts'),'xy');xy={tuple(round(float(v),2) for v in p[1:3]) for p in ps}
 if xy in [{(35.56,55.88),(27.94,55.88)},{(35.56,58.42),(27.94,58.42)}]:
  for p in ps:p[1]=A(str(round(float(p[1])+25.4,5)))
setprop(j,'Value','Battery socket / JST-PH')
# Import the actual two-terminal passive battery drawing, not a fabricated SMT body.
stock=parse(Path('/usr/share/kicad/symbols/Device.kicad_sym').read_text());sym=copy.deepcopy(next(s for s in children(stock,'symbol') if s[1]=='Battery_Cell'));sym[1]='Device:Battery_Cell';child(d,'lib_symbols').append(sym)
bt=copy.deepcopy(j);child(bt,'uuid')[1]=fresh();child(bt,'lib_id')[1]='Device:Battery_Cell';child(bt,'at')[1:4]=[A('25.4'),A('60.96'),A('0')];child(bt,'on_board')[1]=A('no');child(bt,'in_bom')[1]=A('yes');child(bt,'in_pos_files')[1]=A('no')
for p in children(bt,'pin'):child(p,'uuid')[1]=fresh()
for p in children(bt,'property'):
 a=child(p,'at')
 if a:a[1:4]=[A('25.4'),A('60.96'),A('0')]
for k,v in {'Reference':'BT1','Value':'FLY.502728.390 / 390mAh','MPN':'FLY.502728.390','LCSC':'C5154896','Manufacturer':'FLYOUNG','Footprint':'','Datasheet':'${KIPRJMOD}/../battery/FLY-502728-390-C5154896.pdf','Assembly':'Post-reflow protected wired pack; fit genuine PHR-2 and two qualified PH contacts on bare stranded leads','Termination':'Remove tinned tips before crimp; verify wire OD and terminal match; red to J2-1 positive, black to J2-2 ground'}.items():setprop(bt,k,v)
child(props(bt)['Reference'],'at')[1:3]=[A('25.4'),A('50.8')];child(props(bt)['Value'],'at')[1:3]=[A('25.4'),A('68.58')]
for project in children(child(bt,'instances'),'project'):
 for path in children(project,'path'):child(path,'reference')[1]='BT1'
d.append(bt)
# Battery_Cell positive at y-5.08, negative at y+2.54.
wire(d,(25.4,55.88),(53.34,55.88))
for p,q in [((25.4,63.5),(45.72,63.5)),((45.72,63.5),(45.72,58.42)),((45.72,58.42),(53.34,58.42))]:wire(d,p,q)
# Explicit physical plug instructions beside the wired pack.
t=copy.deepcopy(children(d,'text')[0]);t[1]='Fit PHR-2 to pack leads after reflow.\nRed -> J2 pin 1 (+); black -> pin 2 (GND).';child(t,'at')[1:4]=[A('25.4'),A('91.44'),A('0')];child(t,'uuid')[1]=fresh();d.append(t)
# A4 low-battery firmware contract; hardware UVLO is deliberately retained.
for doc in files.values():
 for t in children(doc,'text'):
  t[1]=str(t[1]).replace('earlier at 3.3 V battery','at 3.65 V indicated battery; qualify the ADC guard')
for f,doc in files.items():
 assert old[f]<=ids(doc),f
 (HW/f).write_text(dump(doc)+'\n')
(ROOT/'review').mkdir(exist_ok=True)
(ROOT/'review/battery-uuid-preservation.json').write_text(json.dumps({k:dict(previous=len(old[k]),current=len(ids(v)),all_previous_preserved=True) for k,v in files.items()},indent=2)+'\n')
print('Added BT1: offboard, BOM included, no footprint or position-file entry; all copied UUIDs retained')
