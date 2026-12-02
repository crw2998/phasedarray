"""FreeCAD 1.0 optimized-fixture v9: exact long-05 acoustic positions on a one-piece frame.

All individual exports are in print pose, mm. The acoustic opening faces +Z.
v9 prints the eight towers integral with a single frame: no tower or crossbar
screws, no printed keys, no M2 nuts. Board clamp screws thread into pilots.
"""
from pathlib import Path
import csv,hashlib,json,math,xml.etree.ElementTree as ET,zipfile
import FreeCAD as App
import Part,Mesh
from fixture_config import ROOT,OUT,P,G,SOURCE,LAYOUT
import frame_layout as FL
CABLES=json.loads((ROOT/P['cables_file']).read_text())
H=json.loads((ROOT/P['hardware_file']).read_text())
# Cable ends from the real boards and the station -> port plan (route_harness.py writes the same
# data to inputs/connector-endpoints.json; the builder checks that file is current).
ENDPOINTS={'cables':FL.connector_endpoints()}
MOD=H['module']
SEAT_ORIGIN=FL.SEAT_ORIGIN;REAL_PORT=FL.REAL_PORT;seat=FL.seat
V=App.Vector;Z=P['frame_bottom_z_mm'];T=P['frame_thickness_mm'];END=P['crossbar_y_mm']
OX=P['brace_outer_x_mm']
W=P['frame_member_width_mm'];D=P['frame_member_depth_mm']
# Tower-foot top, global z, per tower (frame_layout.foot_top): v8's level (frame
# top + tower base) for the low towers; the member top for the towers listed in
# tower_feet_full_depth_stations (the tall ones), so members run through them at full depth.
STAND=FL.rods()
# Controller M3x20 screw axes, offset from the controller bottom-face origin (board centre),
# x right, y rear, for the REAL board: component side down, antenna edge (KiCad y 0) at the rear.
# Seen from above, that is the back face, so KiCad (kx, ky) maps to (45 - kx, 47 - ky).
# H1 (4,5), H2 (85.5,5), H3 (25,89), H4 (60.5,89). Until 2026-12-01 the CAD used (kx - 45, 47 - ky),
# the component-side view, which mirrored the board: (-41,42), (40.5,42), (-20,-42).
CONTROLLER_HOLES_KICAD={k:tuple(v) for k,v in H['controller']['mounting_holes_kicad'].items()}
CONTROLLER_SCREWS=tuple((45-kx,47-ky) for kx,ky in CONTROLLER_HOLES_KICAD.values())
# Back-face (carrier-side) through-hole fields of the real board: the solder tails, shield and
# peg holes of the RJ45s, the USB-C shell legs and the 2x4 header, as (x0,x1,y0,y1) in the same
# axes, from the E7 pads (pad outline, NPTH drill) in mic-controller.kicad_pcb. The carrier keeps
# out of these in plan, so no plastic sits over a pin or solder joint.
CONTROLLER_THT_FIELDS={'RJ45 J14-J17 (ports 1A-2B)':(33.97,40.66,-42.72,35.84),
    'RJ45 J18-J21 (ports 3A-4B)':(-40.67,-33.97,-42.84,35.72),
    'USB-C J1 shell legs':(27.23,36.78,39.71,45.74),'2x4 header J3':(-26.89,-22.65,0.53,9.85)}
PRINTS={};MODELS={};COLORS={};AUDIT={'revision':P['revision'],'checks':[],'parts':{}}
def check(name, ok, detail=None):
    AUDIT['checks'].append({'check':name,'passed':bool(ok),'detail':detail})
    if not ok: raise AssertionError((name, detail))

def box(x,y,z,dx,dy,dz): return Part.makeBox(dx,dy,dz,V(x,y,z))

def cylinder(x,y,z,r,h): return Part.makeCylinder(r,h,V(x,y,z))

def fuse(shapes): return shapes[0].multiFuse(shapes[1:]).removeSplitter() if len(shapes)>1 else shapes[0]

def hole(x,y,d,z=-1,h=200): return cylinder(x,y,z,d/2,h)

def hexagon(x,y,z,flats,h):
    radius=flats/math.sqrt(3)
    pts=[V(x+radius*math.cos(math.radians(30+60*i)),y+radius*math.sin(math.radians(30+60*i)),z) for i in range(6)]
    return Part.Face(Part.makePolygon(pts+[pts[0]])).extrude(V(0,0,h))

def slot(x,y,z,d,extra,h):
    return fuse([cylinder(x-extra/2,y,z,d/2,h),cylinder(x+extra/2,y,z,d/2,h),box(x-extra/2,y-d/2,z,extra,d,h)])

def bar(a,b,width,z,h):
    delta=V(b[0]-a[0],b[1]-a[1],0)
    s=box(0,-width/2,z,delta.Length,width,h)
    s.rotate(V(),V(0,0,1),math.degrees(math.atan2(delta.y,delta.x)))
    s.translate(V(a[0],a[1],0))
    return s

def prism(pts,z,h):
    vs=[V(x,y,z) for x,y in pts]
    return Part.Face(Part.makePolygon(vs+[vs[0]])).extrude(V(0,0,h))

def copy_placed(shape, placement):
    result=shape.copy();result.Placement=placement.multiply(result.Placement)
    return result

def module_placement(i, z, origin=None):
    """Seat frame of station i -> global. Seat-frame `origin` (default module_seat_frame_port_xy_mm,
    the real port) lands on the assessed coordinate; origin=FL.AS_BUILT_ORIGIN gives Cole's da116f5 print."""
    beta=G['module_yaw_deg'][i];ox,oy=origin or SEAT_ORIGIN
    rotation=App.Rotation(V(0,0,1),beta).multiply(App.Rotation(V(1,0,0),180))
    port=rotation.multVec(V(ox,oy,0))
    point=G['positions_mm'][i]
    return App.Placement(V(point[0]-port.x,point[1]-port.y,z),rotation)

def xy(i, point):
    v=module_placement(i,0).multVec(V(*point,0))
    return v.x,v.y

