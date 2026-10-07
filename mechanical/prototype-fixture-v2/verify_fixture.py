"""Read exported artifacts afresh; check print poses, fasteners and tie passages."""
from pathlib import Path
import importlib.util
import json
import math
import zipfile
import xml.etree.ElementTree as ET
import FreeCAD as App
import Part
import Mesh

ROOT=Path(__file__).resolve().parent
OUT=ROOT/'output'
P=json.loads((ROOT/'parameters.json').read_text())
REPORT={'revision':P['revision'],'checks':[]}

def check(name,ok,detail=None):
    REPORT['checks'].append({'check':name,'passed':bool(ok),'detail':detail})
    if not ok:raise AssertionError((name,detail))

spec=importlib.util.spec_from_file_location('fixture_geometry',ROOT/'build_fixture.py')
g=importlib.util.module_from_spec(spec);spec.loader.exec_module(g)
shapes={}
printability={'qualification':'CAD face/bed screen only. Projected roof bounds are not unsupported extrusion spans. No slicer toolpaths or support volume were evaluated.', 'parts':{}}
for path in sorted(OUT.glob('*.stl')):
    if 'debug' in path.name:continue
    name=path.stem
    mesh=Mesh.Mesh(str(path))
    check(name+' STL closed without self-intersections',mesh.isSolid() and not mesh.hasNonManifolds() and not mesh.hasSelfIntersections())
    shape=Part.read(str(path.with_suffix('.step')))
    shapes[name]=shape
    check(name+' STEP single valid solid',shape.isValid() and len(shape.Solids)==1)
    check(name+' print bottom at Z=0',abs(shape.BoundBox.ZMin)<1e-6,shape.BoundBox.ZMin)
    check(name+' printer envelope <=240mm',max(shape.BoundBox.XLength,shape.BoundBox.YLength,shape.BoundBox.ZLength)<=240)
    bed_area=0;roofs=[]
    for f in shape.Faces:
        normal=f.normalAt(0,0)
        if normal.z<-.95 and abs(f.BoundBox.ZMin)<1e-6 and abs(f.BoundBox.ZMax)<1e-6:
            bed_area+=f.Area
        if normal.z<-.7072 and f.BoundBox.ZMin>.2:
            roofs.append({'area_mm2':round(f.Area,4),'z_min_mm':round(f.BoundBox.ZMin,4),
                          'projected_bounds_xy_mm':[round(f.BoundBox.XLength,4),round(f.BoundBox.YLength,4)],
                          'surface_type':type(f.Surface).__name__})
    check(name+' has substantial flat bed contact',bed_area>20,round(bed_area,3))
    printability['parts'][name]={'bed_contact_area_mm2':round(bed_area,3),'elevated_downward_faces':roofs}
    print('Readback:',name,flush=True)

native=OUT/'prototype-fixture-v2.FCStd'
doc=App.openDocument(str(native))
features=[o for o in doc.Objects if o.TypeId=='Part::Feature']
check('native CAD shapes valid',all(o.Shape.isValid() for o in features),len(features))
with zipfile.ZipFile(native) as z:
    gui=ET.fromstring(z.read('GuiDocument.xml'))
    views=gui.find('ViewProviderData')
    check('native GUI metadata includes each object',int(views.attrib['Count'])==len(views)==len(doc.Objects))
    check('native GUI property counts valid',all(int(p.attrib['Count'])==len(p) for p in views.iter('Properties')))
# Controller support hardware must also clear every microphone part, not just the antenna.
assembly_features=[o for o in features if o.Name!='Fit_coupon']
for o in assembly_features:
    if o.Name=='Controller_tray' or o.Name.startswith(('Controller_spacer_','Controller_bench_foot_')):
        for other in assembly_features:
            if other.Name==o.Name:continue
            if o.Shape.BoundBox.intersect(other.Shape.BoundBox):
                overlap=o.Shape.common(other.Shape).Volume
                check(o.Name+' clears '+other.Name,overlap<1e-5,round(overlap,8))
assembly=Part.read(str(OUT/'prototype-assembly-reference.step'))
check('assembly STEP valid',assembly.isValid())
check('assembly STEP count matches native solids',len(assembly.Solids)==sum(len(o.Shape.Solids) for o in features if o.Name!='Fit_coupon'),len(assembly.Solids))

main=shapes['main-frame'].copy()
main.Placement=g.station_transform(0).inverse().multiply(main.Placement)
cartridge=shapes['microphone-cartridge-print-eight']
riser=shapes['height-riser-print-four']
D=P['dock_height_mm'];H=P['height_step_mm'];CB=P['cartridge_base_thickness_mm']
for high in (False,True):
    z=D+(H if high else 0)
    mount=cartridge.copy();mount.translate(App.Vector(0,0,z))
    parts=[main,mount]
    if high:
        r=riser.copy();r.translate(App.Vector(0,0,D));parts.append(r)
    fixture=Part.Compound(parts)
    board=g.pcb_module(z+g.SEAT)
    for n,(x,y) in enumerate(g.MOUNT_BOLTS):
        # Nominal shaft diameter and washer/head envelope, excluding actual threads.
        shaft=g.cyl(x,y,-8,1.5,z+CB+8)
        cap=g.cyl(x,y,z+CB,3.5,3.5)
        check(('high' if high else 'low')+' M3 mounting shaft '+str(n)+' clears printed structure',fixture.common(shaft).Volume<1e-5)
        check(('high' if high else 'low')+' M3 head/washer '+str(n)+' clears PCB',board.common(cap).Volume<1e-5)
    for x in (4,26):
        seat=z+g.SEAT
        screw=g.cyl(x,30,seat+P['pcb_thickness_reference_mm']-8,1,8)
        check(('high' if high else 'low')+' M2 clamp shaft '+str(x)+' clears print',fixture.common(screw).Volume<1e-5)

for high in (False,True):
    anchor=shapes['cable-anchor-high-print-four' if high else 'cable-anchor-low-print-four'].copy()
    anchor.translate(App.Vector(0,0,D))
    joined=Part.Compound([main,anchor])
    for y in (-19.5,-13.5):
        # Connected inverted-U route: transverse groove plus two upright passages.
        cross=g.box(7.1,y-1.25,D-1.8,10.9,2.5,1.6)
        ends=[g.box(x-1.25,y-1.2,D-1.7,2.5,2.4,anchor.BoundBox.ZMax-D+1.8) for x in (8.56,16.56)]
        passage=g.fuse([cross]+ends)
        check(('high' if high else 'low')+' tie loop '+str(y)+' continuous and empty',joined.common(passage).Volume<1e-5)
    for x,y in g.ANCHOR_BOLTS:
        screw=g.cyl(x,y,-8,1.5,D+3+8)
        check(('high' if high else 'low')+' anchor mounting shaft '+str(x)+' clear',joined.common(screw).Volume<1e-5)

# Three corner supports and head clearance remain visible in actual native pose.
controller=doc.getObject('Controller_board_reference').Shape
tray=doc.getObject('Controller_tray').Shape
check('native controller tray does not intersect board',tray.common(controller).Volume<1e-5)
REPORT['source_validation_checks']=len(json.loads((OUT/'validation.json').read_text())['checks'])
(OUT/'independent-readback-checks.json').write_text(json.dumps(REPORT,indent=2)+'\n')
(OUT/'printability-screen.json').write_text(json.dumps(printability,indent=2)+'\n')
print('Independent checks passed:',len(REPORT['checks']),flush=True)
