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
ENDPOINTS=json.loads((ROOT/'inputs/connector-endpoints.json').read_text())
H=json.loads((ROOT/P['hardware_file']).read_text())
V=App.Vector;Z=P['frame_bottom_z_mm'];T=P['frame_thickness_mm'];END=P['crossbar_y_mm']
OX=P['brace_outer_x_mm']
W=P['frame_member_width_mm'];D=P['frame_member_depth_mm']
# Tower-foot top, global z, per tower (frame_layout.foot_top): v8's level (frame
# top + tower base) for the low towers; the member top for the towers listed in
# tower_feet_full_depth_stations (the tall ones), so members run through them at full depth.
STAND=FL.rods()
# Controller M3×20 screw axes, offset from the controller bottom-face origin.
CONTROLLER_SCREWS=((-41,42),(40.5,42),(-20,-42))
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

def module_placement(i, z):
    beta=G['module_yaw_deg'][i]
    rotation=App.Rotation(V(0,0,1),beta).multiply(App.Rotation(V(1,0,0),180))
    port=rotation.multVec(V(14.68,23,0))
    point=G['positions_mm'][i]
    return App.Placement(V(point[0]-port.x,point[1]-port.y,z),rotation)

def xy(i, point):
    v=module_placement(i,0).multVec(V(*point,0))
    return v.x,v.y

def board_prism(i,x0,x1,y0,y1,z,h):
    """Plan rectangle in board-local coordinates of station i, extruded in global z."""
    return prism([xy(i,p) for p in ((x0,y0),(x1,y0),(x1,y1),(x0,y1))],z,h)

def carrier():
    cx,cy,cz=G['controller_bottom_face_xyz_mm']
    # Local print coordinates are operating (X,-Y), inverted in assembly.
    mount=[(-41,-42),(40.5,-42),(-20,42)]
    base=P['controller_carrier_thickness_mm']
    seat=P['controller_carrier_top_z_mm']-cz
    left=(-41,-42);right=(40.5,-42);lower_left=(-41,42);lower_right=(40.5,42)
    back_left=(-39,-(END-cy));back_right=(39,-(END-cy));back=(0-cx,-(END-cy))
    front_rods=[(-OX-cx,END+cy),(OX-cx,END+cy)]
    segments=[(left,lower_left),(right,lower_right),(lower_left,lower_right),
              (lower_left,front_rods[0]),(lower_right,front_rods[1]),
              (left,back_left),(right,back_right),(back_left,back_right)]
    pieces=[bar(a,b,6,0,base) for a,b in segments]
    pieces += [cylinder(x,y,0,3,base) for x,y in sorted({p for s in segments for p in s})]
    pieces += [cylinder(x,y,base,3,seat-base) for x,y in mount]
    pieces += [cylinder(x,y,0,7,base) for x,y in front_rods+[back]]
    cuts=[hole(x,y,P['m3_clearance_mm']) for x,y in mount+front_rods+[back]]
    return fuse(pieces).cut(fuse(cuts)).removeSplitter()

def foot():
    height=P['foot_height_mm']
    return Part.makeCone(12,7,height).cut(fuse([hole(0,0,3.6,2,height),hexagon(0,0,height-2.7,5.8,2.8)])).removeSplitter()


def module_board(i):
    shape=box(0,0,0,30,34,1.6)
    holes=[hole(4,25,2),slot(26,25,-1,2,1,4),hole(4,30,2.4),hole(26,30,2.4),hole(14.68,23,.8)]
    return copy_placed(shape.cut(fuse(holes)).removeSplitter(),module_placement(i,G['positions_mm'][i][2]))

