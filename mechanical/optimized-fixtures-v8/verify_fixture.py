"""Independent readback of exported solids, print poses, contacts and hardware.

Does not import the builder. CAD screens do not qualify print accuracy, flex,
adhesion, acoustics, actual cable boots, or printer toolpaths.
"""
from pathlib import Path
import csv, hashlib, json, math, zipfile
import xml.etree.ElementTree as ET
import FreeCAD as App
import Part, Mesh
from fixture_config import ROOT as R,OUT as O,P,G,SOURCE,LAYOUT
V=App.Vector
C=json.loads((R/P['cables_file']).read_text())
A=json.loads((O/'validation.json').read_text())
REPORT={'checks':[],'limitations':['Readback uses separate coordinate algebra; conservative electronics/cable dimensions are shared inputs.','No slicer, measured printer tolerances, structural analysis or acoustic scattering model.']}
PRINT={'qualification':'Downward CAD faces and bed areas; roof bounds are not unsupported extrusion spans. Slicer and physical qualification pending.','parts':{}}
def check(n,ok,detail=None):
 REPORT['checks'].append({'check':n,'passed':bool(ok),'detail':detail})
 if not ok:raise AssertionError((n,detail))
def cyl(x,y,z,r,h):return Part.makeCylinder(r,h,V(x,y,z))
def rect(x,y,z,dx,dy,dz):return Part.makeBox(dx,dy,dz,V(x,y,z))
def hexnut(x,y,z,af,h,bore):
 r=af/math.sqrt(3);p=[V(x+r*math.cos(math.radians(30+60*i)),y+r*math.sin(math.radians(30+60*i)),z) for i in range(6)]
 return Part.Face(Part.makePolygon(p+[p[0]])).extrude(V(0,0,h)).cut(cyl(x,y,z-.01,bore/2,h+.02))
def clear(n,a,b):
 if not a.BoundBox.intersect(b.BoundBox):return
 volume=a.common(b).Volume;check(n,volume<1e-5,round(volume,7))
def point(i,x,y,z):
 q=G['positions_mm'][i];b=math.radians(G['module_yaw_deg'][i]);co,si=math.cos(b),math.sin(b)
 return V(q[0]+co*(x-14.68)+si*(y-23),q[1]+si*(x-14.68)-co*(y-23),z)
def placed(i,s):
 # Matrix columns are local +X,+Y,+Z, with +Z toward the component face.
 b=math.radians(G['module_yaw_deg'][i]);co,si=math.cos(b),math.sin(b);m=App.Matrix()
 m.A11=co;m.A12=si;m.A21=si;m.A22=-co;m.A33=-1
 p=point(i,0,0,G['positions_mm'][i][2]);m.A14=p.x;m.A24=p.y;m.A34=p.z
 result=s.copy();result.Placement=App.Placement(m).multiply(result.Placement)
 return result
check('builder digest current',A['builder_sha256']==hashlib.sha256((SOURCE/'build_fixture.py').read_bytes()).hexdigest())
check('parameters digest current',A['parameters_sha256']==hashlib.sha256((R/'parameters.json').read_bytes()).hexdigest())
for k,digest in A['shared_source_sha256'].items():check(k+' source digest current',digest==hashlib.sha256((SOURCE/k).read_bytes()).hexdigest())
for k,digest in A['input_sha256'].items():check(k+' digest current',digest==hashlib.sha256((R/P[k]).read_bytes()).hexdigest())
shapes={}
for path in sorted(O.glob('*.stl')):
 name=path.stem;m=Mesh.Mesh(str(path));s=Part.read(str(path.with_suffix('.step')));shapes[name]=s
 check(name+' STL manifold',m.isSolid() and not m.hasNonManifolds() and not m.hasSelfIntersections())
 check(name+' STEP valid single solid',s.isValid() and len(s.Solids)==1)
 check(name+' print bed Z0',abs(s.BoundBox.ZMin)<1e-6)
 check(name+' bed envelope',max(s.BoundBox.XLength,s.BoundBox.YLength,s.BoundBox.ZLength)<=P['printer_max_part_bounds_mm'])
 check(name+' mesh/STEP bounds agree',max(abs(getattr(m.BoundBox,k)-getattr(s.BoundBox,k)) for k in ('XMin','XMax','YMin','YMax','ZMin','ZMax'))<.061)
 bed=0;roofs=[]
 for f in s.Faces:
  n=f.normalAt(0,0);bb=f.BoundBox
  if n.z<-.95 and abs(bb.ZMin)<1e-6 and abs(bb.ZMax)<1e-6:bed+=f.Area
  if n.z<-.7072 and bb.ZMin>.2:roofs.append({'z_min_mm':round(bb.ZMin,4),'area_mm2':round(f.Area,3),'bounds_xy_mm':[round(bb.XLength,3),round(bb.YLength,3)]})
 check(name+' bed contact >20mm2',bed>20,round(bed,3))
 PRINT['parts'][name]={'bed_contact_mm2':round(bed,3),'elevated_downward_faces':roofs}
 print('Readback',name,flush=True)
