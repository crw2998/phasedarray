"""Independent readback of exported solids, print poses, contacts and hardware.

Does not import the builder. CAD screens do not qualify print accuracy, flex,
adhesion, acoustics, actual cable boots, or printer toolpaths.
"""
from pathlib import Path
import csv, hashlib, json, math, zipfile
import xml.etree.ElementTree as ET
import FreeCAD as App
import Part, Mesh
R=Path(__file__).resolve().parent;O=R/'output';V=App.Vector
P=json.loads((R/'parameters.json').read_text())
G=json.loads((R/P['geometry_file']).read_text())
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
check('builder digest current',A['builder_sha256']==hashlib.sha256((R/'build_fixture.py').read_bytes()).hexdigest())
check('parameters digest current',A['parameters_sha256']==hashlib.sha256((R/'parameters.json').read_bytes()).hexdigest())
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
check('24 unique print models',len(shapes)==24,len(shapes))
native=O/'prototype-fixture-v3.FCStd';doc=App.openDocument(str(native))
objects={o.Label.replace(' ','_'):o.Shape for o in doc.Objects if o.TypeId=='Part::Feature'}
check('native solids valid',all(s.isValid() and len(s.Solids)==1 for s in objects.values()),len(objects))
with zipfile.ZipFile(native) as f:
 views=ET.fromstring(f.read('GuiDocument.xml')).find('ViewProviderData')
 check('GUI metadata covers all objects',int(views.attrib['Count'])==len(views)==len(doc.Objects))
 check('GUI property counts',all(int(p.attrib['Count'])==len(p) for p in views.iter('Properties')))
assembly=Part.read(str(O/'assembly-reference.step'))
check('assembly STEP matches native solids',assembly.isValid() and len(assembly.Solids)==len(objects),len(assembly.Solids))
fixtures={n:s for n,s in objects.items() if n.startswith(('Bank_','crossbar_','Cartridge_','Tower_','Cable_anchor_','Bench_')) or n=='Controller_carrier'}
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
for i,q in enumerate(G['positions_mm']):
 row=rows[i];j=i+1;z=q[2]
 check('station '+str(j)+' exact assessed coordinates',all(abs(float(row[k])-q[a])<1e-9 for a,k in enumerate(['port_x_mm','port_y_mm','port_z_mm'])))
 check('station '+str(j)+' channel preserved',row['controller_port']==C['cables'][i]['controller_port'])
 board=objects['Microphone_board_'+str(j)]
 check('station '+str(j)+' board acoustic-face Z',abs(board.BoundBox.ZMax-z)<1e-6)
 # The actual exported acoustic bore center, independently recovered from cylinders.
 bores=[f for f in board.Faces if isinstance(f.Surface,Part.Cylinder) and abs(f.Surface.Radius-.4)<1e-6]
 check('station '+str(j)+' acoustic bore exists',len(bores)==1)
 bb=bores[0].BoundBox;center=V((bb.XMin+bb.XMax)/2,(bb.YMin+bb.YMax)/2,bb.ZMax)
 check('station '+str(j)+' exported bore at assessed coordinate',(center-V(*q)).Length<1e-6)
 # All three supports are genuinely present with the prescribed contact areas.
 for x,y,r in [(4,30,2.5),(26,30,2.5),(15,17,1.5)]:
  patch=cyl(x,y,-.001,r,.002)
  if x!=15:patch=patch.cut(cyl(x,y,-.002,1.5,.004))
  contact=objects['Cartridge_'+str(j)].common(placed(i,patch)).Volume
  expected=math.pi*(r*r-(0 if x==15 else 1.5**2))*.001
  check('station '+str(j)+' support '+str((x,y))+' contacts PCB',abs(contact-expected)<.00005,contact)
 # Captured M3 nuts load the 1.4mm roofs, with >=1mm screw protrusion.
 for anchor_flag,points in [(False,[(4,18),(26,18),(15,32)]),(True,[(P['anchor_post_x_mm_by_station'][i],-6),(P['anchor_post_x_mm_by_station'][i],-18)])]:
  tag='anchor' if anchor_flag else 'station';L=float(row[tag+'_M3_screw_length_mm']);pad=float(row[tag+'_head_pad_mm'])
  head=P['frame_bottom_z_mm']+P['frame_thickness_mm']+pad+.5
  tip=head-L;nut_top=z+1.6 if anchor_flag else z+5.6
  check(str(j)+' '+tag+' M3 full nut and >=1mm protrusion',nut_top-2.4-tip>=1,(nut_top-2.4-tip))
  for k,(x,y) in enumerate(points):
   p=point(i,x,y,tip);n=str(j)+'_'+tag+'_'+str(k)
   addfast(n+'_shaft',cyl(p.x,p.y,tip,1.5,L))
   addfast(n+'_head',cyl(p.x,p.y,head,3,3))
   addfast(n+'_washer',cyl(p.x,p.y,head-.5,3.5,.5).cut(cyl(p.x,p.y,head-.51,1.7,.52)))
   # Preserve nut orientation in the board frame, not a generic world hex.
   local=hexnut(x,y,z-nut_top,5.5,2.4,3.2)
   addfast(n+'_nut',placed(i,local))
 for x in (4,26):
  # M2x10, 0.5mm washer, maximum 4mm head/washer OD per PCB notes.
  p=point(i,x,30,z-2.1);tip=z-2.1+10;nut_top=z+6.75
  check(str(j)+' M2x10 >=1mm protrusion',tip-nut_top>=1,tip-nut_top)
  addfast(str(j)+'_M2shaft_'+str(x),cyl(p.x,p.y,z-2.1,1,10))
  addfast(str(j)+'_M2head_'+str(x),cyl(p.x,p.y,z-4.1,2,2))
  addfast(str(j)+'_M2washer_'+str(x),cyl(p.x,p.y,z-2.1,2,.5).cut(cyl(p.x,p.y,z-2.11,1.15,.52)))
  addfast(str(j)+'_M2nut_'+str(x),placed(i,hexnut(x,30,-6.75,4,1.6,2.2)))
 # The two inverted-U cable tie passages are open along all three legs.
 a=shapes['station-'+str(j)+'-cable-anchor']
 for y in (10,14):
  for x in (6.06,19.06):clear(str(j)+' tie vertical '+str((x,y)),a,rect(x-1.2,y-1.3,-.1,2.4,2.6,4.2))
  clear(str(j)+' tie transverse '+str(y),a,rect(4.82,y-1.3,2.21,15.48,2.6,1.89))
