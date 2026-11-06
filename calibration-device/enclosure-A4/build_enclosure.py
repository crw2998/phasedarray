#!/usr/bin/env python3
"""Build the A4 USB-C/pouch-cell enclosure from its explicit mechanical interface."""
from pathlib import Path
import json,math,zipfile,hashlib,xml.etree.ElementTree as ET
import FreeCAD as A
import Part,Mesh
R=Path(__file__).resolve().parent;O=R/'output';O.mkdir(exist_ok=True)
c=json.loads((R/'interface.json').read_text());k=c['case'];q=c['cup'];s=c['speaker'];f=c['screws'];b=c['battery'];V=A.Vector

def box(x,y,z,xx,yy,zz):return Part.makeBox(xx-x,yy-y,zz-z,V(x,y,z))
def boundsbox(lo,hi):return box(*lo,*hi)
def cyl(r,h,x,y,z):return Part.makeCylinder(r,h,V(x,y,z))
def union(seq):
 out=seq[0]
 for a in seq[1:]:out=out.fuse(a)
 return out.removeSplitter()
def roundedbox(x,y,z,xx,yy,zz,r):
 return union([box(x+r,y,z,xx-r,yy,zz),box(x,y+r,z,xx,yy-r,zz)]+[cyl(r,zz-z,a,bb,z)for a in [x+r,xx-r]for bb in[y+r,yy-r]])
def ring(ro,ri,h,x,y,z):return cyl(ro,h,x,y,z).cut(cyl(ri,h+.02,x,y,z-.01))
def hexprism(af,h,x,y,z):
 radius=af/math.sqrt(3);p=[V(x+radius*math.cos(i*math.pi/3),y+radius*math.sin(i*math.pi/3),z)for i in range(6)]
 return Part.Face(Part.makePolygon(p+[p[0]])).extrude(V(0,0,h))
def sector(ri,ro,a0,a1,z0,z1):
 n=max(2,int(abs(a1-a0)/2));angles=[math.radians(a0+(a1-a0)*i/n)for i in range(n+1)];cx,cy=s['center']
 points=[V(cx+ro*math.cos(a),cy+ro*math.sin(a),z0)for a in angles]+[V(cx+ri*math.cos(a),cy+ri*math.sin(a),z0)for a in reversed(angles)]
 return Part.Face(Part.makePolygon(points+[points[0]])).extrude(V(0,0,z1-z0))
def mesh(shape,color):
 v,faces=shape.tessellate(.12);return {'vertices':[[p.x,p.y,p.z]for p in v],'faces':[list(a)for a in faces],'color':color}
def print_shape(sh,flip=False):
 sh=sh.copy()
 if flip:sh.rotate(V(0,0,0),V(1,0,0),180)
 bb=sh.BoundBox;sh.translate(V(-bb.XMin,-bb.YMin,-bb.ZMin));return sh

doc=A.newDocument('CalibrationSourceA4Case');shapes={};meta={}
def add(name,shape,color,role):
 assert shape.isValid()and len(shape.Solids)==1,(name,shape.isValid(),len(shape.Solids))
 ob=doc.addObject('Part::Feature',name);ob.Label=name.replace('_',' ');ob.Shape=shape
 if hasattr(ob,'ViewObject')and ob.ViewObject:ob.ViewObject.ShapeColor=tuple(color)
 shapes[name]=shape;meta[name]={'role':role,'color':color,'volume_mm3':shape.Volume,'solids':1}
 return ob

x0,x1,y0,y1=k['xmin'],k['xmax'],k['ymin'],k['ymax'];wall=k['wall'];seam=k['seam'];cx,cy=s['center']
# Back shell prints on its broad outside face. The clear cell cavity is never clamped by a screw.
back=roundedbox(x0,y0,k['bottom'],x1,y1,seam,k['corner_radius']).cut(roundedbox(x0+wall,y0+wall,k['floor_top'],x1-wall,y1-wall,seam+.1,.9))
for ax,bx in c['pcb_seats']['x_ranges']:
 for ay,by in c['pcb_seats']['y_ranges']:back=back.fuse(box(ax,ay,k['floor_top'],bx,by,-c['pcb']['thickness']))
