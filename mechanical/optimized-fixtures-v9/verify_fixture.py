"""Independent readback of exported solids, print poses, contacts and hardware (v9).

Does not import the builder or frame_layout. CAD screens do not qualify print
accuracy, flex, adhesion, acoustics, actual cable boots, or printer toolpaths.
"""
from pathlib import Path
import csv, hashlib, json, math, zipfile, itertools
import xml.etree.ElementTree as ET
import FreeCAD as App
import Part, Mesh
from fixture_config import ROOT as R,OUT as O,P,G,SOURCE,LAYOUT
V=App.Vector
C=json.loads((R/P['cables_file']).read_text())
EP=json.loads((R/'inputs/connector-endpoints.json').read_text())
A=json.loads((O/'validation.json').read_text())
REPORT={'checks':[],'limitations':['Readback uses separate coordinate algebra; conservative electronics/cable dimensions are shared inputs.','No slicer, measured printer tolerances or acoustic scattering model here; stiffness is in stiffness-study.json (beam model).']}
PRINT={'qualification':'Downward CAD faces and bed areas; roof bounds are not unsupported extrusion spans. Slicer G-code review is separate.','parts':{}}
REPORT['removed_v8_checks']={
 'tower key / receiver and crossbar key checks':'v9 has no printed keys: towers and crossbars are one printed part with the frame.',
 'tower M3 screw, washer, locknut envelopes and locking engagement':'the 16 tower screws, 16 locknuts and 32 washers are gone.',
 'crossbar joint screw, washer and locknut envelopes':'the 8 crossbar screws, locknuts and 16 washers are gone (crossbars are integral).',
 'M2 nut protrusion and nut side-passage insertion':'no M2 nuts or nut passages; screws thread into pilots (new engagement checks).',
 'tower pair separation >=0.5 mm':'towers are fused into one solid; replaced by one-solid and seat-column-to-bed checks.',
 'tower starts directly on frame / seat wall bears on bank':'replaced by continuous seat columns from every seat to the print bed.',
 'brace joined to rail / continuous beam core / support between brace endpoints':'v8 slat-and-rail layout is gone; replaced by member-core checks along every v9 frame path.',
 '16 unique print models':'v9 exports 5 STLs (one-piece frame, carrier, foot, two trial-tower cuts).'}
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
# Real-board algebra, restated here (2026-12-01). The D2 board sits component side down, so seen
# from its acoustic face (the seat frame) KiCad (kx, ky) is at (30 - kx, ky); the E7 controller,
# seen from above, has KiCad (kx, ky) at (45 - kx, 47 - ky) from its centre.
HW=json.loads((R/P['hardware_file']).read_text())
def kseat(kx,ky):return (30-kx,ky)
REALPORT=kseat(*HW['module']['acoustic_port_local_xy'])
ORIGIN=tuple(P['module_seat_frame_port_xy_mm']);ASBUILT=tuple(P['as_built_seat_frame_origin_xy_mm'])
def point(i,x,y,z,origin=None):
 q=G['positions_mm'][i];b=math.radians(G['module_yaw_deg'][i]);co,si=math.cos(b),math.sin(b);ox,oy=origin or ORIGIN
 return V(q[0]+co*(x-ox)+si*(y-oy),q[1]+si*(x-ox)-co*(y-oy),z)
def placed(i,s,origin=None):
 # Matrix columns are seat-frame +X,+Y,+Z, with +Z toward the component face.
 b=math.radians(G['module_yaw_deg'][i]);co,si=math.cos(b),math.sin(b);m=App.Matrix()
 m.A11=co;m.A12=si;m.A21=si;m.A22=-co;m.A33=-1
 p=point(i,0,0,G['positions_mm'][i][2],origin);m.A14=p.x;m.A24=p.y;m.A34=p.z
 result=s.copy();result.Placement=App.Placement(m).multiply(result.Placement)
 return result
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
check('builder digest current',A['builder_sha256']==sha(SOURCE/'build_fixture.py'))
check('parameters digest current',A['parameters_sha256']==sha(R/'parameters.json'))
for k,digest in A['shared_source_sha256'].items():check(k+' source digest current',digest==sha(SOURCE/k))
for k,digest in A['input_sha256'].items():check(k+' digest current',digest==sha(R/(P[k] if k in P else 'inputs/connector-endpoints.json')))
BED=256.0;MARGIN=8.0
shapes={}
for path in sorted(O.glob('*.stl')):
 name=path.stem;m=Mesh.Mesh(str(path));s=Part.read(str(path.with_suffix('.step')));shapes[name]=s
 check(name+' STL manifold',m.isSolid() and not m.hasNonManifolds() and not m.hasSelfIntersections())
 check(name+' STEP valid single solid',s.isValid() and len(s.Solids)==1)
 check(name+' print bed Z0',abs(s.BoundBox.ZMin)<1e-6)
 bb=s.BoundBox
 check(name+' fits P2S 256 mm bed with >=8 mm margin',bb.XLength<=BED-2*MARGIN and bb.YLength<=BED-2*MARGIN and bb.ZLength<=BED-MARGIN,[round(bb.XLength,2),round(bb.YLength,2),round(bb.ZLength,2)])
 check(name+' mesh/STEP bounds agree',max(abs(getattr(m.BoundBox,k)-getattr(s.BoundBox,k)) for k in ('XMin','XMax','YMin','YMax','ZMin','ZMax'))<.061)
 bed=0;roofs=[]
 for f in s.Faces:
  n=f.normalAt(0,0);fb=f.BoundBox
  if n.z<-.95 and abs(fb.ZMin)<1e-6 and abs(fb.ZMax)<1e-6:bed+=f.Area
  if n.z<-.7072 and fb.ZMin>.2:roofs.append({'z_min_mm':round(fb.ZMin,4),'area_mm2':round(f.Area,3),'bounds_xy_mm':[round(fb.XLength,3),round(fb.YLength,3)]})
 check(name+' bed contact >20mm2',bed>20,round(bed,3))
 PRINT['parts'][name]={'bed_contact_mm2':round(bed,3),'elevated_downward_faces':roofs,'bounds_mm':[round(bb.XLength,3),round(bb.YLength,3),round(bb.ZLength,3)]}
 print('Readback',name,flush=True)
