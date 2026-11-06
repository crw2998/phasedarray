#!/usr/bin/env python3
"""Idempotent visual finish: retain physical/port identities and electrical members.

Redundant detached port-table wires/local labels are deliberately removed when
its existing hierarchical label moves onto the real circuit. No symbol, pin,
instance path, or hierarchical-port identity is removed or recreated.
"""
from pathlib import Path
import json,uuid
from sexpr import A,parse,dump,child,children

def n(v):return A(f'{v:.5f}'.rstrip('0').rstrip('.'))
def xy(o):return tuple(round(float(v),5) for v in child(o,'at')[1:3])
def props(o):return {str(p[1]):p for p in children(o,'property')}
def ref(o):return str(props(o).get('Reference',['','',''])[2])
def sym(d,r):return next(s for s in children(d,'symbol') if ref(s)==r)
def label(d,name,p):return next(l for l in children(d,'label') if l[1]==name and xy(l)==p)
def shift(o,dx,dy):
 for z in [o,*children(o,'property')]:
  a=child(z,'at')
  if a:a[1:3]=[n(float(a[1])+dx),n(float(a[2])+dy)]
def put(o,p):a=child(o,'at');a[1:3]=[n(p[0]),n(p[1])]
def points(w):return [tuple(round(float(v),5) for v in p[1:3]) for p in children(child(w,'pts'),'xy')]
def wire(d,p,q):return next(w for w in children(d,'wire') if set(points(w))=={p,q})
def setwire(w,p,q):
 for o,v in zip(children(child(w,'pts'),'xy'),[p,q]):o[1:3]=[n(v[0]),n(v[1])]
def shiftwire(w,dx,dy):p,q=points(w);setwire(w,(p[0]+dx,p[1]+dy),(q[0]+dx,q[1]+dy))
def ids(o):
 if not isinstance(o,list):return set()
 return ({str(o[1])} if o and o[0]=='uuid' else set()).union(*(ids(z) for z in o if isinstance(z,list)))
def identities(d):
 return {ref(s):(str(child(s,'uuid')[1]),tuple(str(child(p,'uuid')[1]) for p in children(s,'pin')),dump(child(s,'instances'))) for s in children(d,'symbol')}
def port(d,name,target,left=False,keep_dummy_wire=None):
 h=next(x for x in children(d,'hierarchical_label') if x[1]==name);old=xy(h)
 if old==target:return
 q=(round(old[0]+12.7,5),old[1]);dummy_label=label(d,name,q)
 if keep_dummy_wire is None:d.remove(wire(d,old,q))
 d.remove(dummy_label);actual=label(d,name,target);d.remove(actual)
 put(h,target);child(h,'at')[3]=A('180' if left else '0')
 ef=child(h,'effects');j=child(ef,'justify')
 if j is None:ef.append([A('justify'),A('right' if left else 'left')])
 else:j[1:]=[A('right' if left else 'left')]