# Short raised rails locate the pouch in XY. Their smooth, broad faces do not squeeze its foil.
clo,chi=b['cavity_min'],b['cavity_max'];zrail=k['floor_top']+2.0
for xx,xxx in [(clo[0]-1.0,clo[0]),(chi[0],chi[0]+.8)]:back=back.fuse(box(xx,clo[1]+1,k['floor_top'],xxx,chi[1]-1,zrail))
for yy,yyy in [(clo[1]-.8,clo[1]),(chi[1],chi[1]+.8)]:
 top=-7.6 if yy<clo[1]else zrail
 rail_x=max(clo[0]+1,b.get('front_wire_notch_xmax',clo[0]+1))if yy<clo[1]else clo[0]+1
 back=back.fuse(box(rail_x,yy,k['floor_top'],chi[0]-1,yyy,top))
# FR4 edge stops take board insertion loads; the antenna and connectors are not locators.
for ax,bx in [(-1.1,1),(32,34.1)]:
 back=back.fuse(box(ax,-1.2,k['floor_top'],bx,7,-c['pcb']['thickness']))
 back=back.fuse(box(ax,-1.2,-2,bx,-.15,0))
# Two separate broad ribs stiffen the wire-channel side; no sharp rib touches the pack.
for yy in [18,43]:back=back.fuse(box(x0+wall,yy,k['floor_top'],-1.7,yy+1.2,k['floor_top']+2))
# Antenna end uses two plastic interlocks; no metal screw or battery near the radiator.
hookx=[(1.5,5),(28,31.5)];hy=y0
for aa,bb in hookx:
 back=back.fuse(box(aa,hy,seam,bb,hy+1.6,4.8)).fuse(box(aa,hy+1.2,3.4,bb,hy+2.8,4.8))
# M2 nuts sit in closed-roof pockets at the opposite end. Slots enter from the exterior sides, away from the PCB seats.
for xx,yy in f['centers']:
 back=back.fuse(cyl(3,seam-k['floor_top'],xx,yy,k['floor_top']))
 back=back.cut(cyl(f['clearance']/2,30,xx,yy,k['bottom']-.1))
 back=back.cut(hexprism(f['trap_af'],f['nut_height']+.3,xx,yy,f['nut_bottom']-.3))
 if xx<c['pcb']['width']/2:
  back=back.cut(box(x0-.1,yy-2.15,f['nut_bottom']-.3,xx,yy+2.15,f['nut_bottom']+f['nut_height']))
 else:back=back.cut(box(xx,yy-2.15,f['nut_bottom']-.3,x1+.1,yy+2.15,f['nut_bottom']+f['nut_height']))
# Keep the entire clear pouch allocation free even where the tail post projects toward it.
back=back.cut(boundsbox(clo,chi))
# The two tail PCB seats bridge above the pouch allocation back to the shell walls.
# Without these arms a cavity subtraction would leave the seats disconnected.
for ay,by in c['pcb_seats']['y_ranges']:
 if ay>=clo[1]:
  back=back.fuse(box(x0+wall-.15,ay,chi[2]+.2,1,by,-c['pcb']['thickness']))
  back=back.fuse(box(32,ay,chi[2]+.2,x1-wall+.15,by,-c['pcb']['thickness']))

# Side and tail stops limit board float to roughly0.2mm, with no new PCB holes.
for ay,by in c['pcb_seats']['y_ranges']:
 back=back.fuse(box(-1.1,ay,-2,-.15,by,0))
 back=back.fuse(box(33.2,ay,-2,34.1,by,0))
back=back.fuse(box(x0+wall-.1,48.2,-5.3,1,49,0))
back=back.fuse(box(32,48.2,-5.3,x1-wall+.1,49,0))

# The maximum32mm film/terminal span can cross the low left cradle rail.
# Cut a local smooth channel above the floor; locating rail segments remain on both sides.
ny=c['ntc']['head_center'][1]
back=back.cut(box(clo[0]-1.1,ny-2.8,k['floor_top'],clo[0]+.1,ny+2.8,zrail+.1))
# A short inward toe of each tail post must not trap the larger pack during service.
# This vertical column stops short of the nut load-bearing roofs and FR4 edge seats.
lo,hi=b['body_min'],b['body_max']
back=back.cut(box(lo[0]-.15,lo[1]-.15,clo[2],hi[0]+.15,hi[1]+.15,seam+.1))

