"""FreeCAD 1.0 optimized-fixture v6: exact long-05 or mass-04 acoustic positions.
All individual exports are in print pose, mm. The acoustic opening faces +Z.
"""
from pathlib import Path
import csv,hashlib,json,math,xml.etree.ElementTree as ET,zipfile
import FreeCAD as App
import Part,Mesh
from fixture_config import ROOT,OUT,P,G,SOURCE,LAYOUT
CABLES=json.loads((ROOT/P['cables_file']).read_text())
H=json.loads((ROOT/P['hardware_file']).read_text())
V=App.Vector;Z=P['frame_bottom_z_mm'];T=P['frame_thickness_mm'];END=P['crossbar_y_mm']
STAND=[(-108.,-END),(108.,-END),(0.,END)]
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

def crossbar(front):
    ends=[-108.,108.] if front else [-97.,97.]
    pieces=[bar((ends[0],0),(ends[1],0),12,0,5)]
    rods=ends if front else [0.]
    pieces += [cylinder(x,0,0,8,5) for x in rods]
    cuts=[hole(x,0,4.6) for x in rods]
    for side in (-1,1):
        for x in (side*83,side*97):cuts.append(hole(x,0,P['m3_clearance_mm']))
        cuts += [hole(side*76,0,P['registration_socket_diameter_mm']),slot(side*91,0,-.1,P['registration_socket_diameter_mm'],1,5.2)]
    return fuse(pieces).cut(fuse(cuts)).removeSplitter()

def carrier():
    cx,cy,cz=G['controller_bottom_face_xyz_mm']
    # Local print coordinates are operating (X,-Y), inverted in assembly.
    mount=[(-41,-42),(40.5,-42),(-20,42)]
    base=P['controller_carrier_thickness_mm']
    seat=P['controller_carrier_top_z_mm']-cz
    left=(-41,-42);right=(40.5,-42);lower_left=(-41,42);lower_right=(40.5,42)
    back_left=(-39,-(END-cy));back_right=(39,-(END-cy));back=(0-cx,-(END-cy))
    front_rods=[(-108-cx,END+cy),(108-cx,END+cy)]
    segments=[(left,lower_left),(right,lower_right),(lower_left,lower_right),
              (lower_left,(-54-cx,65+cy)),((-54-cx,65+cy),front_rods[0]),
              (lower_right,(54-cx,65+cy)),((54-cx,65+cy),front_rods[1]),
              (left,back_left),(right,back_right),(back_left,back_right)]
    pieces=[bar(a,b,6,0,base) for a,b in segments]
    pieces += [cylinder(x,y,base,3,seat-base) for x,y in mount]
    pieces += [cylinder(x,y,0,7,base) for x,y in front_rods+[back]]
    cuts=[hole(x,y,3.4) for x,y in mount]+[hole(x,y,4.6) for x,y in front_rods+[back]]
    return fuse(pieces).cut(fuse(cuts)).removeSplitter()

def foot():
    height=P['foot_height_mm']
    return Part.makeCone(12,7,height).cut(fuse([hole(0,0,4.8,2,height),hexagon(0,0,height-3.5,7.3,3.6)])).removeSplitter()

def coupon():
    pieces=[box(0,0,0,84,26,7)]
    cuts=[]
    locator=[1.5,1.55,1.6,1.65,1.7,1.75]
    register=[3.05,3.1,3.15,3.2,3.25,3.3]
    for j,d in enumerate(locator):cuts.append(cylinder(7+14*j,7,3.1,d/2,4))
    for j,d in enumerate(register):cuts.append(cylinder(7+14*j,19,3.5,d/2,3.6))
    return fuse(pieces).cut(fuse(cuts)).removeSplitter()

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
    doc=App.newDocument('OptimizedFixtureV6'+LAYOUT.replace('-',''))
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


def slots_y(x,y,z,d,extra,h):
    s=slot(0,0,z,d,extra,h);s.rotate(V(),V(0,0,1),90);s.translate(V(x,y,0));return s


def tower_mounts(i):
    bolts=[xy(i,p) for p in P['tower_bolt_local_xy_by_station'][i]]
    keys=[xy(i,(x,30)) for x in (4,26)]
    return bolts,keys