def electronics():
    result={}
    for i,point in enumerate(G['positions_mm']):
        place=module_placement(i,point[2])
        result['Microphone_board_'+str(i+1)]=module_board(i)
        result['Module_RJ45_'+str(i+1)]=copy_placed(box(4.305,.5,1.6,16.51,15.75,14),place)
        result['MEMS_body_'+str(i+1)]=copy_placed(box(12,21.5,1.6,4,3,1.5),place)
        # Verified component-free NPTH neighborhoods: R3's courtyard ends at y21.47; H1 begins at y21.9.
        proxy=box(0,0,1.6,30,34,2.5)
        proxy=proxy.cut(fuse([cylinder(px,py,1.5,3.1,2.7) for px,py in [(4,25),(26,25),(4,30),(26,30)]]))
        result['Module_other_components_'+str(i+1)]=copy_placed(proxy,place)
    x,y,z=G['controller_bottom_face_xyz_mm']
    ctrl=box(x-45,y-47,z-1.6,90,94,1.6)
    cuts=[hole(x+px,y-py,3.2,z-2,3) for px,py in [(-41,-42),(40.5,-42),(-20,42),(15.5,42)]]
    result['Controller_board']=ctrl.cut(fuse(cuts)).removeSplitter()
    result['Controller_components']=box(x-45,y-47,z-15.6,90,94,14)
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
        reference=name.startswith(('Microphone_','Module_','MEMS_','Metal_','Fastener_')) or name in ('Controller_board','Controller_components')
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
        # Low boards: the RJ45 body ends 0.4 mm above the v8 frame top.
        keep.append(board_prism(i,2.78-m,22.34+m,-m,16.75+m,Z+T,200))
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
        for local in ((10.95,23.85),(10.95,22.15),(10.95,23),(12.048,18.15),(10.8,18.15)):
            px,py=xy(i,local);cuts.append(hole(px,py,P['probe_access_bore_diameter_mm'],Z-1,point[2]-4.2-(Z-1)))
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
        contact_local=box(0,0,1.599,30,34,.002)
        contact_local=contact_local.cut(fuse([cylinder(4,25,1.598,1,.004),slot(26,25,1.598,2,1,.004),cylinder(4,30,1.598,1.2,.004),cylinder(26,30,1.598,1.2,.004),cylinder(14.68,23,1.598,.4,.004)]))
        contact=copy_placed(contact_local,module_placement(i,p[2]))
        patches=[]
        for xx,yy,r,inner in [(4,25,1.9,1.0),(4,30,2.,1.2),(26,30,2.,1.2)]:
            patches.append(cylinder(xx,yy,1.59,r+.001,.02).cut(cylinder(xx,yy,1.58,inner-.001,.04)))
        allowed=copy_placed(fuse(patches),module_placement(i,p[2]))
        for name,a in fixtures.items():
            actual=a.common(contact)
            if actual.Volume>1e-8:check(name+' only three component-face contacts '+str(i+1),actual.cut(allowed).Volume<1e-5)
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
    print('Building one-piece frame',flush=True)
    frame=array_frame()
    export_operating('array-frame-one-piece',frame)
    add('Array_frame',frame,(.2,.33,.45))
    mapping=[]
    depth,engagement=pilot_depth()
    for i,p in enumerate(G['positions_mm']):
        mapping.append({'station':i+1,'controller_port':CABLES['cables'][i]['controller_port'],'port_x_mm':p[0],'port_y_mm':p[1],'port_z_mm':p[2],'module_yaw_deg':G['module_yaw_deg'][i],'tower_height_mm':p[2]-1.6-(Z+T),'m2_pilot_diameter_mm':P['m2_pilot_diameter_mm'],'m2_thread_engagement_mm':engagement,'cable_screen_mm':CABLES['cables'][i]['route_screen_mm']})
    a=carrier();export_operating('controller-carrier',a)
    cx,cy,cz=G['controller_bottom_face_xyz_mm'];add('Controller_carrier',copy_placed(a,App.Placement(V(cx,cy,P['controller_carrier_top_z_mm']),App.Rotation(V(1,0,0),180))))
    a=foot();export_operating('bench-foot-print-three',a,3)
    for j,(x,y) in enumerate(STAND):
        b=a.copy();b.translate(V(x,y,P['ground_z_mm']));add('Bench_foot_'+str(j+1),b)
        add('Metal_M3_stand_rod_'+str(j+1),cylinder(x,y,P['ground_z_mm']+5,1.5,P['m3_rod_length_mm']),(.7,.7,.72))
    for s in P['trial_tower_stations']:
        export_operating('station-'+str(s)+'-trial-tower-test-only',trial_piece(frame,s-1),test=True)
    check_assembly();add_hardware();save_native()
    with (OUT/'nominal-microphone-coordinates.csv').open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(mapping[0]),lineterminator='\n');w.writeheader();w.writerows(mapping)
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