def board_prism(i,x0,x1,y0,y1,z,h):
    """Plan rectangle in board-local coordinates of station i, extruded in global z."""
    return prism([xy(i,p) for p in ((x0,y0),(x1,y0),(x1,y1),(x0,y1))],z,h)

def carrier_layout():
    """Plan of the controller carrier in its local print axes: operating (x, -y) about the board
    centre, z up from the carrier top face (z = 0 is the face on the bed, at the rods' nut stack).

    2026-12-01 (real-board handedness): four seats on the real H1-H4 holes. The plate stays
    controller_carrier_thickness_mm thick and clears the board's back face by the rest of the
    old stack height; only the four annular seats touch the board, on the hole pads. In plan the
    plate keeps out of every through-hole field (CONTROLLER_THT_FIELDS): the side bars run
    outboard of the RJ45 pin/peg columns, the front bar along the front edge below them, and
    the rear arms outboard of the USB-C plug.
    """
    cx,cy,cz=G['controller_bottom_face_xyz_mm']
    sx=P['controller_carrier_side_bar_x_mm'];fy=P['controller_carrier_front_bar_y_mm']
    mount=[(x,-y) for x,y in CONTROLLER_SCREWS]
    rear=-(END-cy);back=(0-cx,rear)
    front_rods=[(-OX-cx,END+cy),(OX-cx,END+cy)]
    corners={'front_left':(-sx,fy),'front_right':(sx,fy),'rear_left':(-sx,rear),'rear_right':(sx,rear)}
    narrow=P['controller_carrier_board_bar_width_mm'];wide=P['controller_carrier_arm_width_mm']
    segments=[(corners['rear_left'],corners['front_left'],narrow),(corners['rear_right'],corners['front_right'],narrow),
              (corners['front_left'],corners['front_right'],narrow),(corners['rear_left'],corners['rear_right'],wide),
              (corners['front_left'],front_rods[0],wide),(corners['front_right'],front_rods[1],wide)]
    # Short spurs from the front-edge holes (H3, H4) to the front bar.
    segments += [((x,y),(x,fy),wide) for x,y in mount if y>0]
    return dict(mount=mount,back=back,front_rods=front_rods,corners=corners,segments=segments)


def carrier():
    cx,cy,cz=G['controller_bottom_face_xyz_mm']
    L=carrier_layout();mount=L['mount']
    base=P['controller_carrier_thickness_mm']
    seat=P['controller_carrier_top_z_mm']-cz   # carrier top face to the board's back face
    pieces=[bar(a,b,w,0,base) for a,b,w in L['segments']]
    pieces += [cylinder(x,y,0,w/2,base) for a,b,w in L['segments'] for x,y in (a,b)]
    # Plate boss under each washer (OD 7) and an annular seat, the only contact with the board.
    pieces += [cylinder(x,y,0,P['controller_carrier_hole_boss_radius_mm'],base) for x,y in mount]
    pieces += [cylinder(x,y,base,P['controller_seat_diameter_mm']/2,seat-base) for x,y in mount]
    pieces += [cylinder(x,y,0,7,base) for x,y in L['front_rods']+[L['back']]]
    cuts=[hole(x,y,P['m3_clearance_mm']) for x,y in mount+L['front_rods']+[L['back']]]
    return fuse(pieces).cut(fuse(cuts)).removeSplitter()

def foot():
    height=P['foot_height_mm']
    return Part.makeCone(12,7,height).cut(fuse([hole(0,0,3.6,2,height),hexagon(0,0,height-2.7,5.8,2.8)])).removeSplitter()


def seat_box(kx0,kx1,ky0,ky1,z,h):
    """Box over a KiCad (component-side view) rectangle of the D2 board, in the real board's seat frame."""
    x0,x1=FL.seat_x_bounds(kx0,kx1)
    return box(x0,ky0,z,x1-x0,ky1-ky0,h)


def module_holes_local():
    """Cutters for the real D2 board's holes in the seat frame (KiCad holes mirrored, and the 0.8 mm port)."""
    holes=[]
    for name,d in MOD['holes_kicad'].items():
        x,y=seat(*d['xy'])
        holes.append(slot(x,y,-1,2,1,4) if d['shape'].startswith('slot') else hole(x,y,float(d['shape'].split()[-1])))
    holes.append(hole(*REAL_PORT,.8))
    return holes


def module_board_local():
    """The real D2 board in the seat frame (z 0 = acoustic face, 1.6 = component face)."""
    return box(0,0,0,30,34,1.6).cut(fuse(module_holes_local())).removeSplitter()


def module_board(i,origin=None):
    return copy_placed(module_board_local(),module_placement(i,G['positions_mm'][i][2],origin))


def module_parts_local():
    """Real D2 component bodies in the seat frame (KiCad bounds mirrored): RJ45 J1 and MEMS MK1."""
    (jx0,jx1),(jy0,jy1)=MOD['rj45_body_local_xy_bounds'];(mx0,mx1),(my0,my1)=MOD['mems_local_xy_bounds']
    return {'Module_RJ45':seat_box(jx0,jx1,jy0,jy1,1.6,MOD['rj45_height_below_component_face']),
            'MEMS_body':seat_box(mx0,mx1,my0,my1,1.6,MOD['mems_height_below_component_face'])}


def electronics(origin=None):
    result={}
    for i,point in enumerate(G['positions_mm']):
        place=module_placement(i,point[2],origin)
        result['Microphone_board_'+str(i+1)]=module_board(i,origin)
        for name,shape in module_parts_local().items():result[name+'_'+str(i+1)]=copy_placed(shape,place)
        # Verified component-free NPTH neighborhoods (the four holes are symmetric about x = 15,
        # so this proxy is the same for the mirrored real board).
        proxy=box(0,0,1.6,30,34,2.5)
        proxy=proxy.cut(fuse([cylinder(px,py,1.5,3.1,2.7) for px,py in [(4,25),(26,25),(4,30),(26,30)]]))
        result['Module_other_components_'+str(i+1)]=copy_placed(proxy,place)
    x,y,z=G['controller_bottom_face_xyz_mm']
    ctrl=box(x-45,y-47,z-1.6,90,94,1.6)
    cuts=[hole(x+px,y+py,3.2,z-2,3) for px,py in CONTROLLER_SCREWS]
    result['Controller_board']=ctrl.cut(fuse(cuts)).removeSplitter()
    result['Controller_components']=box(x-45,y-47,z-15.6,90,94,14)
    # Real USB-C receptacle (rear edge, x +32) and the RJ45 jack bodies with their real labels.
    U=H['controller']['usb_c_receptacle'];ux,uy=H['controller']['usb_c_xy']
    result['Controller_USB_C']=box(x+ux-U['width_mm']/2,y+47-U['depth_mm']+.3,z-1.6-U['height_mm'],U['width_mm'],U['depth_mm'],U['height_mm'])
    for port,(px,py) in H['controller']['port_mouths_xy'].items():
        side=1 if px>0 else -1
        result['Controller_RJ45_'+port]=box(x+px-side*21 if side>0 else x+px,y+py-8,z-1.6-13.6,21,16,13.6)
    return result

