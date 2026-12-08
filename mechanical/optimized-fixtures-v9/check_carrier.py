"""Build the controller carrier alone and check it against the real E7 board and the printed frame.

usage: ./run-freecad.sh check_carrier.py [OUTDIR]
Writes controller-carrier.stl/.step and carrier-check.json to OUTDIR (default output/carrier-check/).
The frame it checks against is the exported one-piece frame in output/ (as printed: da116f5 until
the builder is rerun). Everything is in assembly coordinates, mm.

Real board: component side down, antenna edge at the rear, so KiCad (kx, ky) is at
(cx + 45 - kx, cy + 47 - ky) in plan (see build_fixture.CONTROLLER_SCREWS).
"""
import sys,json,math,hashlib
from pathlib import Path
import FreeCAD as App
import Part,Mesh
import build_fixture as B
from fixture_config import OUT,P,G
V=App.Vector
dest=Path(sys.argv[1]) if len(sys.argv)>1 else OUT/'carrier-check'
dest.mkdir(parents=True,exist_ok=True)
R={'checks':[]}
def check(name,ok,detail=None):
    R['checks'].append({'check':name,'passed':bool(ok),'detail':detail})
    print('PASS' if ok else 'FAIL',name,detail if detail is not None else '',flush=True)

cx,cy,cz=G['controller_bottom_face_xyz_mm'];CT=P['controller_carrier_top_z_mm'];CD=P['controller_carrier_thickness_mm']
local=B.carrier()
# Print part (bed at z 0), exactly as the builder exports it.
s=local.copy();bb=s.BoundBox;s.translate(V(-bb.XMin,-bb.YMin,-bb.ZMin))
check('valid single solid',s.isValid() and len(s.Solids)==1,len(s.Solids))
v,f=s.tessellate(P['mesh_tolerance_mm']);mesh=Mesh.Mesh([(v[a],v[b],v[c]) for a,b,c in f])
check('STL manifold, no self-intersections',mesh.isSolid() and not mesh.hasNonManifolds() and not mesh.hasSelfIntersections())
mesh.write(str(dest/'controller-carrier.stl'));s.exportStep(str(dest/'controller-carrier.step'))
R['print_bounds_mm']=[round(bb.XLength,3),round(bb.YLength,3),round(bb.ZLength,3)]
R['volume_cm3']=s.Volume/1000;R['mass_full_solid_g']=s.Volume/1000*P['material_density_g_cm3']
asm=B.copy_placed(local,App.Placement(V(cx,cy,CT),App.Rotation(V(1,0,0),180)))
back=cz            # board back (bare) face, faces the carrier
comp=cz-1.6        # component face

# Real board slab with its four holes.
holes=[(cx+dx,cy+dy) for dx,dy in B.CONTROLLER_SCREWS]
board=B.box(cx-45,cy-47,comp,90,94,1.6).cut(B.fuse([B.cylinder(x,y,comp-1,1.6,4) for x,y in holes]))
check('carrier does not enter the board',asm.common(board).Volume<1e-6,asm.common(board).Volume)

# 1. Contact only on four annular seats on the hole pads (pad copper Ø6.4).
skin=B.box(cx-60,cy-100,back,120,200,0.01)
touch=asm.common(skin)
pads=B.fuse([B.cylinder(x,y,back-1,3.2,2).cut(B.cylinder(x,y,back-2,1.6,4)) for x,y in holes])
check('board contact only inside the four Ø6.4 hole pads',touch.cut(pads).Volume<1e-7,round(touch.cut(pads).Volume,9))
check('all four seats touch the board',len(touch.Solids)==4,len(touch.Solids))
seat_r=P['controller_seat_diameter_mm']/2
R['contact_area_mm2_each']=round(touch.Volume/0.01/4,2)
# Gap from the plate underside to the back face, away from the seats.
plate=asm.cut(B.fuse([B.cylinder(x,y,back-1,seat_r+1e-3,CT-back+2) for x,y in holes]))
gap=plate.BoundBox.ZMin-back
underside=min(face.BoundBox.ZMin for face in plate.Faces if face.BoundBox.ZLength<1e-6 and face.BoundBox.ZMin<CT-CD+1e-6)-back
check('plate underside clears the back face by >= 1.5 mm away from the seats',underside>=1.5,round(underside,4))
R['plate_gap_to_back_face_mm']=round(underside,4)
# Plan clearance to every through-hole field (pins, pegs, legs) on the back face.
fields={}
for name,(x0,x1,y0,y1) in B.CONTROLLER_THT_FIELDS.items():
    prism=B.box(cx+x0,cy+y0,back,x1-x0,y1-y0,CT-back)
    d=asm.distToShape(prism)[0];fields[name]=round(d,3)
    check('no plastic over through-hole field '+name,d>=0.2,round(d,3))
R['tht_field_plan_clearance_mm']=fields

# 2. Antenna keep-out (unchanged: the antenna stays at the rear).
ab=B.H['controller']['antenna_expanded_box_relative_bottom']
ant=B.box(cx+ab['x'][0],cy+ab['y'][0],cz+ab['z'][0],ab['x'][1]-ab['x'][0],ab['y'][1]-ab['y'][0],ab['z'][1]-ab['z'][0])
check('antenna keep-out clear',asm.common(ant).Volume<1e-6,round(asm.distToShape(ant)[0],3))
R['antenna_box_clearance_mm']=round(asm.distToShape(ant)[0],3)