def xzbrace(y,a,b,width,depth):
    dx,dz=b[0]-a[0],b[1]-a[1];length=math.hypot(dx,dz)
    ux,uz=-dz*width/2/length,dx*width/2/length
    pts=[V(a[0]+ux,y,a[1]+uz),V(b[0]+ux,y,b[1]+uz),V(b[0]-ux,y,b[1]-uz),V(a[0]-ux,y,a[1]-uz)]
    return Part.Face(Part.makePolygon(pts+[pts[0]])).extrude(V(0,depth,0))


def station_mark(i,z):
    # Small seven-segment station number engraved into the top of the foot.
    segments={'1':'bc','2':'abged','3':'abgcd','4':'fgbc','5':'afgcd','6':'afgecd','7':'abc','8':'abcdefg'}[str(i+1)]
    lines={'a':(12.8,-32.2,3.4,.5),'g':(12.8,-29.7,3.4,.5),'d':(12.8,-27.2,3.4,.5),
           'f':(12.8,-31.9,.5,2.1),'b':(15.7,-31.9,.5,2.1),'e':(12.8,-29.4,.5,2.1),'c':(15.7,-29.4,.5,2.1)}
    return fuse([box(*lines[k][:2],z,*lines[k][2:],.65) for k in segments])


def cradle(i):
    port=G['positions_mm'][i][2];base=Z+T-port;top=port-4.6
    # Local Z is relative to the acoustic face. Every contact stands directly
    # on the low frame, rather than on an arm reaching out from a side riser.
    pieces=[bar((4,-30),(26,-30),8,base,4)]
    pieces.append(bar((4,-25),(4,-30),8,base,4))
    pieces += [box(x-3,-33,base,6,11 if x==4 else 6,4) for x in (4,26)]
    for j,(x,y) in enumerate(P['tower_bolt_local_xy_by_station'][i]):
        pieces += [bar((4 if j==0 else 26,-30),(x,-y),8,base,4),cylinder(x,-y,base,5,4)]
    for x in (4,26):
        pieces.append(box(x-3,-33,base+4,6,11 if x==4 else 6,-4.6-(base+4)))
        pieces.append(Part.makeCone(3,2,3,V(x,-30,-4.6)))
    pieces += [Part.makeCone(3,1.9,3,V(4,-25,-4.6)),Part.makeCone(3,2.7,2.5,V(26,-25,-4.6))]
    # H2 is a lateral locator with 0.5mm seating relief, never a fourth Z contact.
    # Its short upper carrier leaves the rear load-bearing H4 column clear of
    # the neighboring lower PCB. The three load seats all retain vertical walls.
    pieces.append(bar((26,-30),(26,-25),6,-8,3.4))
    pieces.append(bar((4,-30),(26,-30),4,-8,3))
    # Cross bracing at the back resists lateral racking. The rear bar has two
    # vertical supports; all cross-brace endpoints meet those supports.
    if -8-(base+4)>22:
        pieces += [xzbrace(-33,(4,base+5),(26,-9.5),3,3),xzbrace(-33,(26,base+5),(4,-9.5),3,3)]
    cuts=[station_mark(i,base+3.4)]
    for x in (4,26):
        cuts += [cylinder(x,-30,-10,1.15,12),hexagon(x,-30,-8.25,4.3,1.85),box(x-2.15,-37,-8.25,4.3,9.5,1.85)]
        cuts.append(cylinder(x,-25,-5.5,P['locator_socket_diameter_mm']/2,7))
    for x,y in P['tower_bolt_local_xy_by_station'][i]:cuts.append(cylinder(x,-y,base-.1,1.7,4.2))
    # Round primary / local-X slotted secondary keys share the rear columns.
    cuts += [cylinder(4,-30,base-.1,1.6,3.2),slot(26,-30,base-.1,3.2,1,3.2)]
    # Retention holes live at the foot, away from the boards and probe contacts.
    for x in (10,20):cuts.append(box(x-1.25,-31.4,base-.1,2.5,2.8,4.2))
    return copy_placed(fuse(pieces).cut(fuse(cuts)).removeSplitter(),upright_module_place(i))