def add(name,shape,color=(.18,.43,.67)):
    MODELS[name]=shape;COLORS[name]=color

def export(name,shape,quantity=1,test=False):
    check(name+' valid single solid',shape.isValid() and len(shape.Solids)==1,len(shape.Solids))
    bounds=shape.BoundBox
    check(name+' bed at Z0',abs(bounds.ZMin)<1e-7,bounds.ZMin)
    check(name+' fits print envelope',max(bounds.XLength,bounds.YLength,bounds.ZLength)<=P['printer_max_part_bounds_mm'],[bounds.XLength,bounds.YLength,bounds.ZLength])
    vertices,faces=shape.tessellate(P['mesh_tolerance_mm'])
    mesh=Mesh.Mesh([(vertices[a],vertices[b],vertices[c]) for a,b,c in faces])
    check(name+' manifold and no intersections',mesh.isSolid() and not mesh.hasNonManifolds() and not mesh.hasSelfIntersections())
    mesh.write(str(OUT/(name+'.stl')))
    shape.exportStep(str(OUT/(name+'.step')))
    PRINTS[name]=shape
    AUDIT['parts'][name]={'quantity':quantity,'test_only':test,'volume_cm3_each':shape.Volume/1000,
        'mass_g_full_solid_each':shape.Volume/1000*P['material_density_g_cm3'],
        'bounds_mm':[bounds.XLength,bounds.YLength,bounds.ZLength],'triangles':len(faces)}
    print('exported',name,flush=True)

def no_overlap(name,a,b):
    if not a.BoundBox.intersect(b.BoundBox):return
    overlap=a.common(b).Volume
    check(name,overlap<1e-5,round(overlap,8))

def capsule(a,b,r):
    start,end=V(*a),V(*b);delta=end-start
    return Part.makeCylinder(r,delta.Length,start,delta).fuse(Part.makeSphere(r,start)).fuse(Part.makeSphere(r,end))

def mesh_data(models, colors):
    output={}
    for name,shape in models.items():
        vertices,faces=shape.tessellate(.24)
        output[name]={'color':colors.get(name,[.18,.43,.67]),
            'vertices':[[round(p.x,4),round(p.y,4),round(p.z,4)] for p in vertices], 'faces':faces}
    return output

def save_headless_view_metadata(doc, path):
    """Optional GUI presentation using FreeCAD's schema-1 persistence format.

    See FreeCAD 1.0 src/Gui/Document.cpp SaveDocFile/RestoreDocFile.
    Shapes/application data remain untouched; no GUI/native rendering required.
    """
    root=ET.Element('Document',SchemaVersion='1')
    data=ET.SubElement(root,'ViewProviderData',Count=str(len(doc.Objects)))
    for obj in doc.Objects:
        view=ET.SubElement(data,'ViewProvider',name=obj.Name,expanded='0')
        color=COLORS.get(obj.Name)
        props=ET.SubElement(view,'Properties',Count='3' if color else '1')
        prop=ET.SubElement(props,'Property',name='Visibility',type='App::PropertyBool')
        ET.SubElement(prop,'Bool',value='false' if obj.Name in ('Fit_coupon','Design_inputs') else 'true')
        if color:
            for name,rgb in [('ShapeColor',color),('LineColor',(.12,.14,.16))]:
                prop=ET.SubElement(props,'Property',name=name,type='App::PropertyColor')
                values=[round(v*255) for v in rgb]
                packed=(values[0]<<24)|(values[1]<<16)|(values[2]<<8)|255
                ET.SubElement(prop,'PropertyColor',value=str(packed))
    ET.SubElement(root,'Camera',settings='')
    content=ET.tostring(root,encoding='utf-8',xml_declaration=True)
    temp=path.with_suffix('.view-tmp')
    with zipfile.ZipFile(path) as old,zipfile.ZipFile(temp,'w',zipfile.ZIP_DEFLATED) as new:
        for item in old.infolist():
            if item.filename!='GuiDocument.xml':new.writestr(item,old.read(item.filename))
        new.writestr('GuiDocument.xml',content)
    temp.replace(path)

def save_native():
    doc=App.newDocument('OptimizedFixtureV9'+LAYOUT.replace('-',''))
    group=doc.addObject('App::DocumentObjectGroup','Printed_assembly')
    refs=doc.addObject('App::DocumentObjectGroup','Reference_electronics_and_hardware')
    for name,shape in MODELS.items():
        obj=doc.addObject('Part::Feature',name);obj.Label=name.replace('_',' ');obj.Shape=shape
        reference=name.startswith(('Microphone_','Module_','MEMS_','Metal_','Fastener_')) or (name.startswith('Controller_') and name!='Controller_carrier')
        (refs if reference else group).addObject(obj)
        obj.addProperty('App::PropertyString','Purpose');obj.Purpose='Reference: do not print' if reference else 'Assembled operating pose; print separate STL'
        if App.GuiUp:obj.ViewObject.ShapeColor=COLORS[name]
    doc.recompute();path=OUT/P['native_filename'];doc.saveAs(str(path))
    if not App.GuiUp:save_headless_view_metadata(doc,path)
    Part.Compound(list(MODELS.values())).exportStep(str(OUT/'assembly-reference.step'))