check('16 unique print models including two separate coupons',len(shapes)==16,len(shapes))
native=O/P['native_filename'];print('Opening native assembly',flush=True);doc=App.openDocument(str(native));print('Native opened',flush=True)
objects={o.Label.replace(' ','_'):o.Shape for o in doc.Objects if o.TypeId=='Part::Feature'}
check('native solids valid',all(s.isValid() and len(s.Solids)==1 for s in objects.values()),len(objects))
with zipfile.ZipFile(native) as f:
 views=ET.fromstring(f.read('GuiDocument.xml')).find('ViewProviderData')
 check('GUI metadata covers all objects',int(views.attrib['Count'])==len(views)==len(doc.Objects))
 check('GUI property counts',all(int(p.attrib['Count'])==len(p) for p in views.iter('Properties')))
assembly=Part.read(str(O/'assembly-reference.step'))
check('assembly STEP matches native solids',assembly.isValid() and len(assembly.Solids)==len(objects),len(assembly.Solids))
fixtures={n:s for n,s in objects.items() if n.startswith(('Side_rail_','crossbar_','Cradle_','Bench_')) or n=='Controller_carrier'}
electronics={n:s for n,s in objects.items() if n.startswith(('Microphone_board_','Module_RJ45_','MEMS_')) or n=='Controller_board'}
metal={n:s for n,s in objects.items() if n.startswith('Metal_')}
for n,s in metal.items():
 for k,t in fixtures.items():clear(n+' clears '+k,s,t)
 for k,t in electronics.items():clear(n+' clears '+k,s,t)
# Screws: nominal cylindrical shank; socket heads, washers, and hex nut bodies.
fasteners={}
def addfast(n,s):
 fasteners[n]=s
 for k,t in fixtures.items():clear(n+' clear fixture '+k,s,t)
 for k,t in electronics.items():clear(n+' clear electronics '+k,s,t)
 for k,t in metal.items():clear(n+' clear dowel '+k,s,t)
with (O/'nominal-microphone-coordinates.csv').open() as f:rows=list(csv.DictReader(f))
snapshot=json.loads((R/P['component_courtyards_file']).read_text())
check('component snapshot tied to reviewed module',snapshot['source_board_sha256']==A['source_board_sha256']['module'])
# Through holes are intentional interruptions of a centerline sample. Check
# continuous material in the frame web around intentional screw/probe bores.
frame_voids=[]
F=P['frame_bottom_z_mm'];T=P['frame_thickness_mm'];E=P['crossbar_y_mm']
# Separate restatement of the v8 parametric frame layout (not imported from the builder).
OX=P['brace_outer_x_mm'];XS=(-(OX-11),-(OX-25),OX-25,OX-11);XK=(-(OX-17),-(OX-32),OX-32,OX-17)
for i in range(8):
 for xx,yy in P['tower_bolt_local_xy_by_station'][i]:
  pp=point(i,xx,yy,0);frame_voids.append(cyl(pp.x,pp.y,F-.2,1.701,T+.4))
for yy in (-E,E):
 for xx in XS:frame_voids.append(cyl(xx,yy,F-.2,1.701,T+.4))
