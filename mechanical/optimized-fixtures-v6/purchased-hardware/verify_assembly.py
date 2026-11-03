"""Read back the purchased-hardware assembly and check placement/clearance."""
import csv
import hashlib
import json
import math
from pathlib import Path
import sys
import FreeCAD as A
import Part

HERE = Path(__file__).resolve().parent
layout = sys.argv[1] if len(sys.argv) > 1 else 'long-05'
directory = HERE / layout
variant = HERE.parent / 'variants' / layout
p = json.loads((variant/'parameters.json').read_text())
g = json.loads((variant/p['geometry_file']).read_text())
base_path = variant/'output'/p['native_filename']
report = json.loads((directory/'hardware-assembly.json').read_text())
assert hashlib.sha256(base_path.read_bytes()).hexdigest() == report['base_assembly_sha256']
base = A.openDocument(str(base_path))
new = A.openDocument(str(directory/f'optimized-fixture-v6-{layout}-purchased-hardware.FCStd'))
original = {o.Name:o.Shape for o in base.Objects if o.TypeId == 'Part::Feature'}
objects = {o.Name:o for o in new.Objects if o.TypeId == 'Part::Feature'}
checks = []
for name, shape in original.items():
    if name.startswith('Metal_'): continue
    actual = objects[name].Shape
    assert abs(shape.Volume-actual.Volume) < 1e-6, name
    assert max(abs(getattr(shape.BoundBox,k)-getattr(actual.BoundBox,k)) for k in ('XMin','XMax','YMin','YMax','ZMin','ZMax')) < 1e-6, name
    checks.append(name+' retained geometry/pose')
expected = {r['part_number']:int(r['installed_quantity']) for r in csv.DictReader((HERE/'shopping-list.csv').open()) if r['part_number']!='70215K61'}
actual = {k:sum(getattr(o,'SupplierPartNumber',None)==k for o in objects.values()) for k in expected}
assert expected == actual
assert not any(n.startswith('Metal_') for n in objects)
checks.append('All 226 rigid purchased parts counted; old metal removed')
fixtures = {n:o.Shape for n,o in objects.items() if not n.startswith('Purchased_') and not n.startswith(('Microphone_','Module_','MEMS_','Controller_board','Controller_components'))}
electronics = {n:o.Shape for n,o in objects.items() if n.startswith(('Microphone_','Module_','MEMS_','Controller_board','Controller_components'))}
# The original controller envelope fills the whole PCB, including mounting
# holes. Prove its three 3 mm-radius head/washer neighborhoods are clear in
# the actual E7 footprints before relieving this conservative proxy locally.
repo=HERE.parents[2]
sys.path.insert(0,str(repo/'tools'))
from audit_board import parse,children,child,value
pcb_path=repo/p['source_board_paths']['controller']
pcb=parse(pcb_path)
bounds=[]
for fp in children(pcb,'footprint'):
    ref=next((v[2] for v in children(fp,'property') if v[1]=='Reference'),'')
    at=child(fp,'at');x,y=map(float,at[1:3]);angle=math.radians(float(at[3]) if len(at)>3 else 0)
    def world(px,py): return (x+math.cos(angle)*px+math.sin(angle)*py,y-math.sin(angle)*px+math.cos(angle)*py)
    points=[]
    for e in fp:
        if not isinstance(e,list) or not e: continue
        if e[0].startswith('fp_') and value(e,'layer')=='F.CrtYd':
            if e[0]=='fp_circle':
                c=list(map(float,child(e,'center')[1:3]));end=list(map(float,child(e,'end')[1:3]));r=math.dist(c,end)
                points.extend(world(c[0]+dx*r,c[1]+dy*r) for dx,dy in ((-1,-1),(1,-1),(-1,1),(1,1)))
            else:
                assert e[0]!='fp_arc', 'Add full arc bounds before using this courtyard audit'
                for key in ('start','mid','end'):
                    v=child(e,key)
                    if len(v)>2: points.append(world(float(v[1]),float(v[2])))
                points.extend(world(float(v[1]),float(v[2])) for v in children(child(e,'pts'),'xy'))
        if e[0]=='pad':
            atp=child(e,'at');size=child(e,'size')
            if len(atp)>2 and len(size)>2:
                px,py=map(float,atp[1:3]);sx,sy=map(float,size[1:3]);r=math.hypot(sx,sy)/2
                points.extend(world(px+dx*r,py+dy*r) for dx,dy in ((-1,-1),(1,-1),(-1,1),(1,1)))
    if points: bounds.append((ref,(min(a for a,b in points),min(b for a,b in points),max(a for a,b in points),max(b for a,b in points))))
