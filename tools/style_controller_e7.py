#!/usr/bin/env python3
"""Review all routed pad entries; center axial approaches without moving components."""
import json,math
import pcbnew
from revise_controller_e7 import vec,describe
from revise_controller_e5 import USB,SD

_pads = []
def contacts(b,t,point):
 return [p for p in _pads if p.GetNetCode()==t.GetNetCode() and p.IsOnLayer(t.GetLayer()) and p.HitTest(vec(point))]
def axial_entries(b):
 rows=[]
 for t in b.GetTracks():
  if t.GetClass()!='PCB_TRACK':continue
  a,z=map(pcbnew.ToMM,[t.GetStart(),t.GetEnd()])
  for inside,outside in [(a,z),(z,a)]:
   for p in contacts(b,t,inside):
    if p.HitTest(vec(outside)):continue
    c=pcbnew.ToMM(p.GetPosition());dx=outside[0]-inside[0];dy=outside[1]-inside[1]
    axis='H' if abs(dy)<1e-5 else 'V' if abs(dx)<1e-5 else None
    offset=abs(inside[1]-c[1]) if axis=='H' else abs(inside[0]-c[0]) if axis=='V' else 0
    rows.append(dict(uuid=t.m_Uuid.AsString(),ref=p.GetParentFootprint().GetReference(),pad=p.GetNumber(),net=t.GetNetname(),layer=b.GetLayerName(t.GetLayer()),axis=axis,offset_mm=offset,center_mm=c))
 return rows