def upright_module_place(i):
    base=module_placement(i,G['positions_mm'][i][2]).Base
    return App.Placement(base,App.Rotation(V(0,0,1),G['module_yaw_deg'][i]))


def xzbrace(y,a,b,width,depth):
    dx,dz=b[0]-a[0],b[1]-a[1];length=math.hypot(dx,dz)
    ux,uz=-dz*width/2/length,dx*width/2/length
    pts=[V(a[0]+ux,y,a[1]+uz),V(b[0]+ux,y,b[1]+uz),V(b[0]-ux,y,b[1]-uz),V(a[0]-ux,y,a[1]-uz)]
    return Part.Face(Part.makePolygon(pts+[pts[0]])).extrude(V(0,depth,0))


def station_mark(i,z):
    # Small seven-segment station number engraved into the top of the tower foot.
    # Read from above (+Z) with the digit's top toward +Y in tower-local axes.
    segments={'1':'bc','2':'abged','3':'abgcd','4':'fgbc','5':'afgcd','6':'afgecd','7':'abc','8':'abcdefg'}[str(i+1)]
    lines={'a':(12.8,-27.2,3.4,.5),'g':(12.8,-29.7,3.4,.5),'d':(12.8,-32.2,3.4,.5),
           'f':(12.8,-29.4,.5,2.1),'b':(15.7,-29.4,.5,2.1),'e':(12.8,-31.9,.5,2.1),'c':(15.7,-31.9,.5,2.1)}
    check('station '+str(i+1)+' mark reads unmirrored from above',
          lines['a'][1]>lines['g'][1]>lines['d'][1] and lines['b'][0]>lines['f'][0] and lines['f'][1]>lines['e'][1])
    return fuse([box(*lines[k][:2],z,*lines[k][2:],.65) for k in segments])


def pilot_depth():
    """Depth of the M2 pilot below the seat (component face) and its thread engagement."""
    engagement=P['m2_screw_length_mm']-1.6   # PCB is 1.6 thick; the screw head bears on the acoustic face
    return engagement+P['m2_pilot_depth_below_screw_tip_mm'],engagement


def cradle(i):
    """Tower i in tower-local axes, placed in the operating pose.

    Local z is relative to the acoustic face. Seats, posts, stops and braces
    are v8's; v9 extends the foot down to the print bed (so the tower is part
    of the frame, with nothing printed in mid-air), drops the bolt tabs, keys
    and nut passages, and threads the M2 clamp screws into vertical pilots.
    """
    port=G['positions_mm'][i][2];bed=Z-port;top=FL.foot_top(i)-port
    pieces=[bar((4,-30),(26,-30),8,bed,top-bed)]
    # Foot round ends r 4.25 (v8: 4.2) so the 6 mm post boxes' corners (4.24 mm out) lie inside
    # them: no 0.04 mm slivers on the foot top, which the tall towers share with the members.
    pieces += [cylinder(x,-30,bed,4.25,top-bed) for x in (4,26)]
    pieces.append(bar((4,-25),(4,-30),8,bed,top-bed))
    pieces += [box(x-3,-33,bed,6,11 if x==4 else 6,top-bed) for x in (4,26)]
    col=P['m2_seat_column_diameter_mm']/2
    for x in (4,26):
        pieces.append(box(x-3,-33,top,6,11 if x==4 else 6,-4.6-top))
        # v9: a full-diameter column around the M2 pilot up to 1 mm below the
        # seat (as on the qualified coupon), then a 45-degree chamfer to v8's
        # 4 mm seat face, so the seat contact on the board is unchanged.
        pieces += [cylinder(x,-30,-4.6,col,2.0),Part.makeCone(col,2,col-2,V(x,-30,-1.6-(col-2)))]
    pieces.append(Part.makeCone(3,1.9,3,V(4,-25,-4.6)))
    # H2 is unused. The three load seats retain direct vertical walls.
    pieces.append(bar((4,-30),(26,-30),4,-8,3))
    # Cross bracing at the back resists lateral racking (tall towers only).
    if -8-top>22:
        pieces += [xzbrace(-33,(4,top+1),(26,-9.5),3,3),xzbrace(-33,(26,top+1),(4,-9.5),3,3)]
    # Three broad edge datums, open on the other edges (unchanged from v8).
    for x in (4,26):
        pieces += [box(x-1.8,-35.4,-6.2,3.6,6.4,1.5),box(x-1.8,-35.4,-6.2,3.6,1.4,5.95)]
    pieces += [box(-1.4,-27.2,-6.2,5.9,4.2,1.5),box(-1.4,-26.8,-6.2,1.4,3.6,5.95)]
    # M2 clamp screws thread straight into vertical pilots in solid PETG. The
    # pilot opens upward (no roof over any void); a 45-degree lead-in up to the
    # PCB hole diameter keeps the tapping burr from lifting the board.
    depth,_=pilot_depth();r=P['m2_pilot_diameter_mm']/2;R=P['m2_pilot_lead_in_diameter_mm']/2
    cuts=[]
    for x in (4,26):
        cuts += [cylinder(x,-30,-1.6-depth,r,depth+2),cylinder(x,-30,-1.6,R,1)]
        if R-r>.05:cuts.append(Part.makeCone(r,R,R-r,V(x,-30,-1.6-(R-r))))
    return copy_placed(fuse(pieces).cut(fuse(cuts)).removeSplitter(),upright_module_place(i))


def tower_local_prism(i,x0,x1,y0,y1,z,h):
    """Prism in tower-local plan axes (cradle convention: board y negated)."""
    s=box(x0,y0,0,x1-x0,y1-y0,h);s=copy_placed(s,upright_module_place(i));s.translate(V(0,0,z-s.BoundBox.ZMin))
    return s


def frame_pieces():
    """Individual plan members of the one-piece frame (uncut, before fusing)."""
    pieces=[]
    for name,a,b in FL.segments():pieces.append(bar(a,b,W,Z,D))
    # Round every joint and end: no V notches at bends.
    for pts in FL.paths().values():pieces += [cylinder(x,y,Z,W/2,D) for x,y in pts]
    for i,k,p,q in FL.stubs():
        foot_h=FL.foot_top(i)-Z
        pieces += [bar(p,q,W,Z,foot_h),cylinder(q[0],q[1],Z,W/2,foot_h)]
    pieces += [cylinder(x,y,Z,P['rod_boss_radius_mm'],D) for x,y in STAND]
    return pieces