mount_clearance=[]
cx,cy,cz=g['controller_bottom_face_xyz_mm']
for ref,mx,my in (('H1',4,5),('H2',85.5,5),('H3',25,89)):
    distances=sorted((math.hypot(max(x0-mx,0,mx-x1),max(y0-my,0,my-y1)),name) for name,(x0,y0,x1,y1) in bounds if name!=ref)
    assert distances[0][0]>3, (ref,distances[:3])
    mount_clearance.append({'hole':ref,'nearest_footprint':distances[0][1],'conservative_distance_mm':distances[0][0],'hardware_radius_mm':3})
    electronics['Controller_components']=electronics['Controller_components'].cut(Part.makeCylinder(3.0001,20,A.Vector(cx+mx-45,cy+47-my,cz-18)))
checks.append('E7 footprints and pads clear all three controller head/washer neighborhoods')
collisions = []
for name,o in objects.items():
    if not name.startswith('Purchased_'): continue
    s=o.Shape
    assert s.isValid(), o.Label
    for n,t in {**fixtures,**electronics}.items():
        if not s.BoundBox.intersect(t.BoundBox): continue
        volume=s.common(t).Volume
        if volume>1e-5: collisions.append({'part':o.Label,'other':n,'intersection_mm3':volume})
    print('Checked',o.Label,flush=True)
assert not collisions, collisions
checks.append('Every rigid part clears printed geometry and electronics')
# The new protruding rod sections must clear cable envelopes and antenna space.
hardware=json.loads((variant/p['hardware_file']).read_text())
ab=hardware['controller']['antenna_expanded_box_relative_bottom']
cx,cy,cz=g['controller_bottom_face_xyz_mm']
antenna=Part.makeBox(ab['x'][1]-ab['x'][0],ab['y'][1]-ab['y'][0],ab['z'][1]-ab['z'][0],A.Vector(cx+ab['x'][0],cy+ab['y'][0],cz+ab['z'][0]))
cables=json.loads((variant/p['cables_file']).read_text())
for n,o in objects.items():
    if not n.startswith('Purchased_'): continue
    s=o.Shape
    if s.BoundBox.intersect(antenna.BoundBox): assert s.common(antenna).Volume<1e-5,o.Label
    if o.SupplierPartNumber!='2808-0004-0090': continue
    for route in cables['cables']:
        points=route['polyline_xyz_mm']
        for i,(a,b) in enumerate(zip(points,points[1:])):
            start,end=A.Vector(*a),A.Vector(*b)
            delta=end-start;r=6 if i in (0,len(points)-2) else 3
            tube=Part.makeCylinder(r,delta.Length,start,delta).fuse(Part.makeSphere(r,start)).fuse(Part.makeSphere(r,end))
            if s.BoundBox.intersect(tube.BoundBox): assert s.common(tube).Volume<1e-5,o.Label
checks.append('All purchased hardware clears expanded antenna exclusion; 90 mm rods clear cable envelopes')
result={'checks':checks,'passed':True,'controller_pcb_sha256':hashlib.sha256(pcb_path.read_bytes()).hexdigest(),'controller_mount_clearance':mount_clearance,'supplier_cad_complete':report['supplier_cad_complete'],'missing_supplier_models':report['missing_supplier_models'],'limitations':['Most hardware remains explicitly labeled dimensional proxies until McMaster CAD can be retrieved.','No physical fit, tolerances, acoustic scattering or printer qualification.','Clamped mating hardware/threads are not interference-checked against one another.','Controller whole-board envelope is relieved only at PCB-verified head/washer neighborhoods; actual component heights are not modeled.']}
(directory/'readback-verification.json').write_text(json.dumps(result,indent=2)+'\n')
print('PASS',len(checks),'checks; supplier CAD complete:',report['supplier_cad_complete'])
