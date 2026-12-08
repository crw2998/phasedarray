#!/usr/bin/env python3
"""Build A2's two printable halves and dimensioned reference assembly in millimeters."""
from pathlib import Path
import json, math, hashlib, zipfile, xml.etree.ElementTree as ET
import FreeCAD as App
import Part, Mesh
ROOT=Path(__file__).resolve().parent
OUT=ROOT/'output'; OUT.mkdir(exist_ok=True)
C=json.loads((ROOT/'interface.json').read_text()); K=C['case']; Q=C['cup']; S=C['speaker']; F=C['screws']
V=App.Vector

def box(x0,y0,z0,x1,y1,z1):return Part.makeBox(x1-x0,y1-y0,z1-z0,V(x0,y0,z0))
def cyl(r,h,x,y,z):return Part.makeCylinder(r,h,V(x,y,z))
def roundedbox(x0,y0,z0,x1,y1,z1,r):
 return union([box(x0+r,y0,z0,x1-r,y1,z1),box(x0,y0+r,z0,x1,y1-r,z1)]+[cyl(r,z1-z0,x,y,z0) for x in [x0+r,x1-r] for y in [y0+r,y1-r]])
def union(shapes):
 r=shapes[0]
 for s in shapes[1:]:r=r.fuse(s)
 return r.removeSplitter()
def ring(ro,ri,h,x,y,z):return cyl(ro,h,x,y,z).cut(cyl(ri,h+.02,x,y,z-.01))
def hexprism(af,h,x,y,z):
 r=af/math.sqrt(3); pts=[V(x+r*math.cos(i*math.pi/3+math.pi/6),y+r*math.sin(i*math.pi/3+math.pi/6),z) for i in range(6)]
 return Part.Face(Part.Wire(Part.makePolygon(pts+[pts[0]]).Edges)).extrude(V(0,0,h))
def mesh(shape,color):
 v,f=shape.tessellate(.12)
 return {'vertices':[[a.x,a.y,a.z] for a in v],'faces':[list(a) for a in f],'color':color}
def transform_print(shape,flip=False):
 s=shape.copy()
 if flip:s.rotate(V(0,0,0),V(1,0,0),180)
 b=s.BoundBox;s.translate(V(-b.XMin,-b.YMin,-b.ZMin));return s

doc=App.newDocument('CalibrationSourceA2Case')
physical={};metadata={}
def add(name,shape,color,role):
 assert shape.isValid() and len(shape.Solids)>0,(name,'invalid')
 o=doc.addObject('Part::Feature',name);o.Label=name.replace('_',' ');o.Shape=shape
 if hasattr(o,'ViewObject') and o.ViewObject:o.ViewObject.ShapeColor=tuple(color)
 physical[name]=shape;metadata[name]={'role':role,'color':color,'volume_mm3':shape.Volume,'solids':len(shape.Solids)}
 return o

# Back shell: a 1.2 mm floor and open-top walls. PCB edge seats avoid the holder.
x0,x1,y0,y1=K['xmin'],K['xmax'],K['ymin'],K['ymax'];w=K['wall'];seam=K['seam']
outer=roundedbox(x0,y0,K['bottom'],x1,y1,seam,2.5)
inner=roundedbox(x0+w,y0+w,K['floor_top'],x1-w,y1-w,seam+.01,.9)
back=outer.cut(inner)
seats=[]
for a,b in [(-.4,1.1),(31.9,33.4)]:
 for c,d in [(8,10),(34.8,36.3)]:seats.append(box(a,c,K['floor_top'],b,d,-1.6))
back=union([back]+seats)
# Broad antenna-end underlap; no metal at this end. The 1 mm overlap is short enough to print.
for a,b in [(1.5,5),(28,31.5)]:
 back=back.fuse(box(a,-2,seam,b,-.4,4.8))
 back=back.fuse(box(a,-.8,3.4,b,.8,4.8))
# Tail-end captive nut columns, wholly beyond the board's y=40 edge.
for x,y in F['centers']:
 boss=cyl(3.0,seam-K['floor_top'],x,y,K['floor_top'])
 back=back.fuse(boss)
 back=back.cut(cyl(F['clearance']/2,20,x,y,K['bottom']-.1))
 back=back.cut(hexprism(4.3,F['nut_height']+.3,x,y,F['nut_bottom']-.3))
 # Slide ordinary hex nuts in from the open inside, below a solid load-bearing roof.
 back=back.cut(box(x-2.15,40.0,F['nut_bottom']-.3,x+2.15,y,F['nut_bottom']+F['nut_height']))
# S1 outward actuator service notch; cover removal is the full SWD/probe service access.
back=back.cut(box(-3,32.9,.1,1.2,37.7,3.0)).removeSplitter()