def station_side(i):
    xs=[xy(i,(x,30))[0] for x in (4,26)]
    check('station '+str(i+1)+' support bank unambiguous',all(x>P['frame_split_x_mm'] for x in xs) or all(x<P['frame_split_x_mm'] for x in xs),xs)
    return 1 if sum(xs)/2>P['frame_split_x_mm'] else -1


def bank(side):
    inner=P['brace_inner_x_by_side_mm'][str(side)];outer=side*P['brace_outer_x_mm']
    pieces=[bar((px,-END),(px,END),8,0,T) for px in (inner,outer)]
    # Rear stand washer seats on the crossbar. Relieve only the inner rail
    # corners beside it so a standard OD9 washer has 0.5mm radial clearance.
    cuts=[hole(0,END,10)]
    for y in (-END,END):
        pieces.append(bar((inner,y),(outer,y),12,0,T))
        if y<0:cuts.append(hole(outer,y,4.6))
        for px in (side*83,side*97):cuts.append(hole(px,y,3.4))
        for px in (side*76,side*91):
            cuts.append(cylinder(px,y,T-3.5,1.6,3.6))
    for i,p in enumerate(G['positions_mm']):
        if station_side(i)!=side:continue
        bolts,keys=tower_mounts(i)
        for j,(px,py) in enumerate(keys):
            # Each crossbeam runs all the way to both longitudinal rails.
            slope=P['beam_slope_by_station'][i]
            left=(inner,py+slope*(inner-px));right=(outer,py+slope*(outer-px))
            check('beam ends within rails '+str((i,j)),max(abs(left[1]),abs(right[1]))<=END-1,[left,right])
            pieces.append(bar(left,right,P['brace_width_mm'],0,T))
            bx,by=bolts[j]
            pieces += [bar((px,py),(bx,by),8,0,T),cylinder(bx,by,0,5,T)]
            cuts += [hole(bx,by,3.4),cylinder(px,py,T-3.5,1.6,3.6)]
    # Vertical access to low-board clock/data/ground/power test points.
    for i,point in enumerate(G['positions_mm']):
        if point[2]>P['probe_access_max_mic_z_mm']:continue
        for local in ((10.95,23.85),(10.95,22.15),(10.95,23),(12.048,18.15),(10.8,18.15)):
            px,py=xy(i,local);cuts.append(hole(px,py,P['probe_access_bore_diameter_mm'],-.1,T+.2))
    result=fuse(pieces).cut(fuse(cuts)).removeSplitter()
    # Trim only pad overhangs at the shared center seam. Neither bank overlaps
    # the other; locating bores retain material on their own side.
    split=P['frame_split_x_mm'];gap=.4
    mask=box(split+gap/2,-200,-1,250,400,T+2) if side>0 else box(split-250,-200,-1,250-gap/2,400,T+2)
    return result.common(mask).removeSplitter()


def export_operating(name,shape,quantity=1,side_print=False,test=False):
    s=shape.copy()
    if side_print:s.rotate(V(),V(0,1,0),90 if shape.BoundBox.XMin+shape.BoundBox.XMax>0 else -90)
    bb=s.BoundBox;s.translate(V(-bb.XMin,-bb.YMin,-bb.ZMin))
    export(name,s,quantity,test)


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