# Crossbar interfaces are all doubled, with two dowels and two screws per end.
for y in (-P['crossbar_y_mm'],P['crossbar_y_mm']):
 for x in (-97,-83,83,97):
  n='cross_'+str((x,y));head=P['frame_bottom_z_mm']+P['frame_thickness_mm']+P['crossbar_thickness_mm']+.5
  addfast(n+'_shaft',cyl(x,y,head-20,1.5,20));addfast(n+'_head',cyl(x,y,head,3,3))
  addfast(n+'_locknut',hexnut(x,y,P['frame_bottom_z_mm']-.5-4,5.5,4,3.2))
  for wz in (head-.5,P['frame_bottom_z_mm']-.5):
   addfast(n+'_washer_'+str(wz),cyl(x,y,wz,3.5,.5).cut(cyl(x,y,wz-.01,1.7,.52)))
# Controller H4 deliberately has no support; fasteners modeled at H1,H2,H3 only.
x,y,z=G['controller_bottom_face_xyz_mm']
for k,(dx,dy) in enumerate([(-41,42),(40.5,42),(-20,-42)]):
 head=z-2.1;px=x+dx;py=y+dy;n='controller_'+str(k)
 addfast(n+'_shaft',cyl(px,py,head,1.5,20));addfast(n+'_head',cyl(px,py,head-3,3,3))
 addfast(n+'_locknut',hexnut(px,py,P['controller_carrier_top_z_mm']+.5,5.5,4,3.2))
 for wz in (head,P['controller_carrier_top_z_mm']):
  addfast(n+'_washer_'+str(wz),cyl(px,py,wz,3.5,.5).cut(cyl(px,py,wz-.01,1.7,.52)))
 check(n+' engages locknut >=1mm',head+20-(P['controller_carrier_top_z_mm']+.5+4)>=1)
# M4 support nuts and max9mm OD washers: three feet, carrier and upper frame.
for j,(x,y) in enumerate([(-108,-P['crossbar_y_mm']),(108,-P['crossbar_y_mm']),(0,P['crossbar_y_mm'])]):
 for label,z in [('carrier_top',-14.5),('carrier_bottom',-22.7),('frame_top',57.5),('frame_bottom',48.3),('foot',P['ground_z_mm']+P['foot_height_mm']-3.5)]:
  addfast('M4_'+str(j)+'_'+label,hexnut(x,y,z,7,3.2,4.3))
 for z in (-15,-19.5,57,51.5):
  addfast('M4washer_'+str((j,z)),cyl(x,y,z,4.5,.5).cut(cyl(x,y,z-.01,2.3,.52)))
# Bare stand rods also clear each screened cable capsule (ignored by the builder).
for i,route in enumerate(C['cables']):
 v=route['polyline_xyz_mm']
 for k in range(3):
  start,end=V(*v[k]),V(*v[k+1]);r=3 if k==1 else 6;d=end-start
  tube=Part.makeCylinder(r,d.Length,start,d).fuse(Part.makeSphere(r,start)).fuse(Part.makeSphere(r,end))
  for n,s in metal.items():clear(n+' clears cable '+str((i,k)),s,tube)
  for n,s in fasteners.items():clear(n+' clears cable '+str((i,k)),s,tube)
REPORT['verification_script_sha256']=hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
REPORT['artifact_sha256']={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(O.iterdir()) if p.suffix in {'.stl','.step','.FCStd','.csv'}}
REPORT['source_builder_checks']=len(A['checks']);REPORT['hardware_envelopes_checked']=len(fasteners)
(O/'independent-readback-checks.json').write_text(json.dumps(REPORT,indent=2)+'\n')
(O/'printability-screen.json').write_text(json.dumps(PRINT,indent=2)+'\n')
print('Passed',len(REPORT['checks']),'independent checks',flush=True)