for xx in (-OX,OX):frame_voids.append(cyl(xx,-E,F-.2,2.301,T+.4))
frame_voids.append(cyl(0,E,F-.2,5.001,T+.4))
for i,q in enumerate(G['positions_mm']):
 if q[2]>P['probe_access_max_mic_z_mm']:continue
 for xx,yy in ((10.95,23.85),(10.95,22.15),(10.95,23),(12.048,18.15),(10.8,18.15)):
  pp=point(i,xx,yy,0);frame_voids.append(cyl(pp.x,pp.y,F-.2,P['probe_access_bore_diameter_mm']/2+.001,T+.4))
frame_voids=Part.Compound(frame_voids)
minimum=min(p[2] for p in G['positions_mm'])
for n,s in fixtures.items():
 if n.startswith(('Side_rail_','crossbar_','Bench_')) or n=='Controller_carrier':check(n+' below all acoustic planes',s.BoundBox.ZMax<minimum)
for i,q in enumerate(G['positions_mm']):
 print('Verifying station',i+1,flush=True)
 row=rows[i];j=i+1;z=q[2];cradle=objects['Cradle_'+str(j)]
 check(str(j)+' exact assessed nominal coordinates',all(abs(float(row[k])-q[a])<1e-9 for a,k in enumerate(['port_x_mm','port_y_mm','port_z_mm'])))
 check(str(j)+' channel preserved',row['controller_port']==C['cables'][i]['controller_port'])
 board=objects['Microphone_board_'+str(j)];bores=[f for f in board.Faces if isinstance(f.Surface,Part.Cylinder) and abs(f.Surface.Radius-.4)<1e-6]
 check(str(j)+' exported bore exists',len(bores)==1)
 bb=bores[0].BoundBox;center=V((bb.XMin+bb.XMax)/2,(bb.YMin+bb.YMax)/2,bb.ZMax)
 check(str(j)+' actual exported bore center',(center-V(*q)).Length<1e-6)
 check(str(j)+' printed edge stops below acoustic face',cradle.BoundBox.ZMax<=z-.249)
 check(str(j)+' tower starts directly on frame',abs(cradle.BoundBox.ZMin-(P['frame_bottom_z_mm']+P['frame_thickness_mm']))<1e-6)
 # Actual component courtyards, not carved whole-board proxies, bound all bodies.
 for c in snapshot['components']:
  (x0,x1),(y0,y1)=c['bounds_xy_mm']
  envelope=placed(i,rect(x0,y0,1.6,x1-x0,y1-y0,c['height_mm']))
  for n,s in fixtures.items():clear(n+' clear courtyard '+str(j)+' '+c['reference'],s,envelope)
 for x,y,r,inner in [(4,25,1.9,1.),(4,30,2.,1.2),(26,30,2.,1.2)]:
  patch=cyl(x,y,1.599,r,.002).cut(cyl(x,y,1.598,inner,.004))
  contact=cradle.common(placed(i,patch)).Volume;expected=math.pi*(r*r-inner*inner)*.001
  check(str(j)+' three component-face seats '+str((x,y)),abs(contact-expected)<.00005,contact)
 check(str(j)+' H2 has no fourth Z seating contact',cradle.common(placed(i,cyl(26,25,1.599,2,.002))).Volume<1e-8)
 # M2x10 from acoustic face; nuts load their side-entry slot roofs.
 for x in (4,26):
  p=point(i,x,30,z);head=z;tip=head-10;nut_bottom=z-8
  check(str(j)+' M2 nut protrusion >=1mm',nut_bottom-tip>=1,nut_bottom-tip)
  addfast(str(j)+'_M2shaft_'+str(x),cyl(p.x,p.y,tip,1,10))
  addfast(str(j)+'_M2head_'+str(x),cyl(p.x,p.y,head,2,2))
  addfast(str(j)+'_M2nut_'+str(x),placed(i,hexnut(x,30,6.4,4,1.6,2.2)))
  # Verify a real nut can slide through the side passage, not only sit inside.
  for yy in (30,32,34,36):clear(str(j)+' nut insertion '+str((x,yy)),cradle,placed(i,hexnut(x,yy,6.4,4,1.6,2.2)))
 # Two M3x20 screws upward from below the supported brace; locknuts above
 # the tower foot. No long station screw or separate side riser remains.
 F=P['frame_bottom_z_mm'];T=P['frame_thickness_mm'];head=F-.5;tip=head+20
 check(str(j)+' tower M3 locking engagement >=1.5mm',tip-(F+T+4.5+4)>=1.4999)
 for xx,yy in P['tower_bolt_local_xy_by_station'][i]:
  p=point(i,xx,yy,0);n=str(j)+'_tower_'+str((xx,yy))
  addfast(n+'_shaft',cyl(p.x,p.y,head,1.5,20));addfast(n+'_head',cyl(p.x,p.y,head-3,3,3))
  addfast(n+'_locknut',hexnut(p.x,p.y,F+T+4.5,5.5,4,3.2))
  for wz in (head,F+T+4):addfast(n+'_washer_'+str(wz),cyl(p.x,p.y,wz,3.5,.5).cut(cyl(p.x,p.y,wz-.01,1.7,.52)))
 # Foot slots; no upper cable anchor or cantilevered microphone support.
 for xx in (10,20):clear(str(j)+' tether slot '+str(xx),cradle,placed(i,rect(xx-1.2,28.7,z-(F+T)-4.1,2.4,2.6,4.2)))
 # Recover the actual support locations with separate transform algebra. For
 # every contact there is a continuous vertical material column to its foot.
 # Clamp bores occupy the middle, so use surrounding side-wall points.
 for xx,yy in [(4,25),(4,30),(26,30)]:
  for dx in (-2.65,2.65):
   p=point(i,xx+dx,yy,F+T+3.9);h=z-4.61-p.z
   sample=cyl(p.x,p.y,p.z,.15,h)
   check(str(j)+' continuous vertical support '+str((xx,yy,dx)),sample.cut(cradle).Volume<1e-6)
   keys_x=[point(i,kx,30,0).x for kx in (4,26)];bs=1 if sum(keys_x)/2>P['frame_split_x_mm'] else -1
   frame=objects['Side_rail_right' if bs>0 else 'Side_rail_left'];bearing=cyl(p.x,p.y,F+.1,.15,T-.2)
   check(str(j)+' each seat wall directly bears on frame '+str((xx,yy,dx)),bearing.cut(frame).Volume<1e-6)
 # Both transverse-beam ends meet a longitudinal rail; each support projects
 # onto that beam between its ends, with no cantilever in the main load path.
 support_x=[point(i,xx,30,0).x for xx in (4,26)];side=1 if sum(support_x)/2>P['frame_split_x_mm'] else -1;inner=P['brace_inner_x_by_side_mm'][str(side)];outer=side*P['brace_outer_x_mm'];bank=objects['Side_rail_right' if side>0 else 'Side_rail_left']
 for xx in (4,26):
  p=point(i,xx,30,0)
  check(str(j)+' support between brace endpoints '+str(xx),min(inner,outer)-P['inner_rail_width_mm']/2<=p.x<=max(inner,outer)+P['inner_rail_width_mm']/2)
  for tx in (inner,outer):
   by=p.y+P['beam_slope_by_station'][i]*(tx-p.x)
   end=rect(tx-2,by-2,F+.1,4,4,T-.2).cut(frame_voids)
   check(str(j)+' brace joined to rail around intentional bores '+str((xx,tx)),end.Volume>15 and end.cut(bank).Volume<1e-6,round(end.Volume,6))
  for tx in (inner+side*2,outer-side*2):
   by=p.y+P['beam_slope_by_station'][i]*(tx-p.x)
   dx,dy=tx-p.x,by-p.y;length=math.hypot(dx,dy);nx,ny=-dy/(2*length),dx/(2*length)
   verts=[V(p.x+nx,p.y+ny,F+.1),V(tx+nx,by+ny,F+.1),V(tx-nx,by-ny,F+.1),V(p.x-nx,p.y-ny,F+.1)]
   beam=Part.Face(Part.makePolygon(verts+[verts[0]])).extrude(V(0,0,T-.2))
   # Printed registration keys stand above the solid beam core.
   beam=beam.cut(frame_voids)
   check(str(j)+' continuous beam core excluding specified through bores '+str((xx,tx)),beam.cut(bank).Volume<1e-6)