def main():
    OUT.mkdir(exist_ok=True)
    for kind,path in P['source_board_paths'].items():
        bp=SOURCE.parents[1]/path
        if bp.exists():check(kind+' reviewed PCB unchanged',hashlib.sha256(bp.read_bytes()).hexdigest()==H['source_board_sha256'][kind])
        else:AUDIT.setdefault('limitations',[]).append(kind+' PCB absent: using packaged reviewed geometry')
    for side,label in [(-1,'left'),(1,'right')]:
        shape=bank(side);export_operating('side-rail-'+label,shape)
        shape.translate(V(0,0,Z));add('Side_rail_'+label,shape,(.2,.29,.37))
    for front,name,y in [(True,'crossbar-front',-END),(False,'crossbar-rear',END)]:
        shape=crossbar(front);export_operating(name,shape);shape.translate(V(0,y,Z+T));add(name.replace('-','_'),shape,(.25,.35,.44))
        for side in (-1,1):
            for x in (side*76,side*91):add('Metal_crossbar_pin_'+name+'_'+str(x),cylinder(x,y,Z+T-3.5,1.5,6),(.7,.7,.72))
    mapping=[]
    for i,p in enumerate(G['positions_mm']):
        bolts,keys=tower_mounts(i)
        a=cradle(i);export_operating('station-'+str(i+1)+'-vertical-tower',a);add('Cradle_'+str(i+1),a)
        for j,(x,y) in enumerate(keys):add('Metal_station_pin_'+str(i+1)+'_'+str(j),cylinder(x,y,Z+T-3.5,1.5,6),(.7,.7,.72))
        place=upright_module_place(i)
        for j,x in enumerate((4,26)):add('Metal_PCB_locator_'+str(i+1)+'_'+str(j),copy_placed(cylinder(x,-25,-5.5,P['locator_pin_diameter_mm']/2,P['locator_pin_length_mm']),place),(.7,.7,.72))
        mapping.append({'station':i+1,'controller_port':CABLES['cables'][i]['controller_port'],'port_x_mm':p[0],'port_y_mm':p[1],'port_z_mm':p[2],'module_yaw_deg':G['module_yaw_deg'][i],'tower_height_mm':p[2]-1.6-(Z+T),'tower_M3_screw_length_mm':20,'cable_screen_mm':CABLES['cables'][i]['route_screen_mm']})
    a=carrier();export_operating('controller-carrier',a)
    cx,cy,cz=G['controller_bottom_face_xyz_mm'];add('Controller_carrier',copy_placed(a,App.Placement(V(cx,cy,P['controller_carrier_top_z_mm']),App.Rotation(V(1,0,0),180))))
    a=foot();export_operating('bench-foot-print-three',a,3)
    for j,(x,y) in enumerate(STAND):
        b=a.copy();b.translate(V(x,y,P['ground_z_mm']));add('Bench_foot_'+str(j+1),b)
        add('Metal_M4_stand_rod_'+str(j+1),cylinder(x,y,P['ground_z_mm']+5,2,P['m4_rod_length_mm']),(.7,.7,.72))
    export_operating('pin-fit-coupon-test-only',coupon(),test=True)
    check_assembly();save_native()
    with (OUT/'nominal-microphone-coordinates.csv').open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(mapping[0]),lineterminator='\n');w.writeheader();w.writerows(mapping)
    with (OUT/'assembled-survey-template.csv').open('w',newline='') as f:
        fields=['station','controller_port','module_serial','measured_pcb_thickness_mm','measured_port_x_mm','measured_port_y_mm','measured_port_z_mm','uncertainty_mm','temperature_C','assembly_id','phase_calibration_id','notes']
        w=csv.DictWriter(f,fieldnames=fields,lineterminator='\n');w.writeheader();w.writerows({'station':r['station'],'controller_port':r['controller_port']} for r in mapping)
    AUDIT['parameters_sha256']=hashlib.sha256((ROOT/'parameters.json').read_bytes()).hexdigest();AUDIT['builder_sha256']=hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    AUDIT['shared_source_sha256']={n:hashlib.sha256((SOURCE/n).read_bytes()).hexdigest() for n in ('fixture_config.py','board-compatibility.json')}
    AUDIT['source_board_sha256']=H['source_board_sha256'];AUDIT['input_sha256']={k:hashlib.sha256((ROOT/v).read_bytes()).hexdigest() for k,v in P.items() if k.endswith('_file')}
    AUDIT['total_installed_full_solid_volume_cm3']=sum(v['quantity']*v['volume_cm3_each'] for v in AUDIT['parts'].values() if not v['test_only'])
    (OUT/'validation.json').write_text(json.dumps(AUDIT,indent=2)+'\n')
    (OUT/'preview-meshes.json').write_text(json.dumps(mesh_data(MODELS,COLORS),separators=(',',':')))
    (OUT/'print-meshes.json').write_text(json.dumps(mesh_data(PRINTS,{}),separators=(',',':')))
    print('COMPLETE',len(PRINTS),'STLs',AUDIT['total_installed_full_solid_volume_cm3'],'cm3',flush=True)

if __name__=='__main__':main()