def frame_keepouts():
    """Volumes the frame members must not enter (cut from members, not from towers)."""
    keep=[]
    m=P['jack_keepout_margin_mm']
    for i,q in enumerate(G['positions_mm']):
        if q[2]>P['probe_access_max_mic_z_mm']:continue
        # Low boards: the RJ45 body ends 0.4 mm above the v8 frame top. Real jack: J1's courtyard
        # mirrored into the seat frame (x 7.66-27.22; the mirrored CAD had 2.78-22.34).
        (jx0,jx1),(jy0,jy1)=FL.jack_bounds_local()
        keep.append(board_prism(i,jx0-m,jx1+m,jy0-m,jy1+m,Z+T,200))
    r=P['cable_departure_keepout_radius_mm']
    for c in ENDPOINTS['cables']:
        a,b=c['module_departure_end_xyz_mm'],c['module_mouth_xyz_mm']
        if b[2]-r>Z+D:continue
        dx,dy=b[0]-a[0],b[1]-a[1];L=math.hypot(dx,dy);ux,uy=dx/L,dy/L;nx,ny=-uy*r,ux*r
        pts=[(a[0]-ux*r+nx,a[1]-uy*r+ny),(b[0]+ux*r+nx,b[1]+uy*r+ny),(b[0]+ux*r-nx,b[1]+uy*r-ny),(a[0]-ux*r-nx,a[1]-uy*r-ny)]
        keep.append(prism(pts,b[2]-r,200))
    (x0,y0),(x1,y1)=P['tower_footprint_local_xy_mm']
    for i in range(8):
        # Low towers: keep the foot top at the v8 level, where the pilots end and the zip
        # ties pass over the foot under the 4 mm-high rear bridge. Tall towers have their
        # foot top at the member top, so members cross them at full depth.
        if FL.foot_top(i)<Z+D-1e-9:keep.append(board_prism(i,x0,x1,y0,y1,FL.foot_top(i),200))
    return keep


def frame_members():
    """Plan members of the one-piece frame, before the towers are fused on."""
    return fuse(frame_pieces()).cut(fuse(frame_keepouts())).removeSplitter()


def array_frame():
    frame=frame_members()
    shape=fuse([frame]+[cradle(i) for i in range(8)])
    cuts=[hole(x,y,P['m3_clearance_mm'],Z-1,D+2) for x,y in STAND]
    cx,cy,_=G['controller_bottom_face_xyz_mm'];rr=P['controller_screw_relief_diameter_mm']/2;rz=P['controller_screw_relief_top_z_mm']
    for dx,dy in CONTROLLER_SCREWS:
        # Controller M3x20 tips rise into these reliefs. The pocket opens onto the
        # bed and ends in a 45-degree cone, so its roof is self-supporting.
        cuts += [cylinder(cx+dx,cy+dy,Z-1,rr,rz-Z+1),Part.makeCone(rr,0,rr,V(cx+dx,cy+dy,rz))]
    for i,point in enumerate(G['positions_mm']):
        if point[2]>P['probe_access_max_mic_z_mm']:continue
        for kxy in MOD['test_pads_kicad'].values():
            px,py=xy(i,seat(*kxy));cuts.append(hole(px,py,P['probe_access_bore_diameter_mm'],Z-1,point[2]-4.2-(Z-1)))
    for i in range(8):
        port=G['positions_mm'][i][2];bed=Z-port;top=FL.foot_top(i)-port
        local=[station_mark(i,top-.6)]
        # Tie slots through the foot and everything below it, open at both ends.
        local += [box(x-1.25,-31.4,bed-1,2.5,2.8,top-bed+1.1) for x in (10,20)]
        cuts += [copy_placed(s,upright_module_place(i)) for s in local]
    return shape.cut(fuse(cuts)).removeSplitter()


def export_operating(name,shape,quantity=1,test=False):
    s=shape.copy()
    bb=s.BoundBox;s.translate(V(-bb.XMin,-bb.YMin,-bb.ZMin))
    export(name,s,quantity,test)
    # Assembly -> print-pose translation, for slicer modifiers placed in assembly coordinates.
    AUDIT['parts'][name]['print_offset_mm']=[-bb.XMin,-bb.YMin,-bb.ZMin]