# Integral keys have stout 5 mm bodies, no separately purchased locating pins.
for i in range(8):
 for x in (4,26):
  pp=point(i,x,30,F+T+.01);bank_name='Side_rail_right' if pp.x>P['frame_split_x_mm'] else 'Side_rail_left'
  sample=cyl(pp.x,pp.y,pp.z,2.499,1.78)
  check('station '+str(i+1)+' integral5mm key present '+str(x),sample.cut(objects[bank_name]).Volume<1e-6,sample.cut(objects[bank_name]).Volume)
  check('station '+str(i+1)+' key receiver clearance '+str(x),sample.common(objects['Cradle_'+str(i+1)]).Volume<1e-8)
for yy in (-E,E):
 for xx in XK:
  key=cyl(xx,yy,F+T+.01,2.499,1.78);bank_name='Side_rail_right' if xx>0 else 'Side_rail_left'
  check('crossbar integral key present '+str((xx,yy)),key.cut(objects[bank_name]).Volume<1e-6)
# Rear/left edge stops are broad side contacts; two PCB screws retain every board.
for i,q in enumerate(G['positions_mm']):
 for x,y,dx,dy in [(2.2,34,3.6,1.39),(24.2,34,3.6,1.39),(-1.39,23.2,1.38,3.6)]:
  sample=placed(i,rect(x,y,.3,dx,dy,1.1))
  # Local +Z goes into component side; stops rise above the seating plane.
  check('station '+str(i+1)+' broad edge datum '+str((x,y)),sample.cut(objects['Cradle_'+str(i+1)]).Volume<1e-6)