# Front cover: front face prints flat on the bed; walls and the rear cup rise from it.
front=roundedbox(x0,y0,seam+.22,x1,y1,K['front'],2.5)
front=front.cut(roundedbox(x0+w+.22,-.6,seam+.20,x1-w-.22,y1-w-.22,K['front_ledge'],.68))
# Tail screw access and counterbores; the flat head-bearing surface is inside the part.
for x,y in F['centers']:
 front=front.fuse(cyl(3.0,K['front']-seam,x,y,seam))
 front=front.cut(cyl(F['clearance']/2,20,x,y,-1))
 front=front.cut(cyl(2.15,4,x,y,F['head_base']))
# PCB top clamps at its edge, clear of the antenna copper keepout and battery hardware.
for a,b in [(-.4,.75),(32.25,33.4)]:
 for c,d in ([(8,9),(19,20)] if a<0 else [(8,9),(38,39.2)]):front=front.fuse(box(a,c,.25,b,d,seam+.3))
# Plastic tongues slide beneath the back-shell lip; non-interference is checked independently.
for a,b in [(1.5,5),(28,31.5)]:
 front=front.cut(box(a-.25,-2.2,.65,b+.25,1.05,5.05))
 front=front.fuse(box(a-1.5,-.15,.3,b+1.5,.65,1.2))
 for c,d in [(a-1.5,a-.5),(b+.5,b+1.5)]:
  front=front.fuse(box(c,0,1.05,d,.65,1.9))
  front=front.fuse(box(c,-.8,1.7,d,.65,2.3))
# Raised cup has a continuous foam gasket land against the component-free PCB.
cx,cy=S['center']; cup=ring(Q['outer_diameter']/2,Q['inner_diameter']/2,K['front_ledge']-Q['gasket_compressed'],cx,cy,Q['gasket_compressed'])
front=front.fuse(cup)
# Three broad guides center the front tape rim; nothing touches the rear vents.
for angle in [90,210,330]:
 nib=box(cx+7.9,cy-.7,S['front_z']-.7,cx+9.0,cy+.7,K['front_ledge'])
 nib.rotate(V(cx,cy,0),V(0,0,1),angle);front=front.fuse(nib)
# Adhesive front rim sits on this annular ledge; integrated screen stays 0.75 mm clear.
aperture=12.2
front=front.cut(cyl(aperture/2,4,cx,cy,K['front_ledge']-.01))
# Two short 0.8 mm grille bars leave four broad acoustic openings.
for vertical in [False,True]:
 bar=box(cx-.4,cy-aperture/2,K['grille_back'],cx+.4,cy+aperture/2,K['front']) if vertical else box(cx-aperture/2,cy-.4,K['grille_back'],cx+aperture/2,cy+.4,K['front'])
 front=front.fuse(bar)
# Sealed two-wire feedthrough, facing the speaker solder lands outside the cup.
wire=Part.makeCylinder(1.1,6,V(cx+7.8,cy,3.75),V(1,0,0))
front=front.cut(wire)
# Deep top/side slot provides access to the outward-facing S1 lever.
front=front.cut(box(-3,32.9,.05,2.2,37.7,K['front']+.1)).removeSplitter()

add('Printed_back_shell',back,[.19,.25,.32],'printed')
add('Printed_front_cover',front,[.66,.74,.79],'printed')
board=box(0,0,-C['pcb']['thickness'],33,40,0)
# Mechanical NPTH guide holes are represented; routing vias stay a checked source detail.
for h in json.loads((ROOT/'source-geometry.snapshot.json').read_text())['holes']:
 if h['type']=='np_thru_hole':
  hx,hy=h['xy'];board=board.cut(cyl(h['diameter']/2,C['pcb']['thickness']+.02,hx,hy,-C['pcb']['thickness']-.01))
