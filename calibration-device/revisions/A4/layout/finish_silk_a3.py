#!/usr/bin/env python3
"""Apply compact probe labels and readable rear references; no electrical edits."""
from pathlib import Path
import sys,os,math,json,uuid,copy,subprocess
root=Path(__file__).resolve().parents[1];sys.path.insert(0,str(root/'generator'))
from sexpr import *
p=Path(os.environ.get('A4_BOARD',str(root/'hardware/cal-source-a4.kicad_pcb')));b=parse(p.read_text());namespace=uuid.UUID('b52dcaa1-3182-48f6-b769-b7e77c104a25');ids=set()
exe='/root/workspace/kicad-rs-target/debug/pcbr'
def uid(s):
 q=str(uuid.uuid5(namespace,s));ids.add(q);return q
refs={str(next(v[2]for v in children(f,'property')if v[1]=='Reference')):f for f in children(b,'footprint')}
roles=['title','mcu-pin1']+['probe-'+r for r in refs if r.startswith('TP')]+['rear-'+r for r in refs if not r.startswith('TP')]+['speaker-plus','speaker-minus','battery-plus','battery-minus','power-on','power-off']
for role in roles:uid(role)
def physical_signature(doc):
 doc=copy.deepcopy(doc)
 doc[:]=[x for x in doc if not(isinstance(x,list)and x and x[0]=='gr_text'and child(x,'uuid')and child(x,'uuid')[1]in ids)]
 for f in children(doc,'footprint'):
  if next(v[2]for v in children(f,'property')if v[1]=='Reference')=='U1':
   f[:]=[v for v in f if not(isinstance(v,list)and v and str(v[0]).startswith('fp_')and child(v,'layer')and child(v,'layer')[1]=='B.SilkS')]
  for v in children(f,'property'):
   if v[1]in ('Reference','Value'):
    v[:]=[x for x in v if not(isinstance(x,list)and x and x[0]=='hide')]
    e=child(v,'effects')
    if e:e[:]=[x for x in e if not(isinstance(x,list)and x and x[0]=='hide')]
 return dump(doc)
signature=physical_signature(b)
b[:]=[x for x in b if not(isinstance(x,list)and x and x[0]=='gr_text'and child(x,'uuid')and child(x,'uuid')[1]in ids)]
for r,f in refs.items():
 if r=='U1':f[:]=[v for v in f if not(isinstance(v,list)and v and str(v[0]).startswith('fp_')and child(v,'layer')and child(v,'layer')[1]=='B.SilkS')]
 for v in children(f,'property'):
  if v[1]in ('Reference','Value'):
   v[:]=[n for n in v if not(isinstance(n,list)and n and n[0]=='hide')]
   v.append([A('hide'),A('yes')])
   ef=child(v,'effects')
   if ef:ef[:]=[n for n in ef if not(n==A('hide')or isinstance(n,list)and n and n[0]=='hide')]
occupied={'F.SilkS':[],'B.SilkS':[]};placed=[];omitted=[]
def bounds(text,x,y,size):
 w=size*len(text)*.82+.15;h=size+.16
 return(x-w/2,y-h/2,x+w/2,y+h/2)
def overlap(a,z,gap=.15):return not(a[2]+gap<=z[0]or z[2]+gap<=a[0]or a[3]+gap<=z[1]or z[3]+gap<=a[1])
scene=json.loads(subprocess.check_output([exe,'locate','--board',str(p),'--region','0,0,33,48','--limit','2000','--json']))
for q in scene['items']:
 if q['kind']=='pad':
  for copper,silk in [('F.Cu','F.SilkS'),('B.Cu','B.SilkS')]:
   if copper in q['layers']:occupied[silk].append(tuple(q['bbox_mm']))
# Actual mechanical body boxes are independently exported from the same placed PCB.
mech=Path(os.environ.get('A4_MECH_INPUT',str(root/'review/mechanical-placements.json')))
if mech.exists():
 for q in json.loads(mech.read_text())['components']:
  if q['side']=='back':occupied['B.SilkS'].append((*q['min'][:2],*q['max'][:2]))
def text(role,string,x,y,layer,size=.8,force=False):
 box=bounds(string,x,y,size)
 if not force and (box[0]<.35 or box[1]<.35 or box[2]>32.65 or box[3]>47.65 or any(overlap(box,z)for z in occupied[layer])):return False
 mir='(justify mirror)'if layer=='B.SilkS'else''
 b.append(parse(f'(gr_text "{string}"(at {x} {y})(layer "{layer}")(uuid "{uid(role)}")(effects(font(size {size} {size})(thickness 0.15)){mir}))'))
 occupied[layer].append(box);placed.append(dict(role=role,text=string,xy=[x,y],layer=layer,size=size));return True
text('title','CAL A4',23,46.8,'F.SilkS',1.2,True)
text('mcu-pin1','1',24,1,'B.SilkS',.8)
for r,f in refs.items():
 if not r.startswith('TP'):continue
 at=child(f,'at');x,y=map(float,at[1:3]);dy=-1.4 if y<17 else 1.55
 if y<14:dy=-1.55
 assert text('probe-'+r,r[2:],x,y+dy,'F.SilkS',.8,True)
# The wire pad identifiers are from the current PCB top-view coordinates.
for role,label,x,y in [('speaker-plus','+',1.8,33),('speaker-minus','-',1.8,35),('battery-plus','+',4.1,20.2),('battery-minus','-',4.1,18.2),('power-on','ON',27.8,37.0),('power-off','OFF',27.8,42.0)]:text(role,label,x,y,'B.SilkS',.8)
priority=['U1','U2','U3','U4','U6','U7','L1','J1','J2','J3','S1','S2','S3','D1','D2','LS1']
manual={'U1':(15,12.3),'U2':(18,24.2),'U3':(17.4,35.2),'U4':(8.9,42.4),'U7':(4,40.5),'J1':(25.5,32),'J2':(8,14.2),'J3':(2.3,29.7),'S1':(27.8,39.2),'S2':(18.5,22.3),'S3':(25.5,22.2),'LS1':(4.5,36.7),'D2':(30.1,22.65),'C12':(28.3,1.4),'C6':(27.3,40.8)}
for r in priority+sorted(set(refs)-set(priority)):
 if r.startswith('TP'):continue
 f=refs[r];at=child(f,'at');x,y=map(float,at[1:3]);choices=[]
 if r in manual:choices.append(manual[r])
 for radius in [1.2,1.5,1.8,2.1,2.5,3,3.5]:
  for dx,dy in [(0,-1),(0,1),(-1,0),(1,0),(-.707,-.707),(.707,-.707),(-.707,.707),(.707,.707)]:choices.append((round(x+radius*dx,3),round(y+radius*dy,3)))
 if not any(text('rear-'+r,r,cx,cy,'B.SilkS',.8)for cx,cy in choices):omitted.append(r)
assert physical_signature(b)==signature, 'Silkscreen pass changed physical PCB data'
formatted='('+dump(b[0])+'\n'+'\n'.join('  '+dump(v)for v in b[1:])+'\n)\n'
assert parse(formatted)==b
p.write_text(formatted)
report=dict(placed=placed,omitted_rear_refs=omitted,note='Hidden small-part references remain on B.Fab and in the assembly drawing. Only silkscreen/property visibility changed.')
Path(os.environ.get('A4_SILK_REPORT',str(root/'review/silkscreen-plan.json'))).write_text(json.dumps(report,indent=2)+'\n');print(len(placed),'labels,',len(omitted),'rear references retained only in assembly layer:',omitted)