# Adjacent station towers are separate prints; require actual separation,
# not merely a zero Boolean-intersection volume.
towers=[objects['Cradle_'+str(i+1)] for i in range(8)]
for i,t in enumerate(towers):
 for j,u in enumerate(towers[:i]):
  distance=t.distToShape(u)[0]
  check('tower pair separation >=0.5mm '+str((i+1,j+1)),distance>=.4999,round(distance,4))
# Fine-tip access to the clock/data, ground and rail probe contacts from below.
for i,q in enumerate(G['positions_mm']):
 for ref,x,y in [('TP1_CLOCK',10.95,23.85),('TP2_DATA',10.95,22.15),('TP5_GND',10.95,23.),('TP3_1V8',12.048,18.15),('TP6_GND',10.8,18.15)]:
  p=point(i,x,y,q[2]-1.601)
  probe=cyl(p.x,p.y,p.z-20,.3,20)
  for n,s in fixtures.items():clear(str(i+1)+' '+ref+' 20mm fine-tip approach clear '+n,probe,s)
# Crossbar joints; upper crossbars sit on the bank-frame end tabs.
F=P['frame_bottom_z_mm'];T=P['frame_thickness_mm'];CB=P['crossbar_thickness_mm'];E=P['crossbar_y_mm']
for y in (-E,E):
 for x in XS:
  head=F+T+CB+.5;n='cross_'+str((x,y))
  addfast(n+'_shaft',cyl(x,y,head-20,1.5,20));addfast(n+'_head',cyl(x,y,head,3,3));addfast(n+'_nut',hexnut(x,y,F-.5-4,5.5,4,3.2))
  for wz in (head-.5,F-.5):addfast(n+'_washer_'+str(wz),cyl(x,y,wz,3.5,.5).cut(cyl(x,y,wz-.01,1.7,.52)))