# Cover prints grille-down, with an open cup so the driver remains installable from inside.
front=roundedbox(x0,y0,seam+.22,x1,y1,k['front'],k['corner_radius']).cut(roundedbox(x0+wall+.22,y0+wall+.22,seam+.20,x1-wall-.22,y1-wall-.22,k['front_ledge'],.68))
for xx,yy in f['centers']:
 front=front.fuse(cyl(3,k['front']-seam,xx,yy,seam));front=front.cut(cyl(f['clearance']/2,30,xx,yy,-1));front=front.cut(cyl(2.15,10,xx,yy,f['head_base']))
for ay,by in c['pcb_seats']['y_ranges']:
 # Ramped arms grow from the wall during grille-down printing, rather than hanging on a thin root.
 def arm(points):
  pts=[V(xx,ay,zz)for xx,zz in points];return Part.Face(Part.makePolygon(pts+[pts[0]])).extrude(V(0,by-ay,0))
 front=front.fuse(arm([(x0+wall,.25),(1,.25),(1,1.3),(x0+wall,6.5)]))
 front=front.fuse(arm([(32,.25),(x1-wall,.25),(x1-wall,3.4),(32,1.3)]))
for aa,bb in hookx:
 front=front.cut(box(aa-.25,hy-.2,.65,bb+.25,hy+3.05,5.05))
 front=front.fuse(box(aa-1.5,hy+1.85,.3,bb+1.5,hy+2.65,1.2))
 for cc,dd in [(aa-1.5,aa-.5),(bb+.5,bb+1.5)]:
  front=front.fuse(box(cc,hy+2,1.05,dd,hy+2.65,1.9)).fuse(box(cc,hy+1.2,1.7,dd,hy+2.65,2.3))
front=front.fuse(ring(q['outer_diameter']/2,q['inner_diameter']/2,k['front_ledge']-q['cap_front'],cx,cy,q['cap_front']))
# Bayonet clips are outside the acoustic volume. Three ears are retained by broad 0.8mm lips.
for angle in q['clip_angles']:
 front=front.fuse(sector(q['clip_inner'],q['clip_outer'],angle-14,angle+14,q['lip_bottom'],k['front_ledge']))
 front=front.fuse(sector(q['lip_inner'],q['clip_outer'],angle-14,angle+14,q['lip_bottom'],q['lip_top']))
 front=front.fuse(sector(q['lip_inner'],q['clip_outer'],angle+10,angle+14,q['lip_bottom'],q['cap_front']+.3))
for angle in [90,210,330]:
 guide=box(cx+7.9,cy-.7,s['front_z']-.7,cx+9,cy+.7,k['front_ledge']);guide.rotate(V(cx,cy,0),V(0,0,1),angle);front=front.fuse(guide)
aperture=12.2;front=front.cut(cyl(aperture/2,4,cx,cy,k['front_ledge']-.01))
for vertical in [False,True]:
 grille=box(cx-.4,cy-aperture/2,k['grille_back'],cx+.4,cy+aperture/2,k['front'])if vertical else box(cx-aperture/2,cy-.4,k['grille_back'],cx+aperture/2,cy+.4,k['front']);front=front.fuse(grille)
# Paired speaker wires use one side feedthrough; RTV seals both wire jackets to the cup.
wire=Part.makeCylinder(1.1,7,V(cx-7.8,cy,s['rear_z']-1.1),V(-1,0,0));front=front.cut(wire)
# Removable rear disk is printed flat. A continuous, unperforated disk is the acoustic baffle.
cap=cyl(q['cap_radius'],q['cap_thickness'],cx,cy,q['cap_back'])
for angle in q['clip_angles']:cap=cap.fuse(sector(q['ear_inner'],q['ear_outer'],angle-q['ear_half_angle'],angle+q['ear_half_angle'],q['cap_back'],q['cap_front']))
# A shallow annular RTV groove preserves a continuous1.0mm minimum back wall.
cap=cap.cut(ring(10.4,9.0,.21,cx,cy,q['cap_front']-.2))
# Right-side cable/socket and power-switch openings are shared by both halves.
for port in [c['ports']['usb'],c['ports']['power']]:
 cut=boundsbox(port['opening_min'],port['opening_max']);back=back.cut(cut);front=front.cut(cut)
for tool in c['ports']['rear_tools']+c['ports'].get('rear_views',[]):
 xx,yy=tool['xy'];back=back.cut(cyl(tool['diameter']/2,5,xx,yy,k['bottom']-.1))