check('5 unique print models: one-piece frame, carrier, foot, two trial towers',len(shapes)==5 and 'array-frame-one-piece' in shapes,sorted(shapes))
native=O/P['native_filename'];print('Opening native assembly',flush=True);doc=App.openDocument(str(native));print('Native opened',flush=True)
objects={o.Label.replace(' ','_'):o.Shape for o in doc.Objects if o.TypeId=='Part::Feature'}
check('native solids valid',all(s.isValid() and len(s.Solids)==1 for s in objects.values()),len(objects))
with zipfile.ZipFile(native) as f:
 views=ET.fromstring(f.read('GuiDocument.xml')).find('ViewProviderData')
 check('GUI metadata covers all objects',int(views.attrib['Count'])==len(views)==len(doc.Objects))
 check('GUI property counts',all(int(p.attrib['Count'])==len(p) for p in views.iter('Properties')))
assembly=Part.read(str(O/'assembly-reference.step'))
check('assembly STEP matches native solids',assembly.isValid() and len(assembly.Solids)==len(objects),len(assembly.Solids))
fixtures={n:s for n,s in objects.items() if n.startswith(('Array_frame','Bench_')) or n=='Controller_carrier'}
electronics={n:s for n,s in objects.items() if n.startswith(('Microphone_board_','Module_RJ45_','MEMS_','Controller_RJ45_')) or n in ('Controller_board','Controller_USB_C')}
metal={n:s for n,s in objects.items() if n.startswith('Metal_')}
frame=objects['Array_frame']
check('array frame is one printed solid',frame.isValid() and len(frame.Solids)==1)
check('exported frame STL/STEP matches assembled frame volume',abs(shapes['array-frame-one-piece'].Volume-frame.Volume)<1e-3,[shapes['array-frame-one-piece'].Volume,frame.Volume])
for n,s in metal.items():
 for k,t in fixtures.items():clear(n+' clears '+k,s,t)
 for k,t in electronics.items():clear(n+' clears '+k,s,t)
fasteners={}
def addfast(n,s,skip=()):
 fasteners[n]=s
 for k,t in fixtures.items():
  if k not in skip:clear(n+' clear fixture '+k,s,t)
 for k,t in electronics.items():clear(n+' clear electronics '+k,s,t)
 for k,t in metal.items():clear(n+' clear rod '+k,s,t)
with (O/'nominal-microphone-coordinates.csv').open() as f:rows=list(csv.DictReader(f))
snapshot=json.loads((R/P['component_courtyards_file']).read_text())
check('component snapshot tied to reviewed module',snapshot['source_board_sha256']==A['source_board_sha256']['module'])
F=P['frame_bottom_z_mm'];T=P['frame_thickness_mm'];E=P['crossbar_y_mm'];OX=P['brace_outer_x_mm'];DEPTH=P['frame_member_depth_mm']
# Tower-foot top per tower: the member top for tower_feet_full_depth_stations, else v8's level.
FOOTS=[F+DEPTH if i+1 in P.get('tower_feet_full_depth_stations',[]) else F+T+P['tower_base_thickness_mm'] for i in range(8)]
STAND=[(-OX,-E),(OX,-E),(0.,E)]
cx,cy,cz=G['controller_bottom_face_xyz_mm']
CHOLES=HW['controller']['mounting_holes_kicad']
CSCREWS=[(cx+45-kx,cy+47-ky) for kx,ky in CHOLES.values()]
check('controller: four M3 screws on the real H1-H4 holes',len(CSCREWS)==4 and all(abs(HW['controller']['mounting_holes_xy'][k][0]-(45-v[0]))<1e-9 and abs(HW['controller']['mounting_holes_xy'][k][1]-(47-v[1]))<1e-9 for k,v in CHOLES.items()))
check('real acoustic port (MK1 NPTH, KiCad 14.68, 23) mirrored to seat frame (15.32, 23) is the placement origin',max(abs(a-b) for a,b in zip(ORIGIN,REALPORT))<1e-9 and abs(REALPORT[0]-15.32)<1e-9,[ORIGIN,REALPORT])
# The real board's controller labels, independently: J14-J17 (1A-2B) at KiCad x 8.5 are on the real right (+x) edge.
for port,(px,py) in HW['controller']['port_mouths_xy'].items():
 check('controller port '+port+' on the real side ('+('right' if port[0] in '12' else 'left')+')',(px>40) if port[0] in '12' else (px<-40),px)