# 3. Cable capsules (route geometry; labels change but positions are within 0.12 mm).
cab=json.loads((B.ROOT/P['cables_file']).read_text())
worst=1e9
for c in cab['cables']:
    vs=c['polyline_xyz_mm']
    for k in range(len(vs)-1):
        r=6 if k in (0,len(vs)-2) else 3
        t=B.capsule(vs[k],vs[k+1],r);d=asm.distToShape(t)[0];worst=min(worst,d)
        if asm.BoundBox.intersect(t.BoundBox):
            check('cable %s segment %d (r %g) clear'%(c['controller_port'],k,r),asm.common(t).Volume<1e-6,round(d,3))
R['cable_capsule_min_clearance_mm']=round(worst,3)

# 4. RJ45 plug bodies at the real mouths: 12 wide, mouth centre -7 below the back face, 4 below and
#    7.5 above the centre (latch on the board side, worst case), 25 mm out from the mouth.
mouths={}
for kx in (8.5,81.5):
    for ky in ((24,44,64,84) if kx==8.5 else (17,37,57,77)):
        side=1 if kx==8.5 else -1   # J14-J17 at the real right edge
        y=cy+47-(ky-3.56*side)
        mouths[(kx,ky)]=(cx+44.5*side,y)
plug_min=1e9
for (kx,ky),(x,y) in mouths.items():
    side=1 if x>cx else -1;mz=back-B.H['controller']['mouth_z_below_bottom_face']
    plug=B.box(x if side>0 else x-25,y-6,mz-4,25,12,11.5)
    d=asm.distToShape(plug)[0];plug_min=min(plug_min,d)
    check('RJ45 plug envelope clear at (%.1f, %.1f)'%(x,y),d>0.5,round(d,3))
R['rj45_plug_envelope_min_clearance_mm']=round(plug_min,3)

# 5. USB-C plug at the real J1 (KiCad 13, 3.19): 13 wide, 8 tall centred 1.63 below the component
#    face (3.26 mm receptacle), from the rear edge 40 mm back; plus the finger zone over it.
ux,uy=cx+45-13,cy+47
usb=B.box(ux-6.5,uy-1,comp-1.63-4,13,40,8)
d=asm.distToShape(usb)[0]
check('USB-C plug envelope clear',d>0.5,round(d,3))
R['usb_c_xy_mm']=[round(ux,3),round(uy,3)];R['usb_plug_clearance_mm']=round(d,3)
grip=B.box(ux-9,uy,comp-6,18,30,6+CT-comp+1)    # finger grip zone around the plug up to the carrier top
check('USB-C grip zone (18 wide, 30 deep, rear edge) has no carrier material',asm.common(grip).Volume<1e-6,round(asm.distToShape(grip)[0],3))

# 6. Printed frame (as exported in output/, i.e. as printed) vs the carrier and the controller hardware.
A=json.loads((OUT/'validation.json').read_text())['parts']['array-frame-one-piece']
frame=Part.read(str(OUT/'array-frame-one-piece.step'));ox,oy,oz=A['print_offset_mm'];frame.translate(V(-ox,-oy,-oz))
R['frame_step_sha256']=hashlib.sha256((OUT/'array-frame-one-piece.step').read_bytes()).hexdigest()
check('carrier clear of the printed frame',asm.common(frame).Volume<1e-6,round(asm.distToShape(frame)[0],3))
stack={}
L=20   # M3x20, the only controller screw
for name,(x,y) in zip(B.CONTROLLER_HOLES_KICAD,holes):
    tip=comp+L
    shank=B.cylinder(x,y,comp,1.5,L);wider=B.cylinder(x,y,comp,2.0,L)
    nut=B.hexagon(x,y,CT+.5,5.5,4);washer=B.cylinder(x,y,CT,3.5,.5)
    for part,shape in (('M3x20 shank',shank),('r 2 mm around the screw axis',wider),('locknut',nut),('washer',washer)):
        vol=frame.common(shape).Volume
        check('%s %s clear of the printed frame'%(name,part),vol<1e-6,round(vol,6))
    stack[name]={'axis_xy_mm':[round(x,4),round(y,4)],'relative_to_board_centre_mm':list(B.CONTROLLER_SCREWS[list(B.CONTROLLER_HOLES_KICAD).index(name)]),
        'tip_z_mm':round(tip,4),'frame_clearance_from_axis_mm':round(frame.distToShape(B.cylinder(x,y,comp,1e-3,L))[0],3)}
thread_past=L-(1.6+(CT-back)+0.5+4)
check('M3x20: >= 1.5 mm of thread past the locknut',thread_past>=1.5,round(thread_past,4))
R['screw_stack']={'screw':'M3x20 SHCS, head on the component face','board':1.6,'seat_plus_plate':round(CT-back,4),'washer':0.5,
    'locknut':4.0,'thread_past_locknut':round(thread_past,4),'tip_z':round(comp+L,4),'locknut_top_z':CT+4.5,'holes':stack}
# Rod nut stacks unchanged: carrier upper nut top vs frame lower nut bottom.
R['rod_stack_gap_mm']=round((P['frame_bottom_z_mm']-.5-2.4)-(CT+.5+2.4),3)
check('rod nut stacks: gap between carrier upper nut and frame lower nut',R['rod_stack_gap_mm']>=2,R['rod_stack_gap_mm'])

# 7. Printability: the plate prints on the bed with the seats up; every downward face is on the bed.
# Direct test: every face pointing down is on the bed.
down=[f for f in s.Faces if f.Surface.__class__.__name__=='Plane' and f.normalAt(0,0).z<-0.99 and f.BoundBox.ZMax>1e-6]
check('no downward-facing face above the bed (no overhangs, no roofs)',not down,[round(f.BoundBox.ZMin,3) for f in down])
R['passed']=all(c['passed'] for c in R['checks']);R['count']=len(R['checks'])
(dest/'carrier-check.json').write_text(json.dumps(R,indent=2)+'\n')
print('carrier checks',R['count'],'failed',sum(not c['passed'] for c in R['checks']),flush=True)