back=back.removeSplitter();front=front.removeSplitter();cap=cap.removeSplitter()
add('Printed_back_shell',back,[.18,.24,.31],'printed');add('Printed_front_cover',front,[.65,.73,.79],'printed');add('Printed_rear_cap',cap,[.40,.53,.63],'printed')
pcb=box(0,0,-c['pcb']['thickness'],c['pcb']['width'],c['pcb']['length'],0)
if(R/'source-geometry.snapshot.json').is_file():
 for h in json.loads((R/'source-geometry.snapshot.json').read_text())['holes']:
  if h['type']not in ['np_thru_hole','thru_hole']:continue
  dx,dy=h.get('drill_size_mm',[h['diameter'],h['diameter']]);hh=c['pcb']['thickness']+.02
  if abs(dx-dy)<1e-8:hole=cyl(dx/2,hh,0,0,0)
  elif dx<dy:
   off=(dy-dx)/2;hole=union([box(-dx/2,-off,0,dx/2,off,hh),cyl(dx/2,hh,0,-off,0),cyl(dx/2,hh,0,off,0)])
  else:
   off=(dx-dy)/2;hole=union([box(-off,-dy/2,0,off,dy/2,hh),cyl(dy/2,hh,-off,0,0),cyl(dy/2,hh,off,0,0)])
  hole.rotate(V(0,0,0),V(0,0,1),-h.get('rotation_deg',0));hole.translate(V(*h['xy'],-c['pcb']['thickness']-.01));pcb=pcb.cut(hole)
add('PCB_reference',pcb,[.10,.43,.27],'reference')
# Speaker reference has the full conservative drawing envelope; rear annular vents stay open.
sp=union([cyl(5.5,.8,cx,cy,s['rear_z']),cyl(7.5,2.8,cx,cy,s['rear_z']+.8)])
add('Speaker_AS01508MR',sp,[.20,.20,.22],'reference');add('Speaker_front_adhesive',ring(7.5,6.1,.8,cx,cy,s['front_z']-.8),[.88,.68,.18],'seal')
# Thin RTV joint is shown at the cap/cup interface, with an outside fillet, not on rear vents.
add('Rear_cap_RTV_seal',ring(10.4,9.0,.20,cx,cy,q['cap_front']-.20),[.90,.56,.18],'seal')
add('Battery_FLYOUNG502728390',boundsbox(b['body_min'],b['body_max']),[.70,.72,.76],'reference')
# Full-length insulated film, bare terminal region, and flexible lead extensions are represented.
n=c['ntc'];hx,ny,nz=n['head_center'];add('NTC_film_103JT025',box(hx-25,ny-2.05,nz-.25,hx,ny+2.05,nz+.25),[.78,.57,.19],'reference')
for off in [-.9,.9]:add('NTC_terminal_'+('A'if off<0 else'B'),box(hx-30,ny+off-.25,nz-.15,hx-25,ny+off+.25,nz-.05),[.60,.62,.65],'reference')
# Reference wire routing is an explicit service allowance, not a manufacturer cable model.
def cable_path(points,radius=.6):
 return union([Part.makeCylinder(radius,(V(*bb)-V(*aa)).Length,V(*aa),V(*bb)-V(*aa))for aa,bb in zip(points,points[1:])]+[Part.makeSphere(radius,V(*p))for p in points[1:-1]])
# The FLYOUNG drawing establishes a corner exit, tangential to the PCM edge.
# Actual centers and wire OD are not dimensioned; these are explicit case fit allowances.
# Two relaxed U paths preserve a straight exit, 2.5 mm main bends and a clear crimp-entry approach.
wire_records=[]
for entry in b['routing']['wires']:
 sx,sy,sz=entry['source'];ty=entry['housing_entry'][1];ex,_,ez=entry['housing_entry'];radius=b['routing']['bend_radius'];run=b['routing']['outward_run']
 ay=ty+radius;ax=sx-radius;ux=ax-run;end_z=sz+2*radius
 p0=V(sx,sy,sz);p1=V(sx,ay,sz);p2=V(ax,ty,sz);p3=V(ux,ty,sz);p4=V(ux,ty,end_z);p5=V(ex,ty,ez)
 edges=[Part.makeLine(p0,p1),Part.Arc(p1,V(ax+radius/math.sqrt(2),ay-radius/math.sqrt(2),sz),p2).toShape(),Part.makeLine(p2,p3),Part.Arc(p3,V(ux-radius,ty,sz+radius),p4).toShape()]
 return_curve=Part.BezierCurve();dx=ex-ux;return_curve.setPoles([p4,V(ux+dx/3,ty,end_z),V(ex-dx/3,ty,ez),p5]);edges.append(return_curve.toShape())
 path=Part.Wire(edges);profile=Part.Wire([Part.makeCircle(b['wire_diameter_max']/2,p0,V(0,-1,0))]);wire=path.makePipeShell([profile],True,False)
 add('Battery_lead_'+entry['color'],wire,[.70,.10,.10]if entry['color']=='red'else[.10,.11,.12],'reference')
 wire_records.append({'color':entry['color'],'centerline_length_mm':path.Length,'capture_allowance_mm':b['routing']['contact_capture_allowance'],'prepared_minimum_mm':b['lead_minimum_length'],'remaining_slack_at_minimum_mm':b['lead_minimum_length']-b['routing']['contact_capture_allowance']-path.Length,'source':entry['source'],'housing_entry':entry['housing_entry'],'wire_diameter_mm':b['wire_diameter_max'],'main_bend_radius_mm':radius})