# The carrier touches the controller only on annular seats around the four holes.
touch=objects['Controller_carrier'].common(rect(cx-60,cy-100,cz,120,200,.01))
pads=cyl(*CSCREWS[0],cz-1,3.2,2).cut(cyl(*CSCREWS[0],cz-2,1.6,4))
for x,y in CSCREWS[1:]:pads=pads.fuse(cyl(x,y,cz-1,3.2,2).cut(cyl(x,y,cz-2,1.6,4)))
check('carrier contacts the controller only on the four hole pads',len(touch.Solids)==4 and touch.cut(pads).Volume<1e-7,len(touch.Solids))
seatcut=cyl(*CSCREWS[0],cz-1,3.001,10)
for x,y in CSCREWS[1:]:seatcut=seatcut.fuse(cyl(x,y,cz-1,3.001,10))
check('carrier plate >=1.5 mm off the controller back face away from the seats',objects['Controller_carrier'].cut(seatcut).BoundBox.ZMin-cz>=1.5,round(objects['Controller_carrier'].cut(seatcut).BoundBox.ZMin-cz,4))
minimum=min(p[2] for p in G['positions_mm'])
for n,s in fixtures.items():
 if n!='Array_frame':check(n+' below all acoustic planes',s.BoundBox.ZMax<minimum)
check('frame below every acoustic face it supports',frame.BoundBox.ZMax<=max(p[2] for p in G['positions_mm'])-.249,frame.BoundBox.ZMax)
# Intentional through-voids, restated independently (rod holes, controller tip
# reliefs, probe bores, tie slots, pilots) for the material-core samples.
voids=[cyl(x,y,F-1,1.701,DEPTH+2) for x,y in STAND]
voids += [cyl(x,y,F-1,P['controller_screw_relief_diameter_mm']/2+.001,P['controller_screw_relief_top_z_mm']-F+1+P['controller_screw_relief_diameter_mm']/2) for x,y in CSCREWS]
for i,q in enumerate(G['positions_mm']):
 if q[2]<=P['probe_access_max_mic_z_mm']:
  for kx,ky in HW['module']['test_pads_kicad'].values():
   pp=point(i,*kseat(kx,ky),0);voids.append(cyl(pp.x,pp.y,F-1,P['probe_access_bore_diameter_mm']/2+.001,q[2]-F))
 for xx in (10,20):voids.append(placed(i,rect(xx-1.3,28.55,q[2]-FOOTS[i]-.2,2.6,2.9,FOOTS[i]-F+1.3)))