def check_assembly():
    em=electronics();fixtures={k:v for k,v in MODELS.items() if not k.startswith('Metal_')}
    for j,(name,a) in enumerate(fixtures.items()):
        for other,b in list(fixtures.items())[:j]:no_overlap(name+' / '+other,a,b)
        for other,b in em.items():no_overlap(name+' clear '+other,a,b)
    x,y,z=G['controller_bottom_face_xyz_mm'];ab=H['controller']['antenna_expanded_box_relative_bottom']
    antenna=box(x+ab['x'][0],y+ab['y'][0],z+ab['z'][0],ab['x'][1]-ab['x'][0],ab['y'][1]-ab['y'][0],ab['z'][1]-ab['z'][0])
    for name,a in MODELS.items():no_overlap(name+' antenna exclusion',a,antenna)
    for i,p in enumerate(G['positions_mm']):
        opening=cylinder(p[0],p[1],p[2]-.01,1.5,200)
        for name,a in MODELS.items():no_overlap(name+' acoustic column '+str(i+1),a,opening)
        # Bare acoustic face is entirely free of printed fixture material.
        plane=copy_placed(box(0,0,-.001,30,34,.002),module_placement(i,p[2]))
        for name,a in fixtures.items():no_overlap(name+' no acoustic face contact '+str(i+1),a,plane)
        # The real board's component face (its holes mirrored into the seat frame: the H2 slot
        # lies on the (4, 25) seat).
        contact=copy_placed(box(0,0,1.599,30,34,.002).cut(fuse(module_holes_local())),module_placement(i,p[2]))
        patches=[]
        for xx,yy,r,inner in [(4,25,1.9,1.0),(4,30,2.,1.2),(26,30,2.,1.2)]:
            patches.append(cylinder(xx,yy,1.59,r+.001,.02).cut(cylinder(xx,yy,1.58,inner-.001,.04)))
        allowed=copy_placed(fuse(patches),module_placement(i,p[2]))
        touching=0
        for name,a in fixtures.items():
            actual=a.common(contact)
            if actual.Volume>1e-8:
                check(name+' only three component-face contacts '+str(i+1),actual.cut(allowed).Volume<1e-5)
                touching+=len(actual.Solids)
        check('station '+str(i+1)+': all three seats touch the real component face',touching==3,touching)
    for i,route in enumerate(CABLES['cables']):
        vs=route['polyline_xyz_mm']
        for seg in range(len(vs)-1):
            tube=capsule(vs[seg],vs[seg+1],6 if seg in (0,len(vs)-2) else 3)
            for name,a in MODELS.items():no_overlap(name+' cable '+str(i+1)+' segment '+str(seg),a,tube)
        check('cable '+str(i+1)+' screened length within limit',route['route_screen_mm']<=P['cable_screen_limit_mm'])
    for i,p in enumerate(G['positions_mm']):
        opening=cylinder(p[0],p[1],p[2]+.01,1.5,200)
        for name,a in em.items():no_overlap(name+' above acoustic port '+str(i+1),a,opening)
        for ci,route in enumerate(CABLES['cables']):
            vs=route['polyline_xyz_mm']
            for k in range(len(vs)-1):
                tube=capsule(vs[k],vs[k+1],6 if k in (0,len(vs)-2) else 3)
                no_overlap('cable '+str((ci,k))+' above acoustic port '+str(i+1),tube,opening)
    for name,a in em.items():
        if name.startswith('Module_other_components_'):continue
        add(name,a,(.15,.5,.26) if 'board' in name else (.5,.52,.55))
    print('Assembly checks passed',len(AUDIT['checks']),flush=True)


def check_module_plugs():
    """Real D2 jacks (2026-12-01): each board's RJ45 plug body, 12 wide and 8 tall about the jack
    mouth and 25 mm out along the departure, clears the printed frame. On Cole's da116f5 frame the
    station 2 plug hit the right diagonal and the station 7 jack the left rail (both trimmed by hand);
    here the jack and departure keep-outs are the real ones, so both clear by design."""
    frame=MODELS['Array_frame'];AUDIT['module_plug_clearance_mm']={}
    for e in ENDPOINTS['cables']:
        a,b=V(*e['module_mouth_xyz_mm']),V(*e['module_departure_end_xyz_mm']);u=b-a;u.normalize();n=V(-u.y,u.x,0)
        plug=prism([(a.x+6*n.x,a.y+6*n.y),(a.x-6*n.x,a.y-6*n.y),(a.x-6*n.x+25*u.x,a.y-6*n.y+25*u.y),(a.x+6*n.x+25*u.x,a.y+6*n.y+25*u.y)],a.z-4,8)
        d=plug.distToShape(frame)[0];AUDIT['module_plug_clearance_mm'][e['station']]=d
        check('station '+str(e['station'])+' real RJ45 plug body (12 x 8 x 25 mm) clear of the frame',plug.common(frame).Volume<1e-6 and d>0.4,round(d,3))
        jack=MODELS['Module_RJ45_'+str(e['station'])]
        check('station '+str(e['station'])+' real RJ45 jack body clear of the frame',jack.common(frame).Volume<1e-6,round(jack.distToShape(frame)[0],3))


def check_carrier_fit():
    """Controller carrier against the real E7 board (2026-12-01): seats only on the hole pads,
    plate off the back face, no plastic over a through-hole field, plugs and USB-C clear."""
    cx,cy,cz=G['controller_bottom_face_xyz_mm'];CT=P['controller_carrier_top_z_mm'];CD=P['controller_carrier_thickness_mm']
    asm=MODELS['Controller_carrier'];holes=[(cx+dx,cy+dy) for dx,dy in CONTROLLER_SCREWS]
    touch=asm.common(box(cx-60,cy-100,cz,120,200,.01))
    pads=fuse([cylinder(x,y,cz-1,3.2,2).cut(cylinder(x,y,cz-2,1.6,4)) for x,y in holes])
    check('carrier touches the controller only on the four Ø6.4 hole pads',touch.cut(pads).Volume<1e-7 and len(touch.Solids)==len(holes),[len(touch.Solids),touch.cut(pads).Volume])
    gap=CT-CD-cz
    check('carrier plate clears the controller back face by >=1.5 mm off the seats',gap>=1.5,gap)
    AUDIT['controller_carrier']={'plate_gap_to_back_face_mm':gap,'seat_diameter_mm':P['controller_seat_diameter_mm'],'screws':len(holes),'tht_field_plan_clearance_mm':{}}
    for name,(x0,x1,y0,y1) in CONTROLLER_THT_FIELDS.items():
        d=asm.distToShape(box(cx+x0,cy+y0,cz,x1-x0,y1-y0,CT-cz))[0];AUDIT['controller_carrier']['tht_field_plan_clearance_mm'][name]=d
        check('carrier: no plastic over the '+name+' through-hole field',d>=.2,d)
    ux,uy=H['controller']['usb_c_xy'];comp=cz-1.6
    check('carrier clear of a 13 x 8 USB-C plug envelope behind the rear edge',asm.distToShape(box(cx+ux-6.5,cy+46,comp-1.63-4,13,40,8))[0]>.5)
    check('USB-C grip zone (18 wide, 30 deep from the rear edge) free of carrier',asm.common(box(cx+ux-9,cy+47,comp-6,18,30,CT-comp+7)).Volume<1e-6)
    for port,(px,py) in H['controller']['port_mouths_xy'].items():
        side=1 if px>0 else -1;mz=cz-H['controller']['mouth_z_below_bottom_face']
        plug=box(cx+px if side>0 else cx+px-25,cy+py-6,mz-4,25,12,11.5)
        check('carrier clear of the RJ45 plug envelope at port '+port,asm.distToShape(plug)[0]>.5)