(R/'wire-allowance.json').write_text(json.dumps({'product':b['product'],'source_pdf':'reference/FLYOUNG-FLY502728390-C5154896.pdf','source_page':12,'drawing_pose':'L along X, W along Y, PCM left; drawn corner points toward -Y','exit_centers_status':b['lead_exit_uncertainty'],'mated_connector':'JST PH catalog p1 SMT side-entry assembly: overall 9.6 mm vs 7.6 mm header; rear protrusion 2.0 mm, tolerance envelope uses X3.9','prepared_target_mm':[25,26],'not_a_cutting_template':'Preserve factory tape, remove all solder-wicked conductor, qualify exact OD/contact/tool; never cut prepared leads below 25 mm. Actual lot/crimp/mating fit is required.','routes':wire_records},indent=2)+'\n')
# Four soft1mm support pads carry the cell without pressing the thermistor head against the floor.
for i,(xx,yy)in enumerate([(4,27),(25,27),(4,47),(25,47)],1):add('Soft_foam_support_'+str(i),box(xx,yy,-13,xx+3,yy+3,-12),[.35,.36,.38],'seal')
# Speaker pair follows the short left-side path to actual LS1 lands. These are routing envelopes,
# not a claim about the manufacturer's undimensioned terminal locations inside the driver frame.
if(R/'source-geometry.snapshot.json').is_file():
 sourcepads=json.loads((R/'source-geometry.snapshot.json').read_text())['pads']
 for pin,label in [('1','positive'),('2','negative')]:
  pad=next(p for p in sourcepads if p['ref']=='LS1'and p['number']==pin);px,py=pad['xy'];off=-.45 if py<cy else.45;zz=s['rear_z']-1.1
  points=[[cx-5,cy+off,s['rear_z']+.1],[cx-5,cy+off,zz],[1.7,cy+off,zz],[-1,cy+off,zz],[-1,cy+off,-2.1],[px,py,-2.1]]
  add('Speaker_lead_'+label,cable_path(points,.45),[.70,.10,.10]if pin=='1'else[.10,.11,.12],'reference')
# Fine NTC extensions leave the bare terminals through the local cradle notch.
# They remain attached to the sensor while PCB and pack are lifted together for service.
if(R/'source-geometry.snapshot.json').is_file():
 for pin,label,lane,dy in [('1','A',-2.5,-.6),('2','B',-3.3,.6)]:
  pad=next(p for p in sourcepads if p['ref']=='J3'and p['number']==pin);px,py=pad['xy'];off=-.9 if pin=='1'else.9
  points=[[hx-30,ny+off,nz-.1],[lane,ny+off,nz-.1],[lane,ny+off,-2.1],[lane,py+dy,-2.1],[px,py+dy,-2.1],[px,py,-2.1]]
  add('NTC_extension_'+label,cable_path(points,.25),[.42,.28,.12],'reference')
for p in c['components']:
 shape=union([boundsbox(v['min'],v['max'])for v in p['sub_envelopes']])if'sub_envelopes'in p else boundsbox(p['min'],p['max'])
 add('Component_'+p['ref'],shape,p.get('color',[.23,.24,.25]),'reference')
for p in c['probes']:
 z=0 if p.get('side','F.Cu')in ['F.Cu','front']else-c['pcb']['thickness']-.035
 add('Probe_'+p['ref'],cyl(p.get('diameter_mm',1)/2,.035,*p['xy'],z),[.86,.65,.22],'reference')