def in_void(p):return any(v.isInside(p,1e-6,True) for v in voids if v.BoundBox.isInside(p))
pilot_r=P['m2_pilot_diameter_mm']/2;screw_len=P['m2_screw_length_mm']
for i,q in enumerate(G['positions_mm']):
 print('Verifying station',i+1,flush=True)
 row=rows[i];j=i+1;z=q[2]
 check(str(j)+' exact assessed nominal coordinates',all(abs(float(row[k])-q[a])<1e-9 for a,k in enumerate(['port_x_mm','port_y_mm','port_z_mm'])))
 check(str(j)+' channel: station -> port plan',row['controller_port']==C['cables'][i]['controller_port']==P['station_controller_ports'][i],row['controller_port'])
 board=objects['Microphone_board_'+str(j)];bores=[f for f in board.Faces if isinstance(f.Surface,Part.Cylinder) and abs(f.Surface.Radius-.4)<1e-6]
 check(str(j)+' exported bore exists',len(bores)==1)
 bb=bores[0].BoundBox;center=V((bb.XMin+bb.XMax)/2,(bb.YMin+bb.YMax)/2,bb.ZMax)
 check(str(j)+' actual exported bore center',(center-V(*q)).Length<1e-6)
 # Nothing printed over the board outline or this tower's stop footprint rises
 # above 0.25 mm below the acoustic face (local +z points down, into the board).
 (tx0,ty0),(tx1,ty1)=P['tower_footprint_local_xy_mm']
 cover=placed(i,rect(0,0,-60,30,34,60+.249)).fuse(placed(i,rect(tx0,ty0,-60,tx1-tx0,ty1-ty0,60+.249)))
 check(str(j)+' printed edge stops below acoustic face',frame.common(cover).Volume<1e-6)
 for c in snapshot['components']:
  (x0,x1),(y0,y1)=c['bounds_xy_mm']
  envelope=placed(i,rect(30-x1,y0,1.6,x1-x0,y1-y0,c['height_mm']))   # KiCad bounds mirrored into the seat frame
  for n,s in fixtures.items():clear(n+' clear courtyard '+str(j)+' '+c['reference'],s,envelope)
 for x,y,r,inner in [(4,25,1.9,1.),(4,30,2.,1.2),(26,30,2.,1.2)]:
  patch=cyl(x,y,1.599,r,.002).cut(cyl(x,y,1.598,inner,.004))
  contact=frame.common(placed(i,patch)).Volume;expected=math.pi*(r*r-inner*inner)*.001
  check(str(j)+' three component-face seats '+str((x,y)),abs(contact-expected)<.00005,contact)
 check(str(j)+' no fourth seat under the real H1 (seat frame 26, 25)',frame.common(placed(i,cyl(26,25,1.599,2,.002))).Volume<1e-8)
 # Seats (4,25), (4,30), (26,30) carry the real H2 slot, H4 and H3: nothing on the real component face there.
 for name,(kx,ky) in (('H2',(26,25)),('H4',(26,30)),('H3',(4,30))):
  sx,sy=kseat(kx,ky)
  for c in snapshot['components']:
   (x0,x1),(y0,y1)=c['bounds_xy_mm'];dx=max(30-x1-sx,0,sx-(30-x0));dy=max(y0-sy,0,sy-y1)
   check(str(j)+' seat at real '+name+' clear of '+c['reference']+' courtyard',math.hypot(dx,dy)>2.0,round(math.hypot(dx,dy),3))
 # M2x10 from the acoustic face threads into a vertical pilot: no nut.
 for x in (4,26):
  p=point(i,x,30,z);head=z;tip=head-screw_len;seat=z-1.6
  n=str(j)+'_M2_'+str(x)
  addfast(n+'_head',cyl(p.x,p.y,head,2,2))
  shaft=cyl(p.x,p.y,tip,1,screw_len);fasteners[n+'_shaft']=shaft
  for k,t in electronics.items():clear(n+'_shaft clear electronics '+k,shaft,t)
  for k,t in fixtures.items():
   if k!='Array_frame':clear(n+'_shaft clear fixture '+k,shaft,t)
  check(n+' pilot open along screw and >=1.5 mm below tip',frame.common(cyl(p.x,p.y,tip-1.5,pilot_r-.01,seat-(tip-1.5)+.01)).Volume<1e-6)
  check(n+' pilot diameter is m2_pilot_diameter_mm',frame.common(cyl(p.x,p.y,tip,pilot_r+.02,seat-tip-1)).Volume>0)
  ring=cyl(p.x,p.y,tip,1,seat-tip).cut(cyl(p.x,p.y,tip-.1,pilot_r+.005,seat-tip+.2))
  engaged=frame.common(ring).Volume/(math.pi*(1-(pilot_r+.005)**2))
  check(n+' thread engagement in solid PETG >=8 mm',engaged>=8.0,round(engaged,3))
  colr=P['m2_seat_column_diameter_mm']/2
  column=cyl(p.x,p.y,tip,colr,seat-1-tip).cut(cyl(p.x,p.y,tip-.1,pilot_r+.005,seat-tip+.2))
  check(n+' solid column >= Ø'+str(2*colr)+' around pilot from screw tip to 1 mm below seat',abs(frame.common(column).Volume-column.Volume)<1e-3,round(seat-1-tip,3))
  # No void anywhere under the seat that the slicer would have to roof over.
  bottom=tip-P['m2_pilot_depth_below_screw_tip_mm']
  check(n+' pilot bottom >=5 mm above bed (no elephant-foot layers in the thread)',bottom-F>=5,round(bottom-F,3))
  check(n+' no cavity anywhere below the pilot (solid to the bed)',frame.common(cyl(p.x,p.y,F+.05,pilot_r+1.5,bottom-.05-F-.05)).Volume>=math.pi*(pilot_r+1.5)**2*(bottom-.05-F-.05)-1e-3)
 # Tie slots through the foot and frame, open at both ends.
 for xx in (10,20):clear(str(j)+' tie slot '+str(xx),frame,placed(i,rect(xx-1.2,28.7,z-FOOTS[i]-.1,2.4,2.6,FOOTS[i]-F+.2)))
 # Foot top at its level: material just below it at the station mark, none just above it there.
 mk=point(i,14.5,29.7,0)
 check(str(j)+' foot top at '+str(round(FOOTS[i]-F,2))+' mm above the bed',frame.isInside(V(mk.x,mk.y,FOOTS[i]-.8),1e-6,True) and not frame.isInside(V(mk.x,mk.y,FOOTS[i]+.3),1e-6,True))
 # Integral tower: continuous material from every seat down to the print bed.
 for xx,yy in [(4,25),(4,30),(26,30)]:
  for dx in (-2.65,2.65):
   p=point(i,xx+dx,yy,F+.05);h=z-4.61-p.z
   sample=cyl(p.x,p.y,p.z,.15,h)
   check(str(j)+' continuous seat column to bed '+str((xx,yy,dx)),sample.cut(frame).Volume<1e-6)
# Frame members, restated from parameters with this file's own post algebra.
POST={'H1':(4,25),'H3':(4,30),'H4':(26,30)}
def tok(t):
 if isinstance(t,str):pp=point(int(t[1])-1,*POST[t[2:]],0);return (pp.x,pp.y)
 if isinstance(t,dict):return (float(t['x']),tok(t['y_of'])[1])
 return (float(t[0]),float(t[1]))
def poly_dist(p,pts):
 inside=False;d=1e9
 for (x0,y0),(x1,y1) in zip(pts,pts[1:]+pts[:1]):
  if (y0>p[1])!=(y1>p[1]) and p[0]<x0+(p[1]-y0)*(x1-x0)/(y1-y0):inside=not inside
  dx,dy=x1-x0,y1-y0;t=max(0,min(1,((p[0]-x0)*dx+(p[1]-y0)*dy)/(dx*dx+dy*dy)));d=min(d,math.hypot(p[0]-x0-t*dx,p[1]-y0-t*dy))
 return -d if inside else d