def add_hardware():
    """Nominal DIN hardware for assembly visualization; threads simplified."""
    color=(.62,.64,.67)
    def screw(name,x,y,seat,length,d,head_d,head_h,up=False):
        shank=cylinder(x,y,seat if up else seat-length,d/2,length)
        head=cylinder(x,y,seat-head_h if up else seat,head_d/2,head_h)
        add('Fastener_'+name,shank.fuse(head).removeSplitter(),color)
    def nut(name,x,y,z,af,height,bore):
        add('Fastener_'+name,hexagon(x,y,z,af,height).cut(cylinder(x,y,z-.01,bore/2,height+.02)),color)
    def washer(name,x,y,z,inner,outer,t):
        add('Fastener_'+name,cylinder(x,y,z,outer/2,t).cut(cylinder(x,y,z-.01,inner/2,t+.02)),color)
    for i,q in enumerate(G['positions_mm']):
        for x in (4,26):
            # M2x10 from the acoustic face, threaded into the tower's pilot; no nut.
            px,py=xy(i,(x,30));screw('PCB_'+str(i+1)+'_'+str(x),px,py,q[2],P['m2_screw_length_mm'],2,3.8,2)
    cx,cy,cz=G['controller_bottom_face_xyz_mm'];CT=P['controller_carrier_top_z_mm'];CD=P['controller_carrier_thickness_mm']
    for j,(dx,dy) in enumerate(CONTROLLER_SCREWS):
        px,py=cx+dx,cy+dy;stem='controller_'+str(j);head=cz-1.6
        screw(stem,px,py,head,20,3,5.68,3,True);nut(stem+'_nut',px,py,CT+.5,5.5,4,3.2)
        washer(stem+'_carrier_washer',px,py,CT,3.2,7,.5)
    for j,(xx,yy) in enumerate(STAND):
        # M3 DIN 125 washers (0.5) and plain DIN 934 M3 nuts (AF5.5, 2.4 high).
        # Every rod now clamps the one-piece frame between its boss faces.
        for tag,wz in [('carrier_upper',CT),('carrier_lower',CT-CD-.5),('frame_upper',Z+D),('frame_lower',Z-.5)]:
            washer('stand_'+str(j)+'_'+tag+'_washer',xx,yy,wz,3.2,7,.5)
            nut('stand_'+str(j)+'_'+tag+'_nut',xx,yy,wz+.5 if tag.endswith('upper') else wz-2.4,5.5,2.4,3.2)
        nut('stand_'+str(j)+'_footnut',xx,yy,P['ground_z_mm']+P['foot_height_mm']-2.7,5.5,2.4,3.2)


def trial_piece(frame,i):
    """Test-only cut of the integral frame around one tower (largest connected solid)."""
    # Rotated with the tower: its own footprint (stops included) plus a margin,
    # so no part of a neighbouring tower comes along.
    m=P['trial_tower_margin_mm']
    region=board_prism(i,-1.5-m,31+m,21-m,35.5+m,Z-1,200)
    solids=sorted(frame.common(region).Solids,key=lambda s:-s.Volume)
    return solids[0].removeSplitter()