def polish(root):
 root=Path(root);docs={p.name:parse(p.read_text()) for p in root.glob('*.kicad_sch')};before={k:ids(v) for k,v in docs.items()};physical={k:identities(v) for k,v in docs.items()};ports={k:{str(h[1]):str(child(h,'uuid')[1]) for h in children(v,'hierarchical_label')} for k,v in docs.items()}
 p=docs['power.kicad_sch'];bt=sym(p,'BT1')
 for key,position in [('Reference',(25.4,50.8)),('Value',(25.4,68.58))]:
  f=props(bt)[key];put(f,position);e=child(f,'effects');j=child(e,'justify')
  if j is None:e.append([A('justify'),A('left')])
  else:j[1:]=[A('left')]
 a=docs['audio.kicad_sch']
 if xy(sym(a,'U7'))==(284.48,177.8):
  # Gate, series resistor and amplifier SD now read directly left-to-right.
  dx,dy=-220.98,-60.96;shift(sym(a,'U7'),dx,dy)
  for k,p0 in [('Reference',(76.2,121.92)),('Value',(76.2,127.))]:
   field=props(sym(a,'U7'))[k];put(field,p0);j=child(child(field,'effects'),'justify')
   if j is None:child(field,'effects').append([A('justify'),A('left')])
   else:j[1:]=[A('left')]
  for p0,q0 in [((284.48,162.56),(284.48,154.94)),((279.4,193.04),(279.4,200.66)),((289.56,193.04),(289.56,200.66))]:
   shiftwire(wire(a,p0,q0),dx,dy)
   for s in children(a,'symbol'):
    if ref(s).startswith('#PWR') and xy(s)==q0:shift(s,dx,dy)
  # Existing Y and R21 stub wires form one straight contiguous path.
  setwire(wire(a,(299.72,177.8),(325.12,177.8)),(78.74,116.84),(88.9,116.84))
  put(label(a,'GATE_OUT',(325.12,177.8)),(88.9,116.84))
  a.remove(label(a,'GATE_OUT',(82.55,116.84)))
  shift(sym(a,'R21'),5.08,0)
  setwire(wire(a,(92.71,116.84),(82.55,116.84)),(88.9,116.84),(97.79,116.84))
  w=next(w for w in children(a,'wire') if (100.33,116.84) in points(w));pp=points(w);setwire(w,*[(105.41,116.84) if q==(100.33,116.84) else q for q in pp])
  # Request pulldown branches directly from the gate-input wire.
  shift(sym(a,'R22'),-33.02,0);shiftwire(wire(a,(71.12,146.05),(71.12,153.67)),-33.02,0)
  for s in children(a,'symbol'):
   if ref(s).startswith('#PWR') and xy(s)==(71.12,153.67):shift(s,-33.02,0)
  setwire(wire(a,(71.12,138.43),(60.96,138.43)),(38.1,114.3),(38.1,138.43));a.remove(label(a,'AMP_EN',(60.96,138.43)))
  setwire(wire(a,(269.24,175.26),(256.54,175.26)),(48.26,114.3),(38.1,114.3));put(label(a,'AMP_EN',(256.54,175.26)),(30.48,114.3))
  request_stub=wire(a,(25.4,68.58),(38.1,68.58));setwire(request_stub,(30.48,114.3),(38.1,114.3))
  a.append([A('junction'),[A('at'),A('38.1'),A('114.3')],[A('diameter'),A('0')],[A('color'),A('0'),A('0'),A('0'),A('0')],[A('uuid'),str(uuid.uuid4())]])
  setwire(wire(a,(269.24,180.34),(256.54,180.34)),(48.26,119.38),(35.56,119.38));put(label(a,'BUCK_EN',(256.54,180.34)),(35.56,119.38))
  port(a,'AMP_EN',(30.48,114.3),True,request_stub)
  # Local gate decoupling sits with the control block instead of the speaker tests.
  shift(sym(a,'C23'),-50.8,-58.42)
  for p0,q0 in [((76.2,227.33),(76.2,219.71)),((76.2,234.95),(76.2,242.57))]:
   shiftwire(wire(a,p0,q0),-50.8,-58.42)
   for s in children(a,'symbol'):
    if ref(s).startswith('#PWR') and xy(s)==q0:shift(s,-50.8,-58.42)
 elif xy(sym(a,'U7'))!=(63.5,116.84):raise AssertionError('Unreviewed U7 placement')
 # Finish a project already polished by the first style pass without touching IDs.
 if xy(sym(a,'C23'))==(76.2,172.72):
  shift(sym(a,'C23'),-50.8,0)
  for p0,q0 in [((76.2,168.91),(76.2,161.29)),((76.2,176.53),(76.2,184.15))]:
   shiftwire(wire(a,p0,q0),-50.8,0)
   for z in children(a,'symbol'):
    if ref(z).startswith('#PWR') and xy(z)==q0:shift(z,-50.8,0)
 # Place the existing hierarchical ports at real wired circuit nodes.
 for name,p0,left in [('BCLK',(116.84,88.9),True),('LRCLK',(116.84,96.52),True),('DIN',(116.84,104.14),True),('BUCK_EN',(35.56,119.38),True)]:port(a,name,p0,left)
 radio=docs['radio.kicad_sch']
 for name,p0,left in [('CC1_ADC',(76.2,73.66),True),('CC2_ADC',(76.2,78.74),True),('VBAT_ADC',(76.2,88.9),True),('USB_500',(76.2,93.98),True),('PGOOD_N',(76.2,119.38),True),('BCLK',(167.64,73.66),False),('LRCLK',(167.64,81.28),False),('DIN',(167.64,88.9),False),('AMP_EN',(167.64,96.52),False),('USB_DN',(167.64,111.76),False),('USB_DP',(167.64,119.38),False)]:port(radio,name,p0,left)
 for name,p0,left in [('USB_500',(83.82,78.74),True),('PGOOD_N',(160.02,91.44),False)]:port(p,name,p0,left)
 reg=docs['regulator.kicad_sch']
 for name,p0 in [('VBAT_ADC',(208.28,190.5)),('BUCK_EN',(139.7,76.2))]:port(reg,name,p0)
 usb=docs['usb.kicad_sch']
 for name,p0 in [('CC1_ADC',(129.54,195.58)),('CC2_ADC',(307.34,195.58)),('USB_DP',(179.07,127.)),('USB_DN',(179.07,147.32))]:port(usb,name,p0)
 report={}
 for name,d in docs.items():
  assert physical[name]==identities(d),(name,'Symbol, pin or instance identity changed')
  assert ports[name]=={str(h[1]):str(child(h,'uuid')[1]) for h in children(d,'hierarchical_label')},(name,'Port identity changed')
  removed=before[name]-ids(d)
  report[name]=dict(symbol_pin_and_instance_identities_preserved=True,hierarchical_port_identities_preserved=True,removed_redundant_graphic_ids=sorted(removed),new_graphic_ids=sorted(ids(d)-before[name]))
  (root/name).write_text(dump(d)+'\n')
 return report
if __name__=='__main__':
 import sys
 r=polish(Path(sys.argv[1]));print(json.dumps(r,indent=2))