caps=[]
mg=P['jack_keepout_margin_mm']
JX0,JX1=[30-v for v in next(c for c in snapshot['components'] if c['reference']=='J1')['bounds_xy_mm'][0]][::-1]
for i,q in enumerate(G['positions_mm']):
 if q[2]<=P['probe_access_max_mic_z_mm']:
  caps.append(([(point(i,x,y,0).x,point(i,x,y,0).y) for x,y in ((JX0-mg,-mg),(JX1+mg,-mg),(JX1+mg,16.75+mg),(JX0-mg,16.75+mg))],F+T))
(fx0,fy0),(fx1,fy1)=P['tower_footprint_local_xy_mm']
for i in range(8):
 if FOOTS[i]<F+DEPTH-1e-9:caps.append(([(point(i,x,y,0).x,point(i,x,y,0).y) for x,y in ((fx0,fy0),(fx1,fy0),(fx1,fy1),(fx0,fy1))],FOOTS[i]))
rr=P['cable_departure_keepout_radius_mm']
for c in EP['cables']:
 a,b=c['module_departure_end_xyz_mm'],c['module_mouth_xyz_mm']
 if b[2]-rr>F+DEPTH:continue
 L=math.hypot(b[0]-a[0],b[1]-a[1]);ux,uy=(b[0]-a[0])/L,(b[1]-a[1])/L
 caps.append(([(a[0]-ux*rr-uy*rr,a[1]-uy*rr+ux*rr),(b[0]+ux*rr-uy*rr,b[1]+uy*rr+ux*rr),(b[0]+ux*rr+uy*rr,b[1]+uy*rr-ux*rr),(a[0]-ux*rr+uy*rr,a[1]-uy*rr-ux*rr)],b[2]-rr))
