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
check('23 unique print models',len(shapes)==23,len(shapes))
native=O/'prototype-fixture-v4.FCStd';doc=App.openDocument(str(native))
objects={o.Label.replace(' ','_'):o.Shape for o in doc.Objects if o.TypeId=='Part::Feature'}
check('native solids valid',all(s.isValid() and len(s.Solids)==1 for s in objects.values()),len(objects))
with zipfile.ZipFile(native) as f:
 views=ET.fromstring(f.read('GuiDocument.xml')).find('ViewProviderData')
 check('GUI metadata covers all objects',int(views.attrib['Count'])==len(views)==len(doc.Objects))
 check('GUI property counts',all(int(p.attrib['Count'])==len(p) for p in views.iter('Properties')))
assembly=Part.read(str(O/'assembly-reference.step'))
check('assembly STEP matches native solids',assembly.isValid() and len(assembly.Solids)==len(objects),len(assembly.Solids))
fixtures={n:s for n,s in objects.items() if n.startswith(('Side_rail_','crossbar_','Cradle_','Side_riser_','Bench_')) or n=='Controller_carrier'}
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
minimum=min(p[2] for p in G['positions_mm'])
for n,s in fixtures.items():
 if n.startswith(('Side_rail_','crossbar_','Bench_')) or n=='Controller_carrier':check(n+' below all acoustic planes',s.BoundBox.ZMax<minimum)
for i,q in enumerate(G['positions_mm']):
 row=rows[i];j=i+1;z=q[2];cradle=objects['Cradle_'+str(j)]
 check(str(j)+' exact assessed nominal coordinates',all(abs(float(row[k])-q[a])<1e-9 for a,k in enumerate(['port_x_mm','port_y_mm','port_z_mm'])))
 check(str(j)+' channel preserved',row['controller_port']==C['cables'][i]['controller_port'])
 board=objects['Microphone_board_'+str(j)];bores=[f for f in board.Faces if isinstance(f.Surface,Part.Cylinder) and abs(f.Surface.Radius-.4)<1e-6]
 check(str(j)+' exported bore exists',len(bores)==1)
 bb=bores[0].BoundBox;center=V((bb.XMin+bb.XMax)/2,(bb.YMin+bb.YMax)/2,bb.ZMax)
 check(str(j)+' actual exported bore center',(center-V(*q)).Length<1e-6)
 check(str(j)+' entire printed cradle below PCB acoustic face',cradle.BoundBox.ZMax<=z-1.599)
 check(str(j)+' side riser ends 21mm below acoustic plane',abs(objects['Side_riser_'+str(j)].BoundBox.ZMax-(z-21))<1e-6)
 # Actual component courtyards, not carved whole-board proxies, bound all bodies.
 for c in snapshot['components']:
  (x0,x1),(y0,y1)=c['bounds_xy_mm']
  envelope=placed(i,rect(x0,y0,1.6,x1-x0,y1-y0,c['height_mm']))
  for n,s in fixtures.items():clear(n+' clear courtyard '+str(j)+' '+c['reference'],s,envelope)
 for x,y,r,inner in [(4,25,1.9,1.),(4,30,2.,1.2),(26,30,2.,1.2)]:
  patch=cyl(x,y,1.599,r,.002).cut(cyl(x,y,1.598,inner,.004))
  contact=cradle.common(placed(i,patch)).Volume;expected=math.pi*(r*r-inner*inner)*.001
  check(str(j)+' three component-face seats '+str((x,y)),abs(contact-expected)<.00005,contact)
 # M2x10 from acoustic face; nuts load their side-entry slot roofs.
 for x in (4,26):
  p=point(i,x,30,z);head=z+.5;tip=head-10;nut_bottom=z-8
  check(str(j)+' M2 nut protrusion >=1mm',nut_bottom-tip>=1,nut_bottom-tip)
  addfast(str(j)+'_M2shaft_'+str(x),cyl(p.x,p.y,tip,1,10))
  addfast(str(j)+'_M2head_'+str(x),cyl(p.x,p.y,head,2,2))
  addfast(str(j)+'_M2washer_'+str(x),cyl(p.x,p.y,z,2,.5).cut(cyl(p.x,p.y,z-.01,1.15,.52)))
  addfast(str(j)+'_M2nut_'+str(x),placed(i,hexnut(x,30,6.4,4,1.6,2.2)))
  # Verify a real nut can slide through the side passage, not only sit inside.
  for yy in (30,32,34,36):clear(str(j)+' nut insertion '+str((x,yy)),cradle,placed(i,hexnut(x,yy,6.4,4,1.6,2.2)))
 x=P['dock_x_mm_by_station'][i];half=P['dock_half_span_mm_by_station'][i];ys=[q[1]-half,q[1]+half]
 L=float(row['station_M3_screw_length_mm']);pad=float(row['station_head_pad_mm']);head=z-16.5+pad;tip=head-L
 check(str(j)+' M3 locknut protrusion >=1.5mm',P['frame_bottom_z_mm']-.5-4-tip>=1.4999)
 for y in ys:
  n=str(j)+'_mount_'+str(y)
  addfast(n+'_shaft',cyl(x,y,tip,1.5,L));addfast(n+'_head',cyl(x,y,head,3,3))
  addfast(n+'_locknut',hexnut(x,y,P['frame_bottom_z_mm']-.5-4,5.5,4,3.2))
  for wz in (head-.5,P['frame_bottom_z_mm']-.5):addfast(n+'_washer_'+str(wz),cyl(x,y,wz,3.5,.5).cut(cyl(x,y,wz-.01,1.7,.52)))
 # Two through-slots in the outboard crosspiece for gentle cable retention.
 for yy in (q[1]-3,q[1]+3):clear(str(j)+' tether slot '+str(yy),cradle,rect(x-1.2,yy-1.3,z-21.1,2.4,2.6,4.2))