add('Soft_front_bias_strip',boundsbox(b['front_bias_foam']['min'],b['front_bias_foam']['max']),[.35,.36,.38],'seal')
# A mated PH plug envelope and USB cable are shown only once real interface bounds are known.
for key in ['battery_plug','usb_plug']:
 if key in c:add(key+'_reference',boundsbox(c[key]['min'],c[key]['max']),[.78,.80,.82],'reference')
for i,(xx,yy)in enumerate(f['centers'],1):
 shaft=cyl(1,f['length'],xx,yy,f['head_base']-f['length']);head=cyl(1.9,2,xx,yy,f['head_base']);add('M2_screw_'+str(i),shaft.fuse(head),[.57,.60,.63],'hardware')
 nut=hexprism(4,f['nut_height'],xx,yy,f['nut_bottom']).cut(cyl(1,2,xx,yy,f['nut_bottom']-.1));add('M2_nut_'+str(i),nut,[.57,.60,.63],'hardware')
doc.recompute();native=O/'calibration-source-A4-enclosure.FCStd';doc.saveAs(str(native))
# Add persistent GUI colors even when generated without a GUI session.
root=ET.Element('Document',SchemaVersion='1');vp=ET.SubElement(root,'ViewProviderData',Count=str(len(doc.Objects)))
for ob in doc.Objects:
 view=ET.SubElement(vp,'ViewProvider',name=ob.Name,expanded='0');props=ET.SubElement(view,'Properties',Count='3');pr=ET.SubElement(props,'Property',name='Visibility',type='App::PropertyBool');ET.SubElement(pr,'Bool',value='true')
 for name,rgb in [('ShapeColor',meta[ob.Name]['color']),('LineColor',[.12,.14,.16])]:
  pr=ET.SubElement(props,'Property',name=name,type='App::PropertyColor');v=[round(x*255)for x in rgb];ET.SubElement(pr,'PropertyColor',value=str((v[0]<<24)|(v[1]<<16)|(v[2]<<8)|255))
ET.SubElement(root,'Camera',settings='');tmp=native.with_suffix('.view-tmp')
with zipfile.ZipFile(native)as old,zipfile.ZipFile(tmp,'w',zipfile.ZIP_DEFLATED)as new:
 for item in old.infolist():
  if item.filename!='GuiDocument.xml':new.writestr(item,old.read(item.filename))
 new.writestr('GuiDocument.xml',ET.tostring(root,encoding='utf-8',xml_declaration=True))
tmp.replace(native);Part.export(list(doc.Objects),str(O/'assembly-reference.step'))
meshes={};prints={}
for name,sh in shapes.items():
 meshes[name]=mesh(sh,meta[name]['color'])
 if meta[name]['role']=='printed':
  slug=name.replace('Printed_','').replace('_','-');ps=print_shape(sh,name=='Printed_front_cover');Mesh.Mesh(ps.tessellate(.06)).write(str(O/(slug+'.stl')));ps.exportStep(str(O/(slug+'.step')));prints[slug]=mesh(ps,meta[name]['color'])
(O/'preview-meshes.json').write_text(json.dumps(meshes,separators=(',',':')));(O/'print-meshes.json').write_text(json.dumps(prints,separators=(',',':')));(O/'parts.json').write_text(json.dumps(meta,indent=2)+'\n')
# Record all CAD inputs and physical outputs so a later interface edit cannot leave stale artifacts unnoticed.
inputs=[R/'interface.json',R/'build_enclosure.py']+[R/n for n in ['source-geometry.snapshot.json','mechanical-placements.snapshot.json']if(R/n).is_file()]
outputs=[p for p in O.iterdir()if p.is_file()and p.suffix in ['.FCStd','.step','.stl']]
manifest={'inputs':{str(p.relative_to(R)):hashlib.sha256(p.read_bytes()).hexdigest()for p in inputs},'outputs':{p.name:hashlib.sha256(p.read_bytes()).hexdigest()for p in outputs}}
(O/'build-manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
# Backups from earlier local rebuilds are not design deliverables.
for old in O.glob('*.FCBak'):old.unlink()
print(json.dumps({'status':c['status'],'objects':len(shapes),'printed_parts':len(prints),'case_dimensions_mm':[x1-x0,y1-y0,k['front']-k['bottom']],'solid_plastic_cm3':sum(v['volume_mm3']for v in meta.values()if v['role']=='printed')/1000},indent=2))