samples=0;deep=0
for name,toks in P['frame_paths'].items():
 pts=[tok(t) for t in toks]
 for a,b in zip(pts,pts[1:]):
  L=math.dist(a,b);n=max(2,int(L//4))
  for k in range(n+1):
   p=(a[0]+(b[0]-a[0])*k/n,a[1]+(b[1]-a[1])*k/n)
   top=F+DEPTH
   for poly,cap in caps:
    if poly_dist(p,poly)<.5:top=min(top,cap)
   zs=[F+.3+(top-.3-(F+.3))*t/6 for t in range(7)]
   ok=all(frame.isInside(V(p[0],p[1],zz),1e-6,True) for zz in zs if not in_void(V(p[0],p[1],zz)))
   check('frame member '+name+' solid core to its allowed depth at '+str((round(p[0],2),round(p[1],2))),ok,round(top-F,3))
   samples+=1;deep+=top-F>=DEPTH-1e-9
REPORT['frame_member_core_samples']={'samples':samples,'full_depth_samples':deep,'depth_mm':DEPTH}
# Rods: frame bosses solid around each rod hole, top and bottom washer faces flat.
for x,y in STAND:
 ring=cyl(x,y,F,3.6,DEPTH).cut(cyl(x,y,F-1,1.701,DEPTH+2))
 check('rod boss solid around hole '+str((x,y)),abs(frame.common(ring).Volume-ring.Volume)<1e-3)
 check('rod hole clear '+str((x,y)),frame.common(cyl(x,y,F-1,1.69,DEPTH+2)).Volume<1e-6)
# Fine-tip access to the clock/data, ground and rail probe contacts from below.
for i,q in enumerate(G['positions_mm']):
 for ref,(kx,ky) in HW['module']['test_pads_kicad'].items():
  p=point(i,*kseat(kx,ky),q[2]-1.601)
  probe=cyl(p.x,p.y,p.z-20,.3,20)
  for n,s in fixtures.items():clear(str(i+1)+' '+ref+' 20mm fine-tip approach clear '+n,probe,s)
CT=P['controller_carrier_top_z_mm'];CD=P['controller_carrier_thickness_mm']
L=20  # controller screws are M3×20
for k,(px,py) in enumerate(CSCREWS):
 head=cz-1.6;n='controller_'+str(k)
 addfast(n+'_shaft',cyl(px,py,head,1.5,L));addfast(n+'_head',cyl(px,py,head-3,3,3));addfast(n+'_nut',hexnut(px,py,CT+.5,5.5,4,3.2))
 addfast(n+'_carrier_washer',cyl(px,py,CT,3.5,.5).cut(cyl(px,py,CT-.01,1.7,.52)))
 check(n+' locknut protrusion >=1mm',head+L-(CT+.5+4)>=1)
 # Conservative allowances: screw length+.35, PCB thickness-.16, printed
 # controller seat+.30 move the tip upward by .81mm. The tip rises into a
 # relief pocket (or open air); require 1 mm headroom above the worst tip.
 worst_tip=head+L+.81
 tip_envelope=cyl(px,py,F-.01,2.0,worst_tip+1-F+.01)
 for name,shape in fixtures.items():clear(n+' worst-tip allowance +1mm clears '+name,tip_envelope,shape)
 minimum_protrusion=head+L-(CT+.5+4)-(.35+.16+.30+.05)
 check(n+' conservative locknut protrusion >=1.5mm',minimum_protrusion>=1.5,minimum_protrusion)
for j,(x,y) in enumerate(STAND):
 # Every rod clamps the one-piece frame between its boss faces.
 # M3 rod: DIN 125 M3 washers (OD7 x0.5) and plain DIN 934 M3 nuts (AF5.5 x2.4).
 for tag,wz in [('carrier_upper',CT),('carrier_lower',CT-CD-.5),('frame_upper',F+DEPTH),('frame_lower',F-.5)]:
  addfast('M3washer_'+str(j)+tag,cyl(x,y,wz,3.5,.5).cut(cyl(x,y,wz-.01,1.6,.52)))
  nz=wz+.5 if tag.endswith('upper') else wz-2.4
  addfast('M3nut_'+str(j)+tag,hexnut(x,y,nz,5.5,2.4,3.2))
 addfast('M3footnut_'+str(j),hexnut(x,y,P['ground_z_mm']+P['foot_height_mm']-2.7,5.5,2.4,3.2))
 check('rod '+str(j)+' frame clamp faces touch the boss',frame.common(cyl(x,y,F-.01,3.4,.02)).Volume>0 and frame.common(cyl(x,y,F+DEPTH-.01,3.4,.02)).Volume>0)
print('Fastener and support checks complete',flush=True)
H=json.loads((R/P['hardware_file']).read_text())
for i,r in enumerate(C['cables']):
 port=r['controller_port'];px,py=H['controller']['port_mouths_xy'][port]
 ctrl=V(cx+px,cy+py,cz-H['controller']['mouth_z_below_bottom_face'])
 mod=point(i,*kseat(12.56,.5),G['positions_mm'][i][2]-7)   # the real D2 jack mouth
 beta=math.radians(G['module_yaw_deg'][i]);dx,dy=H['controller']['port_departure_directions_xy'][port]
 ends=[ctrl,ctrl+V(dx*20,dy*20,0),mod+V(-math.sin(beta)*20,math.cos(beta)*20,0),mod]
 actual=r['polyline_xyz_mm']
 for name,known,provided in zip(['controller mouth','controller departure','module departure','module mouth'],ends,[actual[0],actual[1],actual[-2],actual[-1]]):
  check(str(i+1)+' cable '+name+' matches operating pose',(known-V(*provided)).Length<1e-6)
 length=sum((V(*a)-V(*b)).Length for a,b in zip(actual,actual[1:]))
 check(str(i+1)+' route length plus20mm slack consistent',abs(length+20-r['route_screen_mm'])<1e-6)
 check(str(i+1)+' screened cable within145mm',length+20<=P['cable_screen_limit_mm'])
for i,route in enumerate(C['cables']):
 v=route['polyline_xyz_mm']
 for k in range(len(v)-1):
  start,end=V(*v[k]),V(*v[k+1]);r=6 if k in (0,len(v)-2) else 3;d=end-start
  tube=Part.makeCylinder(r,d.Length,start,d).fuse(Part.makeSphere(r,start)).fuse(Part.makeSphere(r,end))
  for n,s in fixtures.items():clear(n+' clears cable '+str((i,k)),s,tube)
  for n,s in metal.items():clear(n+' clears cable '+str((i,k)),s,tube)
  for n,s in fasteners.items():clear(n+' clears cable '+str((i,k)),s,tube)
ab=H['controller']['antenna_expanded_box_relative_bottom']
antenna=rect(cx+ab['x'][0],cy+ab['y'][0],cz+ab['z'][0],ab['x'][1]-ab['x'][0],ab['y'][1]-ab['y'][0],ab['z'][1]-ab['z'][0])
for n,s in {**fixtures,**metal,**fasteners}.items():clear(n+' expanded antenna exclusion',s,antenna)
hardware={**metal,**fasteners}
for j,(n,s) in enumerate(hardware.items()):
 for k,t in list(hardware.items())[:j]:clear(n+' hardware pair '+k,s,t)
original=json.loads((R/P['assessed_geometry_file']).read_text())
check('microphone geometry unchanged from assessed layout',G['positions_mm']==original['positions_mm'] and G['module_yaw_deg']==original['module_yaw_deg'])
check('controller raised exactly3mm for cable clearance',all(abs(G['controller_bottom_face_xyz_mm'][k]-original['controller_bottom_face_xyz_mm'][k]-(3 if k==2 else 0))<1e-9 for k in range(3)))
for i,q in enumerate(G['positions_mm']):
 opening=cyl(q[0],q[1],q[2]+.01,1.5,200)
 for name,s in {**fixtures,**metal,**fasteners,**electronics}.items():clear(name+' upward acoustic clearance '+str(i+1),s,opening)
 for ci,route in enumerate(C['cables']):
  v=route['polyline_xyz_mm']
  for k in range(len(v)-1):
   start,end=V(*v[k]),V(*v[k+1]);r=6 if k in (0,len(v)-2) else 3;d=end-start
   tube=Part.makeCylinder(r,d.Length,start,d).fuse(Part.makeSphere(r,start)).fuse(Part.makeSphere(r,end))
   clear('cable '+str((ci,k))+' upward acoustic clearance '+str(i+1),tube,opening)
# Label correction (2026-12-01): the evaluated layout, v8 and v9 to da116f5 named the controller jacks
# from the mirrored board. Same physical jack (within 0.12 mm), real label: 1A<->3A, 1B<->3B, 2A<->4A, 2B<->4B.
RELABEL={'1A':'3A','1B':'3B','2A':'4A','2B':'4B','3A':'1A','3B':'1B','4A':'2A','4B':'2B'}
source_csv=SOURCE.parents[1]/original['source_coordinates_csv']
if source_csv.exists():
 check('evaluated coordinate CSV hash unchanged',sha(source_csv)==original['source_coordinates_sha256'])
 source_rows=list(csv.DictReader(source_csv.open()))
 check('evaluated coordinates exact',len(source_rows)==8 and all([float(r[k]) for k in ('x_mm','y_mm','z_mm')]==G['positions_mm'][i] and float(r['board_yaw_deg'])==G['module_yaw_deg'][i] for i,r in enumerate(source_rows)))
 # Deliberately no longer "the same label": the evaluated CSV's labels came from the mirrored
 # controller. Each station must plug into the SAME physical jack the evaluation routed to, i.e.
 # the evaluated label relabelled; and that jack's real mouth must be where the evaluated one was.
 for i,r in enumerate(source_rows):
  real=RELABEL[r['controller_port']];old=HW['controller']['port_mouths_xy'][real]
  check(str(i+1)+' channel: evaluated port '+r['controller_port']+' is the physical jack now labelled '+real,rows[i]['controller_port']==real,rows[i]['controller_port'])
 old_mouths={'1A':(-44.5,26.56),'1B':(-44.5,6.56),'2A':(-44.5,-13.44),'2B':(-44.5,-33.44),'3A':(44.5,26.44),'3B':(44.5,6.44),'4A':(44.5,-13.56),'4B':(44.5,-33.56)}
 for lab,(x,y) in old_mouths.items():
  nx,ny=HW['controller']['port_mouths_xy'][RELABEL[lab]]
  check('mirrored-CAD mouth '+lab+' and real '+RELABEL[lab]+' are the same jack (<=0.12 mm)',math.hypot(nx-x,ny-y)<=0.1201,round(math.hypot(nx-x,ny-y),4))
# ---- v9 vs v8 (2026-12-01): ports kept, boards made real ----
# v8 and v9 to da116f5 modelled each board mirrored, with the mirrored port (14.68, 23) on the assessed
# position. This build models the real board and puts its real port, seat frame (15.32, 23), there:
#  * acoustic ports, yaws and all 28 pairwise distances are still identical to v8 and to the assessed layout;
#  * every board vertex and clamp-hole centre is v8's moved by exactly the seat shift, 0.64 mm along the
#    board's seat-frame -x (the towers moved with them); the board outline is symmetric, so it maps onto itself.
# As built (Cole's da116f5 frame, towers where v8 has them): the boards and clamp holes are exactly v8's and
# each real port is 0.64 mm along seat-frame +x from the assessed position (as-built-microphone-coordinates.csv).
V8=SOURCE.parent/'optimized-fixtures-v8'/'variants'/LAYOUT/'output'
v8doc=App.openDocument(str(V8/'optimized-fixture-v8-long-05.FCStd'))
v8obj={o.Label.replace(' ','_'):o.Shape for o in v8doc.Objects if o.TypeId=='Part::Feature' and o.Label.startswith('Microphone board')}
with (V8/'nominal-microphone-coordinates.csv').open() as f:v8rows=list(csv.DictReader(f))
with (O/'as-built-microphone-coordinates.csv').open() as f:asbuilt=list(csv.DictReader(f))
def board_frame(shape):
 """Port bore centre (acoustic face), H3/H4 hole centres, outline corners of one exported board."""
 def centre(radius):
  out=[]
  for f in shape.Faces:
   if isinstance(f.Surface,Part.Cylinder) and abs(f.Surface.Radius-radius)<1e-6:
    b=f.BoundBox;out.append(V((b.XMin+b.XMax)/2,(b.YMin+b.YMax)/2,b.ZMax))
  return sorted(out,key=lambda v:(round(v.x,6),round(v.y,6)))
 corners=[V(*c) for c in sorted({(round(v.X,6),round(v.Y,6),round(v.Z,6)) for v in shape.Vertexes if isinstance(v,Part.Vertex)})]
 outline=sorted([V(v.X,v.Y,v.Z) for v in shape.Vertexes if not any(isinstance(e.Curve,Part.Circle) for e in shape.ancestorsOfType(v,Part.Edge))],key=lambda v:(round(v.x,6),round(v.y,6),round(v.z,6)))
 return {'port':centre(.4),'h34':centre(1.2),'outline':outline}
v9ports=[];v8ports=[];shifts=[]
for i in range(8):
 a=board_frame(objects['Microphone_board_'+str(i+1)]);b=board_frame(v8obj['Microphone_board_'+str(i+1)])
 beta=math.radians(G['module_yaw_deg'][i]);dx=ASBUILT[0]-ORIGIN[0];shift=V(math.cos(beta)*dx,math.sin(beta)*dx,0)   # seat-frame x -> global
 check('v9 vs v8 station '+str(i+1)+' acoustic port identical',len(a['port'])==len(b['port'])==1 and (a['port'][0]-b['port'][0]).Length<1e-6,[tuple(round(c,6) for c in a['port'][0]),tuple(round(c,6) for c in b['port'][0])])
 check('v9 vs v8 station '+str(i+1)+' clamp holes = v8 + seat shift '+str(round(dx,3))+' mm',len(a['h34'])==len(b['h34'])==2 and max(min((p-(q+shift)).Length for q in b['h34']) for p in a['h34'])<1e-6)
 check('v9 vs v8 station '+str(i+1)+' board outline = v8 + seat shift (every outline vertex)',len(a['outline'])==len(b['outline'])==8 and max(min((p-(q+shift)).Length for q in b['outline']) for p in a['outline'])<1e-6,len(a['outline']))
 ya=math.degrees(math.atan2(a['h34'][1].y-a['h34'][0].y,a['h34'][1].x-a['h34'][0].x));yb=math.degrees(math.atan2(b['h34'][1].y-b['h34'][0].y,b['h34'][1].x-b['h34'][0].x))
 check('v9 vs v8 station '+str(i+1)+' board yaw identical',abs(ya-yb)<1e-6,[ya,yb])
 r9,r8=rows[i],v8rows[i]
 check('v9 vs v8 station '+str(i+1)+' CSV port and yaw identical; channel = v8 label relabelled',all(float(r9[k])==float(r8[k]) for k in ('port_x_mm','port_y_mm','port_z_mm','module_yaw_deg')) and r9['controller_port']==RELABEL[r8['controller_port']],[r9['controller_port'],r8['controller_port']])
 # As built: v8's (= da116f5's) tower pose with the real port.
 ab=asbuilt[i];pa=V(float(ab['port_x_mm']),float(ab['port_y_mm']),float(ab['port_z_mm']))
 expect=point(i,*REALPORT,G['positions_mm'][i][2],ASBUILT)
 check('as built station '+str(i+1)+': port = assessed + 0.64 mm along seat-frame +x',(pa-expect).Length<1e-9 and pa.z==G['positions_mm'][i][2] and abs((pa-b['port'][0]).Length-abs(dx))<1e-6 and ((pa-b['port'][0])-shift*-1).Length<1e-6 and ab['controller_port']==rows[i]['controller_port'],round((pa-b['port'][0]).Length,6))
 asb_outline=[point(i,x,y,G['positions_mm'][i][2]-zz,ASBUILT) for x,y in ((0,0),(30,0),(30,34),(0,34)) for zz in (0,1.6)]
 check('as built station '+str(i+1)+': board outline identical to v8 (same seats)',max(min((p-q).Length for q in b['outline']) for p in asb_outline)<1e-6)
 v9ports.append(a['port'][0]);v8ports.append(b['port'][0]);shifts.append({'station':i+1,'tower_shift_from_da116f5_xy_mm':[round(shift.x,6),round(shift.y,6)],'as_built_port_offset_mm':round((pa-b['port'][0]).Length,6)})
pairs=[]
asb=[V(float(r['port_x_mm']),float(r['port_y_mm']),float(r['port_z_mm'])) for r in asbuilt]
for (i,p9),(j,q9) in itertools.combinations(enumerate(v9ports),2):
 d9=(p9-q9).Length;d8=(v8ports[i]-v8ports[j]).Length;da=math.dist(original['positions_mm'][i],original['positions_mm'][j]);dab=(asb[i]-asb[j]).Length
 pairs.append({'stations':[i+1,j+1],'v9_mm':d9,'v8_mm':d8,'assessed_mm':da,'as_built_mm':dab})
 check('pairwise port distance '+str((i+1,j+1))+' identical to v8 and assessed layout',abs(d9-d8)<1e-6 and abs(d9-da)<1e-6,[round(d9,6),round(d8,6),round(da,6)])
REPORT['mic_geometry_vs_v8']={'v8_reference':str((V8/'optimized-fixture-v8-long-05.FCStd').relative_to(SOURCE.parent)),'v8_reference_sha256':sha(V8/'optimized-fixture-v8-long-05.FCStd'),
 'max_port_difference_mm':max((a-b).Length for a,b in zip(v9ports,v8ports)),'max_pairwise_difference_mm':max(abs(p['v9_mm']-p['v8_mm']) for p in pairs),
 'seat_shift_mm':ASBUILT[0]-ORIGIN[0],'stations':shifts,
 'as_built_max_pairwise_change_mm':max(abs(p['as_built_mm']-p['assessed_mm']) for p in pairs),'pairs':pairs}
App.closeDocument(v8doc.Name)
REPORT['verification_script_sha256']=sha(Path(__file__))
REPORT['artifact_sha256']={p.name:sha(p) for p in sorted(O.iterdir()) if p.suffix in {'.stl','.step','.FCStd','.csv'}}
REPORT['source_builder_checks']=len(A['checks']);REPORT['hardware_envelopes_checked']=len(fasteners)
(O/'independent-readback-checks.json').write_text(json.dumps(REPORT,indent=2)+'\n');(O/'printability-screen.json').write_text(json.dumps(PRINT,indent=2)+'\n')
print('Passed',len(REPORT['checks']),'independent checks',flush=True)