add('PCB_reference',board,[.11,.44,.28],'reference')
# Illustrative section: short rear boss and broad front frame.
# Undimensioned shoulder location is approximate; verify the full-body envelope separately.
magnet=cyl(5.5,.8,cx,cy,S['rear_z']);rim=cyl(7.5,2.8,cx,cy,S['rear_z']+.8)
add('Speaker_AS01508MR',union([magnet,rim]),[.20,.20,.22],'reference')
# Factory front tape is included in the 4.4 mm total envelope; screen sits 0.8 mm behind it.
add('Speaker_front_adhesive',ring(7.5,6.1,.8,cx,cy,S['front_z']-.8),[.9,.71,.22],'seal')
add('Rear_cup_gasket',ring(Q['gasket_outer_diameter']/2,Q['gasket_inner_diameter']/2,Q['gasket_compressed'],cx,cy,0),[.90,.56,.17],'seal')
cell=cyl(10,3.2,14,29,-4.8)
add('CR2032R_reference',cell,[.62,.64,.67],'reference')
# Holder bridge and feet are simplified primary-drawing solids, not a solid cell-sized block.
holder=box(1.3,24.235,-5.16,26.7,33.765,-4.91)
for x in [1.3,26.45]:holder=holder.fuse(box(x,24.235,-5.16,x+.25,33.765,-1.6))
add('BC2003_reference',holder,[.70,.72,.75],'reference')
# Stock KiCad STEP is transformed in the same clockwise PCB convention as the footprint.
switch=Part.Shape();switch.read(str(ROOT/'PCM12-reference.step'))
# KiCad STEP models use Y-up; the board interface uses PCB Y-down. Reflect before rotation.
switch=switch.mirror(V(0,0,0),V(0,1,0))
switch.rotate(V(0,0,0),V(0,0,1),-C['switch']['rotation_deg']);switch.translate(V(*C['switch']['center'],0))
add('Switch_PCM12_reference',switch,[.28,.28,.3],'reference')
for p in C['components']:
 x,y,z=p['min'];xx,yy,zz=p['max'];add('Component_'+p['ref'],box(x,y,z,xx,yy,zz),p.get('color',[.22,.23,.24]),'reference')
for i,(x,y) in enumerate(F['centers'],1):
 shaft=cyl(1,F['length'],x,y,F['head_base']-F['length']);head=cyl(1.9,2,x,y,F['head_base'])
 add('M2_screw_'+str(i),union([shaft,head]),[.56,.59,.62],'hardware')
 nut=hexprism(4,F['nut_height'],x,y,F['nut_bottom']).cut(cyl(1.0,2,x,y,F['nut_bottom']-.1))
 add('M2_nut_'+str(i),nut,[.58,.60,.62],'hardware')

doc.recompute();doc.saveAs(str(OUT/'calibration-source-A2-enclosure.FCStd'))
# Preserve native GUI colors when building headlessly, using FreeCAD's schema1 view metadata.
native=OUT/'calibration-source-A2-enclosure.FCStd';root=ET.Element('Document',SchemaVersion='1')
vp=ET.SubElement(root,'ViewProviderData',Count=str(len(doc.Objects)))
for ob in doc.Objects:
 view=ET.SubElement(vp,'ViewProvider',name=ob.Name,expanded='0');props=ET.SubElement(view,'Properties',Count='3')
 prop=ET.SubElement(props,'Property',name='Visibility',type='App::PropertyBool');ET.SubElement(prop,'Bool',value='true')
 for name,rgb in [('ShapeColor',metadata[ob.Name]['color']),('LineColor',[.12,.14,.16])]:
  prop=ET.SubElement(props,'Property',name=name,type='App::PropertyColor');v=[round(x*255) for x in rgb]
  ET.SubElement(prop,'PropertyColor',value=str((v[0]<<24)|(v[1]<<16)|(v[2]<<8)|255))
ET.SubElement(root,'Camera',settings='');tmp=native.with_suffix('.view-tmp')
with zipfile.ZipFile(native) as old,zipfile.ZipFile(tmp,'w',zipfile.ZIP_DEFLATED) as new:
 for item in old.infolist():
  if item.filename!='GuiDocument.xml':new.writestr(item,old.read(item.filename))
 new.writestr('GuiDocument.xml',ET.tostring(root,encoding='utf-8',xml_declaration=True))
tmp.replace(native)

Part.export(list(doc.Objects),str(OUT/'assembly-reference.step'))
prints={};meshes={}
for n,s in physical.items():
 meshes[n]=mesh(s,metadata[n]['color'])
 if metadata[n]['role']=='printed':
  name=n.replace('Printed_','').replace('_','-');shape=transform_print(s,n=='Printed_front_cover')
  Mesh.Mesh(shape.tessellate(.06)).write(str(OUT/(name+'.stl')))
  shape.exportStep(str(OUT/(name+'.step')))
  prints[name]=mesh(shape,metadata[n]['color'])
(OUT/'preview-meshes.json').write_text(json.dumps(meshes,separators=(',',':')))
(OUT/'print-meshes.json').write_text(json.dumps(prints,separators=(',',':')))
(OUT/'parts.json').write_text(json.dumps(metadata,indent=2)+'\n')
print(json.dumps({'status':'built','objects':len(physical),'printed_parts':len(prints),'case_dimensions_mm':[x1-x0,y1-y0,K['front']-K['bottom']],'output':str(OUT)},indent=2))