# Fine-tip access to the clock/data, ground and rail probe contacts from below.
for i,q in enumerate(G['positions_mm']):
 for ref,x,y in [('TP1_CLOCK',10.95,23.85),('TP2_DATA',10.95,22.15),('TP5_GND',10.95,23.),('TP3_1V8',12.048,18.15),('TP6_GND',10.8,18.15)]:
  p=point(i,x,y,q[2]-1.601)
  probe=cyl(p.x,p.y,p.z-20,.3,20)
  for n,s in fixtures.items():clear(str(i+1)+' '+ref+' 20mm fine-tip approach clear '+n,probe,s)
# Crossbar joints; upper crossbars sit on the bank-frame end tabs.
F=P['frame_bottom_z_mm'];T=P['frame_thickness_mm'];CB=P['crossbar_thickness_mm'];E=P['crossbar_y_mm']
for y in (-E,E):
 for x in (-97,-83,83,97):
  head=F+T+CB+.5;n='cross_'+str((x,y))
  addfast(n+'_shaft',cyl(x,y,head-20,1.5,20));addfast(n+'_head',cyl(x,y,head,3,3));addfast(n+'_nut',hexnut(x,y,F-.5-4,5.5,4,3.2))
  for wz in (head-.5,F-.5):addfast(n+'_washer_'+str(wz),cyl(x,y,wz,3.5,.5).cut(cyl(x,y,wz-.01,1.7,.52)))
x,y,z=G['controller_bottom_face_xyz_mm'];CT=P['controller_carrier_top_z_mm'];CD=P['controller_carrier_thickness_mm']
for k,(dx,dy) in enumerate([(-41,42),(40.5,42),(-20,-42)]):
 head=z-2.1;px=x+dx;py=y+dy;n='controller_'+str(k)
 addfast(n+'_shaft',cyl(px,py,head,1.5,16));addfast(n+'_head',cyl(px,py,head-3,3,3));addfast(n+'_nut',hexnut(px,py,CT+.5,5.5,4,3.2))
 for wz in (head,CT):addfast(n+'_washer_'+str(wz),cyl(px,py,wz,3.5,.5).cut(cyl(px,py,wz-.01,1.7,.52)))
 check(n+' locknut protrusion >=1mm',head+16-(CT+.5+4)>=1)
for j,(x,y) in enumerate([(-108,-E),(108,-E),(0,E)]):
 # Front rods clamp the bank AND crossbar; rear rod clamps the crossbar alone.
 frame_lower=F-.5 if j<2 else F+T-.5
 for tag,wz in [('carrier_upper',CT),('carrier_lower',CT-CD-.5),('frame_upper',F+T+CB),('frame_lower',frame_lower)]:
  addfast('M4washer_'+str(j)+tag,cyl(x,y,wz,4.5,.5).cut(cyl(x,y,wz-.01,2.3,.52)))
  nz=wz+.5 if tag.endswith('upper') else wz-3.2
  addfast('M4nut_'+str(j)+tag,hexnut(x,y,nz,7,3.2,4.3))
 addfast('M4footnut_'+str(j),hexnut(x,y,P['ground_z_mm']+P['foot_height_mm']-3.5,7,3.2,4.3))
# All fasteners/metal also clear the screened cable paths.
for i,route in enumerate(C['cables']):
 v=route['polyline_xyz_mm']
 for k in range(len(v)-1):
  start,end=V(*v[k]),V(*v[k+1]);r=6 if k in (0,len(v)-2) else 3;d=end-start
  tube=Part.makeCylinder(r,d.Length,start,d).fuse(Part.makeSphere(r,start)).fuse(Part.makeSphere(r,end))
  for n,s in metal.items():clear(n+' clears cable '+str((i,k)),s,tube)
  for n,s in fasteners.items():clear(n+' clears cable '+str((i,k)),s,tube)
REPORT['verification_script_sha256']=hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
REPORT['artifact_sha256']={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(O.iterdir()) if p.suffix in {'.stl','.step','.FCStd','.csv'}}
REPORT['source_builder_checks']=len(A['checks']);REPORT['hardware_envelopes_checked']=len(fasteners)
(O/'independent-readback-checks.json').write_text(json.dumps(REPORT,indent=2)+'\n');(O/'printability-screen.json').write_text(json.dumps(PRINT,indent=2)+'\n')
print('Passed',len(REPORT['checks']),'independent checks',flush=True)