def main():
    OUT.mkdir(exist_ok=True)
    for kind,path in P['source_board_paths'].items():
        bp=SOURCE.parents[1]/path
        if bp.exists():check(kind+' reviewed PCB unchanged',hashlib.sha256(bp.read_bytes()).hexdigest()==H['source_board_sha256'][kind])
        else:AUDIT.setdefault('limitations',[]).append(kind+' PCB absent: using packaged reviewed geometry')
    # Coupon 2026-11-30 (PETG, 5 walls): 1.9 is snug, 1.8 refuses the screw.
    check('M2 pilot not below the qualified 1.9 mm',P['m2_pilot_diameter_mm']>=1.9,P['m2_pilot_diameter_mm'])
    check('M2 seat column at least 6 mm',P['m2_seat_column_diameter_mm']>=6.0,P['m2_seat_column_diameter_mm'])
    for i,q in enumerate(G['positions_mm']):
        tip=q[2]-P['m2_screw_length_mm']-P['m2_pilot_depth_below_screw_tip_mm']
        check('station '+str(i+1)+' pilot bottom >=5 mm above the bed (no elephant-foot layers in the thread)',tip-Z>=5,tip-Z)
    for i,k,p,q in FL.stubs():
        check('station '+str(i+1)+' '+k+' stub short and inside frame',math.dist(p,q)<=25 and abs(q[0])<=OX+1e-6 and abs(q[1])<=END+1e-6,[p,q])
    # Real-board handedness (2026-12-01).
    check('real acoustic port is the MK1 NPTH mirrored into the seat frame (15.32, 23)',max(abs(a-b) for a,b in zip(REAL_PORT,(30-14.68,23)))<1e-9,REAL_PORT)
    check('the real port is the seat-frame point placed on the assessed coordinate',max(abs(a-b) for a,b in zip(SEAT_ORIGIN,REAL_PORT))<1e-9,[SEAT_ORIGIN,REAL_PORT])
    ports=FL.station_ports()
    check('station -> controller port plan uses each real port once',sorted(ports)==sorted(H['controller']['port_mouths_xy']),ports)
    check('cable routes use the station -> port plan',[c['controller_port'] for c in CABLES['cables']]==ports,[c['controller_port'] for c in CABLES['cables']])
    filed=json.loads((ROOT/'inputs/connector-endpoints.json').read_text())['cables']
    worst=max(math.dist(a[k],b[k]) for a,b in zip(filed,ENDPOINTS['cables']) for k in ('controller_mouth_xyz_mm','controller_departure_end_xyz_mm','module_mouth_xyz_mm','module_departure_end_xyz_mm'))
    check('inputs/connector-endpoints.json is current (rerun route_harness.py if not)',worst<1e-9 and [c['controller_port'] for c in filed]==ports,worst)
    worst=max(math.dist(c['polyline_xyz_mm'][k],e[key]) for c,e in zip(CABLES['cables'],ENDPOINTS['cables']) for k,key in ((0,'controller_mouth_xyz_mm'),(1,'controller_departure_end_xyz_mm'),(-2,'module_departure_end_xyz_mm'),(-1,'module_mouth_xyz_mm')))
    check('cable routes end at the real connector mouths',worst<1e-9,worst)
    for j,(name,(dx,dy)) in enumerate(zip(CONTROLLER_HOLES_KICAD,CONTROLLER_SCREWS)):
        kx,ky=CONTROLLER_HOLES_KICAD[name]
        check('controller '+name+' screw on the real hole (KiCad '+str((kx,ky))+')',(dx,dy)==tuple(H['controller']['mounting_holes_xy'][name]),(dx,dy))
    print('Building one-piece frame',flush=True)
    frame=array_frame()
    export_operating('array-frame-one-piece',frame)
    add('Array_frame',frame,(.2,.33,.45))
    mapping=[]
    depth,engagement=pilot_depth()
    for i,p in enumerate(G['positions_mm']):
        mapping.append({'station':i+1,'controller_port':ports[i],'port_x_mm':p[0],'port_y_mm':p[1],'port_z_mm':p[2],'module_yaw_deg':G['module_yaw_deg'][i],'tower_height_mm':p[2]-1.6-(Z+T),'m2_pilot_diameter_mm':P['m2_pilot_diameter_mm'],'m2_thread_engagement_mm':engagement,'cable_screen_mm':CABLES['cables'][i]['route_screen_mm']})
    a=carrier();export_operating('controller-carrier',a)
    cx,cy,cz=G['controller_bottom_face_xyz_mm'];add('Controller_carrier',copy_placed(a,App.Placement(V(cx,cy,P['controller_carrier_top_z_mm']),App.Rotation(V(1,0,0),180))))
    a=foot();export_operating('bench-foot-print-three',a,3)
    for j,(x,y) in enumerate(STAND):
        b=a.copy();b.translate(V(x,y,P['ground_z_mm']));add('Bench_foot_'+str(j+1),b)
        add('Metal_M3_stand_rod_'+str(j+1),cylinder(x,y,P['ground_z_mm']+5,1.5,P['m3_rod_length_mm']),(.7,.7,.72))
    for s in P['trial_tower_stations']:
        export_operating('station-'+str(s)+'-trial-tower-test-only',trial_piece(frame,s-1),test=True)
    check_assembly();check_carrier_fit();check_module_plugs();add_hardware();save_native()
    with (OUT/'nominal-microphone-coordinates.csv').open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(mapping[0]),lineterminator='\n');w.writeheader();w.writerows(mapping)
    # As built: Cole's printed frame (towers placed with the mirrored port, da116f5) carrying real boards.
    as_built=[]
    for i,p in enumerate(G['positions_mm']):
        a=module_placement(i,p[2],FL.AS_BUILT_ORIGIN).multVec(V(*REAL_PORT,0))
        future=module_placement(i,p[2]).multVec(V(*REAL_PORT,0))
        check('station '+str(i+1)+' real port on the assessed position (this build)',(future-V(*p)).Length<1e-9,(future-V(*p)).Length)
        off=a-V(*p)
        as_built.append({'station':i+1,'controller_port':ports[i],'port_x_mm':a.x,'port_y_mm':a.y,'port_z_mm':p[2],   # the shift is in plan only'module_yaw_deg':G['module_yaw_deg'][i],
            'assessed_x_mm':p[0],'assessed_y_mm':p[1],'assessed_z_mm':p[2],'offset_x_mm':off.x,'offset_y_mm':off.y,'offset_mm':off.Length,'frame':P['as_built_frame_commit']})
        check('station '+str(i+1)+' as-built port offset is the 0.64 mm mirror shift along the board',abs(off.Length-abs(FL.AS_BUILT_ORIGIN[0]-REAL_PORT[0]))<1e-9 and abs(off.z)<1e-12,off.Length)
    with (OUT/'as-built-microphone-coordinates.csv').open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(as_built[0]),lineterminator='\n');w.writeheader();w.writerows(as_built)
    with (OUT/'calibration-registration-template.csv').open('w',newline='') as f:
        fields=['station','controller_port','module_serial','assembly_id','calibration_profile_id','temperature_C','notes']
        w=csv.DictWriter(f,fieldnames=fields,lineterminator='\n');w.writeheader();w.writerows({'station':r['station'],'controller_port':r['controller_port']} for r in mapping)
    AUDIT['parameters_sha256']=hashlib.sha256((ROOT/'parameters.json').read_bytes()).hexdigest();AUDIT['builder_sha256']=hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    AUDIT['shared_source_sha256']={n:hashlib.sha256((SOURCE/n).read_bytes()).hexdigest() for n in ('fixture_config.py','frame_layout.py','board-compatibility.json')}
    AUDIT['source_board_sha256']=H['source_board_sha256'];AUDIT['input_sha256']={k:hashlib.sha256((ROOT/v).read_bytes()).hexdigest() for k,v in P.items() if k.endswith('_file')}
    AUDIT['input_sha256']['connector_endpoints']=hashlib.sha256((ROOT/'inputs/connector-endpoints.json').read_bytes()).hexdigest()
    AUDIT['frame_stubs']=[{'station':i+1,'post':k,'from_xy':p,'to_xy':q,'length_mm':math.dist(p,q)} for i,k,p,q in FL.stubs()]
    AUDIT['total_installed_full_solid_volume_cm3']=sum(v['quantity']*v['volume_cm3_each'] for v in AUDIT['parts'].values() if not v['test_only'])
    AUDIT['total_installed_full_solid_mass_g']=AUDIT['total_installed_full_solid_volume_cm3']*P['material_density_g_cm3']
    (OUT/'validation.json').write_text(json.dumps(AUDIT,indent=2)+'\n')
    (OUT/'preview-meshes.json').write_text(json.dumps(mesh_data(MODELS,COLORS),separators=(',',':')))
    (OUT/'print-meshes.json').write_text(json.dumps(mesh_data(PRINTS,{}),separators=(',',':')))
    print('COMPLETE',len(PRINTS),'STLs',AUDIT['total_installed_full_solid_volume_cm3'],'cm3',flush=True)

if __name__=='__main__':main()