x,y,z=G['controller_bottom_face_xyz_mm'];CT=P['controller_carrier_top_z_mm'];CD=P['controller_carrier_thickness_mm']
L=20  # controller screws share the M3×20 used everywhere else
for k,(dx,dy) in enumerate([(-41,42),(40.5,42),(-20,-42)]):
 head=z-1.6;px=x+dx;py=y+dy;n='controller_'+str(k)
 addfast(n+'_shaft',cyl(px,py,head,1.5,L));addfast(n+'_head',cyl(px,py,head-3,3,3));addfast(n+'_nut',hexnut(px,py,CT+.5,5.5,4,3.2))
 addfast(n+'_carrier_washer',cyl(px,py,CT,3.5,.5).cut(cyl(px,py,CT-.01,1.7,.52)))
 check(n+' locknut protrusion >=1mm',head+L-(CT+.5+4)>=1)
 # Conservative allowances: screw length+.35, PCB thickness-.16, printed
 # controller seat+.30 move the tip upward by .81mm. Radial envelope2.0
 # allows .5mm extra lateral clearance around the1.5mm shank. The tip rises
 # into a relief bored through the frame; it must stay below the frame top.
 worst_tip=head+L+.81
 check(n+' maximum-tip envelope >=1mm below frame top',F+T-worst_tip>=1,F+T-worst_tip)
 tip_envelope=cyl(px,py,F-.01,2.0,max(.01,worst_tip-F+.01))
 for name,shape in fixtures.items():
  if name.startswith(('Side_rail_','crossbar_','Cradle_')):clear(n+' worst-tip allowance clears '+name,tip_envelope,shape)
 minimum_protrusion=head+L-(CT+.5+4)-(.35+.16+.30+.05)
 check(n+' conservative locknut protrusion >=1.5mm',minimum_protrusion>=1.5,minimum_protrusion)
for j,(x,y) in enumerate([(-OX,-E),(OX,-E),(0,E)]):
 # Front rods clamp the bank AND crossbar; rear rod clamps the crossbar alone.
 # M3 rod: DIN 125 M3 washers (OD7 x0.5) and plain DIN 934 M3 nuts (AF5.5 x2.4).
 frame_lower=F-.5 if j<2 else F+T-.5
 for tag,wz in [('carrier_upper',CT),('carrier_lower',CT-CD-.5),('frame_upper',F+T+CB),('frame_lower',frame_lower)]:
  addfast('M3washer_'+str(j)+tag,cyl(x,y,wz,3.5,.5).cut(cyl(x,y,wz-.01,1.6,.52)))
  nz=wz+.5 if tag.endswith('upper') else wz-2.4
  addfast('M3nut_'+str(j)+tag,hexnut(x,y,nz,5.5,2.4,3.2))
 addfast('M3footnut_'+str(j),hexnut(x,y,P['ground_z_mm']+P['foot_height_mm']-2.7,5.5,2.4,3.2))
print('Fastener and support checks complete',flush=True)
# Independently recover cable connector mouths and straight departures from
# the actual operating poses, and recompute each route/slack length.
H=json.loads((R/P['hardware_file']).read_text());cx,cy,cz=G['controller_bottom_face_xyz_mm']
for i,r in enumerate(C['cables']):
 port=r['controller_port'];px,py=H['controller']['port_mouths_xy'][port]
 ctrl=V(cx+px,cy+py,cz-H['controller']['mouth_z_below_bottom_face'])
 mod=point(i,12.56,.5,G['positions_mm'][i][2]-7)
 beta=math.radians(G['module_yaw_deg'][i]);dx,dy=H['controller']['port_departure_directions_xy'][port]
 ends=[ctrl,ctrl+V(dx*20,dy*20,0),mod+V(-math.sin(beta)*20,math.cos(beta)*20,0),mod]
 actual=r['polyline_xyz_mm']
 for name,known,provided in zip(['controller mouth','controller departure','module departure','module mouth'],ends,[actual[0],actual[1],actual[-2],actual[-1]]):
  check(str(i+1)+' cable '+name+' matches operating pose',(known-V(*provided)).Length<1e-6)
 length=sum((V(*a)-V(*b)).Length for a,b in zip(actual,actual[1:]))
 check(str(i+1)+' route length plus20mm slack consistent',abs(length+20-r['route_screen_mm'])<1e-6)
 check(str(i+1)+' screened cable within145mm',length+20<=P['cable_screen_limit_mm'])
