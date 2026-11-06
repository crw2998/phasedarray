#!/usr/bin/env python3
"""One-shot A4 inventory ECO: preserve IDs/copper, replace checked packages and re-land tips.
Requires the frozen95-part netlist imported and placed in inventory-fresh.kicad_pcb.
Never replays over a finished board. All output starts from the named pre-ECO snapshot.
"""
from pathlib import Path
import sys,json,math,copy,uuid,collections
import pcbnew
root=Path(__file__).resolve().parents[1];sys.path.insert(0,str(root/'generator'));from sexpr import *
w=Path('/root/workspace/.calibration-routing-a4');old=parse((w/'before-inventory-eco.kicad_pcb').read_text());fresh=parse((w/'inventory-fresh.kicad_pcb').read_text());baseline=pcbnew.LoadBoard(str(w/'before-inventory-native9.kicad_pcb'));assert baseline
ref=lambda f:str(next(q[2]for q in children(f,'property')if q[1]=='Reference'))
oldfp={ref(f):f for f in children(old,'footprint')};newfp={ref(f):f for f in children(fresh,'footprint')};assert len(oldfp)==90 and len(newfp)==95
assert all(child(f,'layer')[1]==('F.Cu'if r.startswith('TP')else'B.Cu')for r,f in newfp.items()), 'Fresh importer packages must be flipped with the global --side bottom option before the ECO'
changed={r for r in oldfp if oldfp[r][1]!=newfp[r][1]or child(oldfp[r],'at')!=child(newfp[r],'at')};updates=[];newboard=copy.deepcopy(old)
# Filled geometry is invalid after an ECO; refill only after all routing corrections.
for z in children(newboard,'zone'):z[:]=[q for q in z if not(isinstance(q,list)and q and q[0]in ['filled_polygon','filled_segments'])]
old_native={f.GetReference():f for f in baseline.GetFootprints()}
def world(f,pad):
 a=child(f,'at');x,y=map(float,a[1:3]);angle=math.radians(float(a[3])if len(a)>3 else 0);pa=child(pad,'at');u,v=map(float,pa[1:3]);return(x+u*math.cos(angle)+v*math.sin(angle),y-u*math.sin(angle)+v*math.cos(angle))
def nearest(refname,pin,xy):
 return min((p for p in children(newfp[refname],'pad')if str(p[1])==pin),key=lambda p:math.dist(world(newfp[refname],p),xy))
# Native old pad HitTest selects the actual land, including rotated/custom shapes.
maprecords=[]
for r in changed|{'R18','R35','R36'}:
 for pad in old_native[r].Pads():
  pin=pad.GetNumber();xy=(pcbnew.ToMM(pad.GetPosition().x),pcbnew.ToMM(pad.GetPosition().y));np=nearest(r,pin,xy);nn=child(np,'net');newnet=str(nn[-1])if nn else''
  maprecords.append((r,pad,pad.GetNetname(),world(newfp[r],np),newnet))
removed=[];relanded=[]
for seg in list(children(newboard,'segment')):
 n=str(child(seg,'net')[-1]);layer=str(child(seg,'layer')[1]);remove=False
 for key in ['start','end']:
  q=child(seg,key);xy=tuple(map(float,q[1:3]));pt=pcbnew.VECTOR2I(pcbnew.FromMM(xy[0]),pcbnew.FromMM(xy[1]));choices=[]
  for r,pad,on,target,nn in maprecords:
   if n==on and pad.IsOnLayer(baseline.GetLayerID(layer))and pad.HitTest(pt):choices.append((math.dist(xy,(pcbnew.ToMM(pad.GetPosition().x),pcbnew.ToMM(pad.GetPosition().y))),r,target,nn))
  if not choices:continue
  _,r,target,nn=min(choices)
  if nn!=n:remove=True;break
  if math.dist(xy,target)>1e-6:q[1:3]=[A(f'{z:.6f}')for z in target];relanded.append(dict(ref=r,net=n,layer=layer,old=xy,new=target))
 if remove:newboard.remove(seg);removed.append(dict(net=n,uuid=str(child(seg,'uuid')[1]),reason='Old ground stub at newly inserted ADC series junction'))
# Update every pad net and inventory property. Changed packages use placed importer geometry.
for r,of in oldfp.items():
 f=copy.deepcopy(newfp[r]if r in changed else of);nf=newfp[r]
 if r in changed:
  child(f,'uuid')[1]=child(of,'uuid')[1]
  used=set()
  for pad in children(f,'pad'):
   candidates=[(math.dist(world(f,pad),world(of,op)),i,op)for i,op in enumerate(children(of,'pad'))if i not in used and op[1]==pad[1]]
   if candidates:
    _,i,op=min(candidates);used.add(i)
    if child(op,'uuid')and child(pad,'uuid'):child(pad,'uuid')[1]=child(op,'uuid')[1]
    if child(op,'zone_connect')and child(pad,'net')and child(pad,'net')[-1]=='GND':
     z=child(pad,'zone_connect')
     if z:z[:]=copy.deepcopy(child(op,'zone_connect'))
     else:pad.append(copy.deepcopy(child(op,'zone_connect')))
 else:
  for pad in children(f,'pad'):
   np=nearest(r,str(pad[1]),world(f,pad));nn=child(np,'net');on=child(pad,'net')
   if nn:
    if on:on[:]=copy.deepcopy(nn)
    else:pad.append(copy.deepcopy(nn))
   elif on:pad.remove(on)
 for key in ['Value','MPN','LCSC','Manufacturer']:
  q=next((v for v in children(f,'property')if v[1]==key),None);nq=next((v for v in children(nf,'property')if v[1]==key),None)
  if q and nq:q[2]=nq[2]
 for prop in children(f,'property'):
  if prop[1]in ['Reference','Value']:
   h=child(prop,'hide')
   if h:h[:]=[A('hide'),A('yes')]
   else:prop.append([A('hide'),A('yes')])
   ef=child(prop,'effects')
   if ef:ef[:]=[z for z in ef if not(z==A('hide')or isinstance(z,list)and z and z[0]=='hide')]
 index=next(i for i,q in enumerate(newboard)if isinstance(q,list)and q and q[0]=='footprint'and ref(q)==r);newboard[index]=f
for r in sorted(set(newfp)-set(oldfp)):newboard.append(copy.deepcopy(newfp[r]))
# Exact duplicate and zero-length records are artifacts, not distinct copper.
seen=set();dedup=[]
for q in list(children(newboard,'segment')):
 a=tuple(map(float,child(q,'start')[1:3]));z=tuple(map(float,child(q,'end')[1:3]));k=(str(child(q,'net')[-1]),str(child(q,'layer')[1]),float(child(q,'width')[1]),*sorted([a,z]))
 if k in seen or math.dist(a,z)<1e-8:newboard.remove(q);dedup.append(str(child(q,'uuid')[1]))
 seen.add(k)
assert len(children(newboard,'footprint'))==95
p=w/'cal-source-a4.kicad_pcb';p.write_text('('+dump(newboard[0])+'\n'+'\n'.join('  '+dump(v)for v in newboard[1:])+'\n)\n');report=dict(changed_footprints=sorted(changed),new_parts=sorted(set(newfp)-set(oldfp)),relanded=relanded,removed_changed_net_stubs=removed,removed_duplicate_or_zero_tracks=dedup);(w/'inventory-eco-applied.json').write_text(json.dumps(report,indent=2)+'\n');print('Replaced',len(changed),'packages; added5parts; relanded',len(relanded),'trackends; removed',len(removed),'changed-netstubs and',len(dedup),'duplicate/zero tracks')