def clean(b,excluded=()):
 global _pads
 _pads=[p for f in b.GetFootprints() for p in f.Pads()]
 removed_objects=[]
 netcodes={n.GetNetname():n.GetNetCode() for n in b.GetNetInfo().NetsByNetcode().values()}
 changes=[];before=axial_entries(b)
 def remove_uids(ids):
  for t in list(b.GetTracks()):
   if t.m_Uuid.AsString() in ids:removed_objects.append(t);b.Remove(t)
 def add(net,layer,width,points):
  code=netcodes[net];ids=[]
  for a,z in zip(points,points[1:]):
   if math.dist(a,z)<1e-6:continue
   t=pcbnew.PCB_TRACK(b);t.SetLayer(b.GetLayerID(layer));t.SetNetCode(code);t.SetWidth(round(width*1e6));t.SetStart(vec(a));t.SetEnd(vec(z));b.Add(t);t.thisown=False;ids.append(t.m_Uuid.AsString())
  return ids
 # One SDA path into U25.1, then a centered outgoing trunk. Pads 4/6 are NC.
 ids={'5e9b82e3-c1ec-4490-98d1-642f15200d86','8b38369d-d567-4d21-847f-e71bab91f02f','391db7dd-4c90-4cec-a160-9d31aa3a5ad6','e8b81e7b-d4f2-4560-83fc-17a6ab066b0b','dd879448-8558-45a7-bdb2-38d5035bcdcc','edfd7283-0ee7-4262-b4dd-00e054f035f4','d89bd6ee-9e7e-4f34-ad24-33962341a417','89cf8c16-3503-4a8b-8752-fc7532b35f72','6b62ff0f-f654-4b20-aa2d-3f5dc188974a'}
 remove_uids(ids);new=add('/ESP32-S3 MCU/I2C_SDA','F.Cu',.2,[(63.0625,62.45),(63.975,62.45),(63.975,64.765686),(71.05,71.840686)])
 next(t for t in b.GetTracks() if t.m_Uuid.AsString()=='d55c57de-5a57-4ec7-ba27-84aac73e7cb2').SetEnd(vec((71.05,71.840686)))
 changes.append(dict(reason='Remove parallel SDA branch and small trunk jogs; enter and leave U25.1 on its centerline',original=list(ids),result=new))
 # R60 power: put both branches on a shared centered lead, not its pad corners.
 ids={'49ddf318-4c1c-4e34-8384-81f42e9b1003','b31f0f4c-ab1d-4ea3-8aeb-01d08c04a297','4c798680-85b0-4045-9231-18ee72eba517','c032f766-e375-44c3-b691-48405ac96604'}
 remove_uids(ids);new=[]
 for pts,w in [([(56.74,64.55),(57.19,65),(57.49,65)],.3), ([(56.67869,66.073207),(56.67869,65.51131),(57.19,65)],.3), ([(57.49,65),(58.11,65.62)],.3)]:new+=add('+3V3','F.Cu',w,pts)
 next(t for t in b.GetTracks() if t.m_Uuid.AsString()=='45fa97cb-31de-4258-b8aa-94b556bd658f').SetStart(vec((58.11,65.62)))
 changes.append(dict(reason='Replace the two skewed R60 power entries with a centered shared lead; retain both supply vias',original=list(ids),result=new))
 # Keep the supply trunk below C33 while centering both endpoint pads.
 ids={'3dccb02d-b867-47bd-8f84-9c178f89c0c5'};remove_uids(ids)
 new=add('+1V8_MIC','F.Cu',.3,[(24.1375,57.5),(24.95,57.5),(25.05,57.6),(27.090941,57.6)])
 changes.append(dict(reason='Centered U41/C22 supply ends with clearance-preserving trunk beneath C33',original=list(ids),result=new))
 ids={'6c203748-f4d2-4479-920c-b3e4b93ddb2e'};remove_uids(ids)
 new=add('/ESP32-S3 MCU/MIC_CLK_OE_N','F.Cu',.2,[(58.9,47.35),(58.284314,47.35),(57.95,47.684314)])
 changes.append(dict(reason='Join U36 OE branch to the pad center',original=list(ids),result=new))

 # Center long leads before their clearance-constrained trunks.
 for uid,points in [
  ('ced65e14-250e-4c3b-b6f1-712fe0d26384',[(44.1375,82.05),(45.1,82.05),(45.38,81.77),(48.394388,81.77)]),
  ('64590d42-2145-4300-996d-576220bbe2da',[(34,3.95),(34,4.8),(34.11,4.91),(34.11,5.87)]),
  ('f5fa489b-ba50-4a2d-b1e9-175407cd3610',[(63.51,52.95),(63.51,52.5),(63.7,52.31),(63.7,51.4)]),
 ]:
  t=next(t for t in b.GetTracks() if t.m_Uuid.AsString()==uid);net=t.GetNetname();layer=b.GetLayerName(t.GetLayer());width=pcbnew.ToMM(t.GetWidth());removed_objects.append(t);b.Remove(t)
  ids=add(net,layer,width,points);changes.append(dict(reason='Centered pad lead before clearance-constrained trunk',original=[uid],result=ids))
 ids={'b012d52e-42ae-40b5-9968-187d8fec3546','8d585b38-1041-4632-b7dc-b195e4169c2c'};remove_uids(ids)
 new=add('/ESP32-S3 MCU/SPARE_IO16','F.Cu',.2,[(36.25,12.9),(36.775,13.425),(37.725,13.425),(38.4,14.1)])
 changes.append(dict(reason='Centered 45-degree ESP32 IO16 escape, clearing the adjacent fault via and IO17 pad',original=list(ids),result=new))
 ids={'1413eed9-69e6-4ab5-b2af-21f2451c21e7','32dcd048-3ffa-4cfa-b320-4516f64d1d87'};remove_uids(ids)
 new=add('/ESP32-S3 MCU/I2C_SCL','F.Cu',.2,[(53.75,5.28),(54.9,5.28),(67.35,17.73),(67.35,18.45)])
 changes.append(dict(reason='Center ESP32 I2C clock pad escape and remove its corner stub',original=list(ids),result=new))
 ids={'4bbf83c4-c604-4e1a-847d-e53aa56ebe0b','d1b8180a-1f4d-48c8-bb9d-404f6399baf0'};remove_uids(ids)
 new=add('Net-(U39-Y)','F.Cu',.2,[(61.1,60.65),(61.72,60.65),(61.9,60.83),(62.49,60.83)])
 changes.append(dict(reason='Center U39 output and R33 input; replace the angled neck and displaced lead',original=list(ids),result=new))
 ids={'8a7d9b09-135b-4568-b24f-570bf1e04d51','90bf3880-a997-403a-8c8f-8a83f98bf5f4','b8b2822e-4475-4c2f-994e-220a6bffd2a9'};remove_uids(ids)
 new=add('GND','F.Cu',.3,[(44.475,27.72),(44.595,27.72),(45,28.125)])
 changes.append(dict(reason='Replace C54 corner entry and tiny ground jogs with a centered lead and one 45-degree connection',original=list(ids),result=new))

 # Rebuild the buffer outputs at actual SC-70 pad centers, with normal leads
 # and one 45-degree transition to each existing resistor center.
 for ref,res in [(32,17),(33,18),(34,19),(35,20),(36,22),(37,16),(38,32)]:
  net=f'Net-(U{ref}-Y)';ids={t.m_Uuid.AsString() for t in b.GetTracks() if t.GetClass()=='PCB_TRACK' and t.GetNetname()==net};remove_uids(ids)
  fp=next(f for f in b.GetFootprints() if f.GetReference()==f'U{ref}');rp=next(f for f in b.GetFootprints() if f.GetReference()==f'R{res}')
  a=pcbnew.ToMM(next(p for p in fp.Pads() if p.GetNumber()=='4').GetPosition());z=pcbnew.ToMM(next(p for p in rp.Pads() if p.GetNetname()==net).GetPosition());sgn=1 if z[0]>a[0] else -1;dy=abs(z[1]-a[1]);run=(abs(z[0]-a[0])-dy)/2
  new=add(net,'F.Cu',.2,[a,(a[0]+sgn*run,a[1]),(a[0]+sgn*(run+dy),z[1]),z]);changes.append(dict(reason='Replace old SOT-23 output neck with centered SC-70-to-resistor route',original=list(ids),result=new))
 # Shared enable buses: straight body-side spines, centered taps. Keep all
 # existing external feeds and test-contact vias, eliminating the zigzags.
 oe='/ESP32-S3 MCU/MIC_CLK_OE_N'
 for side,test in [('left',lambda x,y:30.9<=x<=32.75 and 44<=y<=57.16),('right',lambda x,y:57.5<=x<=59.5 and 47<=y<=59.5)]:
  ids={t.m_Uuid.AsString() for t in b.GetTracks() if t.GetClass()=='PCB_TRACK' and t.GetNetname()==oe and t.GetLayer()==pcbnew.F_Cu and all(test(*pcbnew.ToMM(p)) for p in [t.GetStart(),t.GetEnd()])};remove_uids(ids);new=[]
  if side=='left':
   new+=add(oe,'F.Cu',.2,[(31.225,44.65),(31.225,56.65)])
   for y in [44.65,48.65,52.65,56.65]:new+=add(oe,'F.Cu',.2,[(31.225,y),(32.1,y)])
   new+=add(oe,'F.Cu',.2,[(32.1,56.65),(32.2,56.65),(32.7,57.15)])
  else:
   new+=add(oe,'F.Cu',.2,[(57.5,47.35),(57.5,59.35)])
   for y in [47.35,51.35,55.35,59.35]:new+=add(oe,'F.Cu',.2,[(57.5,y),(58.9,y)])
   new+=add(oe,'F.Cu',.2,[(57.5,58.4),(58.238,58.4)])
   new+=add(oe,'F.Cu',.2,[(57.813,47.2),(57.663,47.35),(57.5,47.35)])
   for uid,end in [('a9e00984-5457-431b-bcd6-6766d18207be',(57.5,54.925))]:next(t for t in b.GetTracks() if t.m_Uuid.AsString()==uid).SetEnd(vec(end))
  changes.append(dict(reason='Straighten '+side+' SC-70 enable bus and center all four pad taps',original=list(ids),result=new))
 # Right bank supply trunk inside the bodies avoids the output resistor rows.
 # It replaces the repeated inward hairpins without adding any vias.
 ids={t.m_Uuid.AsString() for t in b.GetTracks() if t.GetClass()=='PCB_TRACK' and t.GetNetname()=='+1V8_MIC' and t.GetLayer()==pcbnew.F_Cu and all(60<=x<=63.1 and 46<=y<=60 for x,y in map(pcbnew.ToMM,[t.GetStart(),t.GetEnd()]))};remove_uids(ids)
 new=add('+1V8_MIC','F.Cu',.3,[(60.688,46.3),(60.688,47.138),(60.9,47.35),(61.1,47.35),(61.985,47.35),(62.115,47.48),(63,47.48)])
 new+=add('+1V8_MIC','F.Cu',.3,[(60.2,51.35),(60.2,59.35)])
 for y in [51.35,55.35,59.35]:new+=add('+1V8_MIC','F.Cu',.3,[(60.2,y),(61.1,y),(61.985,y),(62.115,y+.13),(63,y+.13)])
 new+=add('+1V8_MIC','F.Cu',.3,[(62.25,46.13),(62.25,47.48)])
 new+=add('+1V8_MIC','F.Cu',.3,[(62.25,47.48),(63,47.48)])
 changes.append(dict(reason='Replace right-buffer supply hairpins with one straight trunk and centered supply taps',original=list(ids),result=new))
 # These former OE transition vias have no B.Cu tracks. The new F.Cu bus
 # makes them redundant; remove them rather than leaving floating stubs.
 ids={'58317e7c-b1d9-4540-b3c8-19d30b2630b6','6c943c3b-966e-4ea5-bb5b-6ca9a9cd26b0','c66a5d02-a107-4a79-ac0d-77101dee484e'};remove_uids(ids)
 changes.append(dict(reason='Remove three redundant enable vias with no bottom-layer routes',original=list(ids),result=[]))
 # Unnecessary oblique clock necks become normal leads with 45-degree bends.
 for uid,pts in [
  ('66d96642-470f-457d-9f68-b6890736eb25',[(31.25,43.75),(31.5,44),(31.75,44)]),
  ('e95d5956-ae9c-40a3-ae97-ce19ae71b578',[(57.975,52.2),(58.175,52),(58.55,52)]),
 ]:
  t=next(t for t in b.GetTracks() if t.m_Uuid.AsString()==uid);net=t.GetNetname();layer=b.GetLayerName(t.GetLayer());width=pcbnew.ToMM(t.GetWidth());removed_objects.append(t);b.Remove(t);new=add(net,layer,width,pts);changes.append(dict(reason='Straighten an oblique clock neck',original=[uid],result=new))
 ids={'7efbad52-ada2-47e3-b8c8-472870e1aacc','9b5e2f4f-c623-4448-9343-a2d5e55352c9'};remove_uids(ids)
 next(t for t in b.GetTracks() if t.m_Uuid.AsString()=='076c15af-cdb9-4fc2-8955-c69768b3d62e').SetStart(vec((57.975,56.575)))
 new=add('/ESP32-S3 MCU/PDM_CLK','F.Cu',.2,[(57.975,56.575),(58.55,56)])
 changes.append(dict(reason='Replace two skewed clock-entry bends with one 45-degree lead',original=list(ids),result=new))
 # Remove fully duplicated collinear copper before adjusting pad approaches.
 duplicate=[];tracks=[t for t in b.GetTracks() if t.GetClass()=='PCB_TRACK']
 for t in tracks:
  if t in duplicate or t.GetNetname() in USB|SD:continue
  a,z=map(pcbnew.ToMM,[t.GetStart(),t.GetEnd()]);dx=z[0]-a[0];dy=z[1]-a[1];ll=dx*dx+dy*dy
  if not ll:continue
  for u in tracks:
   if u==t or u in duplicate or u.GetNetCode()!=t.GetNetCode() or u.GetLayer()!=t.GetLayer() or u.GetWidth()<t.GetWidth():continue
   c,d=map(pcbnew.ToMM,[u.GetStart(),u.GetEnd()]);ux=d[0]-c[0];uy=d[1]-c[1];ul=ux*ux+uy*uy
   if not ul or ul<ll+1e-10:continue
   def contained(p):return abs(ux*(p[1]-c[1])-uy*(p[0]-c[0]))<1e-6 and -1e-9<=(p[0]-c[0])*ux+(p[1]-c[1])*uy<=ul+1e-9
   if contained(a) and contained(z):duplicate.append(t);break
 for t in duplicate:
  changes.append(dict(reason='Remove a shorter track completely covered by the same-net, same-width segment',original=[t.m_Uuid.AsString()],result=[]));removed_objects.append(t);b.Remove(t)
 explicit_ids={u for c in changes for u in c['result']}
 rows=axial_entries(b);byuid={}
 for r in rows:
  if r['offset_mm']>.01 and r['uuid'] not in explicit_ids:byuid.setdefault(r['uuid'],[]).append(r)
 skipped=[]
 for uid,rs in byuid.items():
  t=next((x for x in b.GetTracks() if x.m_Uuid.AsString()==uid),None)
  if not t:continue
  if uid in excluded or t.GetNetname() in USB|SD or all(r['ref'].startswith('TP') for r in rs):
   skipped.extend(dict(r,reason='Retained controlled geometry' if t.GetNetname() in USB|SD else 'Clearance-constrained approach; reviewed individually') for r in rs);continue
  old=describe(t,b);a,z=map(pcbnew.ToMM,[t.GetStart(),t.GetEnd()]);axis=rs[0]['axis']
  pts=[a,z]
  for i in range(2):
   pads=contacts(b,t,pts[i]);candidates=sorted(pads,key=lambda p:math.dist(pcbnew.ToMM(p.GetPosition()),pts[i]))
   if candidates:pts[i]=pcbnew.ToMM(candidates[0].GetPosition())
  a,z=pts;dx=z[0]-a[0];dy=z[1]-a[1];sx=1 if dx>=0 else -1;sy=1 if dy>=0 else -1
  # Horizontal and vertical normal leads with one 45-degree transition.
  if axis=='H' and abs(dx)>=abs(dy)+.15:
   run=(abs(dx)-abs(dy))/2 if contacts(b,t,pts[0]) and contacts(b,t,pts[1]) else abs(dx)-abs(dy) if contacts(b,t,pts[0]) else 0;points=[a,(a[0]+sx*run,a[1]),(a[0]+sx*(run+abs(dy)),z[1]),z]
  elif axis=='V' and abs(dy)>=abs(dx)+.15:
   run=(abs(dy)-abs(dx))/2 if contacts(b,t,pts[0]) and contacts(b,t,pts[1]) else abs(dy)-abs(dx) if contacts(b,t,pts[0]) else 0;points=[a,(a[0],a[1]+sy*run),(z[0],a[1]+sy*(run+abs(dx))),z]
  else:
   skipped.extend(dict(r,reason='Short escape requires adjacent segment cleanup') for r in rs);continue
  removed_objects.append(t);b.Remove(t);ids=add(t.GetNetname(),b.GetLayerName(t.GetLayer()),pcbnew.ToMM(t.GetWidth()),points)
  changes.append(dict(reason='Center axial pad approach',pads=[r['ref']+'.'+r['pad'] for r in rs],original=[uid],result=ids))
 # Remaining non-45-degree power/protection lead segments get one orthogonal
 # lead and one 45-degree turn; their original endpoints are retained.
 for t in list(b.GetTracks()):
  if t.GetClass()!='PCB_TRACK' or t.GetNetname() in USB|SD or t.m_Uuid.AsString()=='a404b5f3-5df3-466d-9603-f251ff312b0a':continue
  a,z=map(pcbnew.ToMM,[t.GetStart(),t.GetEnd()]);dx=z[0]-a[0];dy=z[1]-a[1];sx=1 if dx>0 else -1;sy=1 if dy>0 else -1
  if min(abs(dx),abs(dy))<1e-5 or abs(abs(dx)-abs(dy))<1e-5 or math.hypot(dx,dy)<.15:continue
  if abs(dx)>abs(dy):points=[a,(z[0]-sx*abs(dy),a[1]),z]
  else:points=[a,(a[0],z[1]-sy*abs(dx)),z]
  uid=t.m_Uuid.AsString();net=t.GetNetname();layer=b.GetLayerName(t.GetLayer());width=pcbnew.ToMM(t.GetWidth());removed_objects.append(t);b.Remove(t);new=add(net,layer,width,points)
  changes.append(dict(reason='Replace an oblique pad/via lead with orthogonal and 45-degree segments',original=[uid],result=new))
 # A tiny segment entirely inside a same-net pad/via adds no connection.
 tiny_removed=[]
 vias=[t for t in b.GetTracks() if t.GetClass()=='PCB_VIA']
 for t in list(b.GetTracks()):
  if t.GetClass()!='PCB_TRACK' or t.GetLength()>=150000 or t.GetNetname() in USB|SD:continue
  a,z=map(pcbnew.ToMM,[t.GetStart(),t.GetEnd()])
  covered=any(p.HitTest(vec(a)) and p.HitTest(vec(z)) for p in contacts(b,t,a))
  covered=covered or any(v.GetNetCode()==t.GetNetCode() and max(math.dist(a,pcbnew.ToMM(v.GetPosition())),math.dist(z,pcbnew.ToMM(v.GetPosition())))<pcbnew.ToMM(v.GetWidth(t.GetLayer()))/2-.005 for v in vias)
  if covered:
   uid=t.m_Uuid.AsString();tiny_removed.append(uid);changes.append(dict(reason='Remove a tiny redundant segment inside same-net pad/via copper',original=[uid],result=[]));removed_objects.append(t);b.Remove(t)
 return dict(before=before,after=axial_entries(b),changes=changes,exceptions=skipped)