# All fasteners/metal also clear the screened cable paths.
for i,route in enumerate(C['cables']):
 v=route['polyline_xyz_mm']
 for k in range(len(v)-1):
  start,end=V(*v[k]),V(*v[k+1]);r=6 if k in (0,len(v)-2) else 3;d=end-start
  tube=Part.makeCylinder(r,d.Length,start,d).fuse(Part.makeSphere(r,start)).fuse(Part.makeSphere(r,end))
  for n,s in metal.items():clear(n+' clears cable '+str((i,k)),s,tube)
  for n,s in fasteners.items():clear(n+' clears cable '+str((i,k)),s,tube)

# All hardware stays outside the expanded antenna volume, including heads
# below the beam (which drive the controller's 17mm displacement).
H=json.loads((R/P['hardware_file']).read_text());ab=H['controller']['antenna_expanded_box_relative_bottom'];cx,cy,cz=G['controller_bottom_face_xyz_mm']
antenna=rect(cx+ab['x'][0],cy+ab['y'][0],cz+ab['z'][0],ab['x'][1]-ab['x'][0],ab['y'][1]-ab['y'][0],ab['z'][1]-ab['z'][0])
for n,s in {**fixtures,**metal,**fasteners}.items():clear(n+' expanded antenna exclusion',s,antenna)
# Nominal screws/dowels must not intersect each other (washers/heads merely
# touch at their seating planes). These pairs were not screened by the builder.
hardware={**metal,**fasteners}
for j,(n,s) in enumerate(hardware.items()):
 for k,t in list(hardware.items())[:j]:clear(n+' hardware pair '+k,s,t)
original=json.loads((R/P['assessed_geometry_file']).read_text())
check('microphone geometry unchanged from assessed layout',G['positions_mm']==original['positions_mm'] and G['module_yaw_deg']==original['module_yaw_deg'])
check('controller raised exactly3mm for cable clearance',all(abs(G['controller_bottom_face_xyz_mm'][k]-original['controller_bottom_face_xyz_mm'][k]-(3 if k==2 else 0))<1e-9 for k in range(3)))

# Check the listening columns against all modeled hardware, other boards and cables.
for i,q in enumerate(G['positions_mm']):
 opening=cyl(q[0],q[1],q[2]+.01,1.5,200)
 for name,s in {**fixtures,**metal,**fasteners,**electronics}.items():clear(name+' upward acoustic clearance '+str(i+1),s,opening)
 for ci,route in enumerate(C['cables']):
  v=route['polyline_xyz_mm']
  for k in range(len(v)-1):
   start,end=V(*v[k]),V(*v[k+1]);r=6 if k in (0,len(v)-2) else 3;d=end-start
   tube=Part.makeCylinder(r,d.Length,start,d).fuse(Part.makeSphere(r,start)).fuse(Part.makeSphere(r,end))
   clear('cable '+str((ci,k))+' upward acoustic clearance '+str(i+1),tube,opening)
# Preserve exact study coordinates and bind the original CSV if present.
source_csv=SOURCE.parents[1]/original['source_coordinates_csv']
if source_csv.exists():
 check('evaluated coordinate CSV hash unchanged',hashlib.sha256(source_csv.read_bytes()).hexdigest()==original['source_coordinates_sha256'])
 source_rows=list(csv.DictReader(source_csv.open()))
 check('evaluated coordinates and channel mapping exact',len(source_rows)==8 and all([float(r[k]) for k in ('x_mm','y_mm','z_mm')]==G['positions_mm'][i] and float(r['board_yaw_deg'])==G['module_yaw_deg'][i] and r['controller_port']==rows[i]['controller_port'] for i,r in enumerate(source_rows)))

REPORT['verification_script_sha256']=hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
REPORT['artifact_sha256']={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(O.iterdir()) if p.suffix in {'.stl','.step','.FCStd','.csv'}}
REPORT['source_builder_checks']=len(A['checks']);REPORT['hardware_envelopes_checked']=len(fasteners)
(O/'independent-readback-checks.json').write_text(json.dumps(REPORT,indent=2)+'\n');(O/'printability-screen.json').write_text(json.dumps(PRINT,indent=2)+'\n')
print('Passed',len(REPORT['checks']),'independent checks',flush=True)
