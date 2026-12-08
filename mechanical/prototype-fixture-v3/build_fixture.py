"""FreeCAD 1.0 builder for the assessed split-bank prototype; units mm.

Individual STL/STEP files are in print pose. FCStd and assembly STEP are in
operating pose. Part solids are generated from parameters, not a live feature tree.
"""
from pathlib import Path
import csv
import hashlib
import json
import math
import sys
import xml.etree.ElementTree as ET
import zipfile
import FreeCAD as App
import Part
import Mesh

ROOT = Path(__file__).resolve().parent
OUT = ROOT/'output'
P = json.loads((ROOT/'parameters.json').read_text())
G = json.loads((ROOT/P['geometry_file']).read_text())
CABLES = json.loads((ROOT/P['cables_file']).read_text())
H = json.loads((ROOT/P['hardware_file']).read_text())
V = App.Vector
Z = P['frame_bottom_z_mm']
T = P['frame_thickness_mm']
SEAT = P['cartridge_seat_mm']
CB = P['cartridge_base_mm']
BOLTS = [(4.,18.),(26.,18.),(15.,32.)]
KEYS = [(10.,18.),(20.,18.)]
def anchor_posts(i):
    x=P['anchor_post_x_mm_by_station'][i]
    return [(x,-6.),(x,-18.)]
END = P['crossbar_y_mm']
STAND = [(-108.,-END),(108.,-END),(0.,END)]
PRINTS = {}
MODELS = {}
COLORS = {}
AUDIT = {'revision':P['revision'],'checks':[],'parts':{}}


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


def triangle_layer(z,h,width=3):
    return fuse([bar(BOLTS[j],BOLTS[(j+1)%3],width,z,h) for j in range(3)])


def receiver_pair(z,h):
    d=P['registration_socket_diameter_mm']
    return [cylinder(*KEYS[0],z,d/2,h),slot(*KEYS[1],z,d,1.,h)]


def cartridge():
    pieces=[triangle_layer(0,CB),bar((4,30),(26,30),5,0,CB)]
    pieces += [cylinder(x,y,0,4,CB) for x,y in BOLTS]
    pieces += [cylinder(x,y,0,3.5,CB) for x,y in KEYS]
    for x,y in [(4,30),(26,30),(15,17)]:
        pieces.append(Part.makeCone(3.0,1.5 if x==15 else 2.5,SEAT-CB,V(x,y,CB)))
    for x in (4,26): pieces.append(Part.makeCone(3.3,2.7,SEAT-CB-.5,V(x,25,CB)))
    cuts=[hole(x,y,P['m3_clearance_mm']) for x,y in BOLTS]
    cuts += [hexagon(x,y,CB-P['m3_nut_height_mm'],P['m3_nut_flats_mm'],P['m3_nut_height_mm']+.1) for x,y in BOLTS]
    cuts += receiver_pair(-.1,P['registration_base_depth_mm']+.1)
    for x in (4,26):
        cuts += [hole(x,30,P['m2_clearance_mm']),cylinder(x,30,SEAT-.6,1.5,1.),
                 hexagon(x,30,-.1,P['m2_nut_flats_mm'],P['m2_nut_height_mm']+.1)]
        floor=SEAT-.5+2.6-P['locator_pin_length_mm']
        cuts.append(cylinder(x,25,floor,P['locator_socket_diameter_mm']/2,SEAT-floor+1))
    return fuse(pieces).cut(fuse(cuts)).removeSplitter()


def tower(height):
    check('tower height at least two 4mm end rings',height>=8,round(height,4))
    pieces=[triangle_layer(0,4),triangle_layer(height-4,4)]
    pieces += [cylinder(x,y,0,4,height) for x,y in BOLTS]
    pieces += [cylinder(x,y,z,3.5,4) for x,y in KEYS for z in (0,height-4)]
    cuts=[hole(x,y,P['m3_clearance_mm']) for x,y in BOLTS]
    cuts += receiver_pair(-.1,3.1)+receiver_pair(height-3,3.1)
    return fuse(pieces).cut(fuse(cuts)).removeSplitter()


def anchor(height,i):
    # Right-handed print XY is (board X,-board Y); upright print stays upright.
    posts=[(x,-y) for x,y in anchor_posts(i)]
    pieces=[box(4.56,6,0,16,12,4)]
    pieces += [bar((x,y),(12.56,y),5,0,4) for x,y in posts]
    pieces += [cylinder(x,y,0,3.5,height) for x,y in posts]
    cuts=[hole(x,y,P['m3_clearance_mm']) for x,y in posts]
    cuts += [hexagon(x,y,-.1,P['m3_nut_flats_mm'],P['m3_nut_height_mm']+.1) for x,y in posts]
    for y in (10,14):
        for x in (6.06,19.06): cuts.append(box(x-1.25,y-1.4,-.1,2.5,2.8,4.2))
        # Open upper groove completes each inverted-U tie passage.
        cuts.append(box(4.81,y-1.4,2.2,15.5,2.8,1.9))
    return fuse(pieces).cut(fuse(cuts)).removeSplitter()


def anchor_placement(i):
    beta=G['module_yaw_deg'][i]
    rotation=App.Rotation(V(0,0,1),beta)
    point=module_placement(i,0).Base
    return App.Placement(V(point.x,point.y,G['positions_mm'][i][2]-1),rotation)


def mount_length_and_pad(i, anchor=False):
    rise=G['positions_mm'][i][2]
    ideal=55-rise if anchor else Z+T+.5-rise-1.5
    length=int(math.ceil(ideal/5)*5)
    return length, length-ideal


def bank(side):
    inner=side*P['rail_inner_x_mm'];outer=side*P['rail_outer_x_mm'];end=P['crossbar_y_mm']
    pieces=[bar((x,-end),(x,end),6,0,T) for x in (inner,outer)]
    pieces += [bar((inner,y),(outer,y),12,0,T) for y in (-end,end)]
    cuts=[]
    for i,point in enumerate(G['positions_mm']):
        if point[0]*side<0:continue
        _,pad=mount_length_and_pad(i)
        for j,p in enumerate(BOLTS):
            a=xy(i,p);b=xy(i,BOLTS[(j+1)%3])
            pieces += [bar(a,b,5,0,T),cylinder(*a,0,5.5,T+pad)]
            cuts.append(hole(*a,P['m3_clearance_mm']))
        for p in KEYS:
            a=xy(i,p)
            pieces.append(cylinder(*a,0,4,T))
            cuts.append(cylinder(*a,-.1,P['registration_socket_diameter_mm']/2,3.6))
        for p,rail in [((15.,18.),outer),((15.,32.),inner)]:
            a=xy(i,p);pieces.append(bar(a,(rail,a[1]),6,0,T))
        _,pad=mount_length_and_pad(i,True)
        for p in anchor_posts(i):
            a=xy(i,p)
            pieces += [bar(a,(outer,a[1]),6,0,T),cylinder(*a,0,5.5,T+pad)]
            cuts.append(hole(*a,P['m3_clearance_mm']))
    for y in (-end,end):
        for x in (side*83,side*97):cuts.append(hole(x,y,P['m3_clearance_mm']))
        for x in (side*76,side*91): cuts.append(cylinder(x,y,T-3.5,P['registration_socket_diameter_mm']/2,3.6))
    return fuse(pieces).cut(fuse(cuts)).removeSplitter()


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
              (lower_left,front_rods[0]),(lower_right,front_rods[1]),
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
        result['Module_other_components_'+str(i+1)]=copy_placed(box(0,0,1.6,30,34,2.5),place)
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


def check_assembly():
    electronics_models=electronics()
    fixtures={k:v for k,v in MODELS.items() if not k.startswith(('Metal_','Fastener_'))}
    for j,(name,a) in enumerate(fixtures.items()):
        for other,b in list(fixtures.items())[:j]:no_overlap(name+' / '+other,a,b)
        for other,b in electronics_models.items():
            no_overlap(name+' clear '+other,a,b)
    x,y,z=G['controller_bottom_face_xyz_mm']
    ant=H['controller']['antenna_expanded_box_relative_bottom']
    antenna=box(x+ant['x'][0],y+ant['y'][0],z+ant['z'][0],ant['x'][1]-ant['x'][0],ant['y'][1]-ant['y'][0],ant['z'][1]-ant['z'][0])
    for name,a in MODELS.items():no_overlap(name+' antenna exclusion',a,antenna)
    for i,point in enumerate(G['positions_mm']):
        opening=cylinder(point[0],point[1],point[2]-.01,1.5,200)
        for name,a in MODELS.items():no_overlap(name+' acoustic column '+str(i+1),a,opening)
        # 2 micron board-plane slice: only three designated bearing areas/pins.
        contact=copy_placed(box(0,0,-.001,30,34,.002),module_placement(i,point[2]))
        allowed=[cylinder(15,17,-.01,1.501,.02)]
        for x0 in (4,26):
            allowed.append(cylinder(x0,30,-.01,2.501,.02).cut(cylinder(x0,30,-.02,1.499,.04)))
        allowed=copy_placed(fuse(allowed),module_placement(i,point[2]))
        for name,a in fixtures.items():
            actual=a.common(contact)
            if actual.Volume>1e-8:
                check(name+' prescribed PCB supports '+str(i+1),actual.cut(allowed).Volume<1e-5)
    # Original screened harness with 6 mm departure and 3 mm free-cable radii.
    for i,route in enumerate(CABLES['cables']):
        vertices=route['polyline_xyz_mm']
        for segment in range(3):
            tube=capsule(vertices[segment],vertices[segment+1],3 if segment==1 else 6)
            for name,a in fixtures.items():no_overlap(name+' cable '+str(i+1)+' segment '+str(segment),a,tube)
        check('cable '+str(i+1)+' has 20mm nominal margin',route['route_screen_mm']<=130,route['route_screen_mm'])
    for name,a in electronics_models.items():
        if name.startswith('Module_other_components_'):continue
        color=(.15,.5,.26) if 'board' in name else (.5,.52,.55)
        add(name,a,color)
    print('Assembly checks passed',len(AUDIT['checks']),flush=True)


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
    doc=App.newDocument('SplitPrototypeV3')
    group=doc.addObject('App::DocumentObjectGroup','Printed_assembly')
    refs=doc.addObject('App::DocumentObjectGroup','Reference_electronics_and_hardware')
    for name,shape in MODELS.items():
        obj=doc.addObject('Part::Feature',name);obj.Label=name.replace('_',' ');obj.Shape=shape
        reference=name.startswith(('Microphone_','Module_','MEMS_','Metal_','Fastener_')) or name in ('Controller_board','Controller_components')
        (refs if reference else group).addObject(obj)
        obj.addProperty('App::PropertyString','Purpose');obj.Purpose='Reference: do not print' if reference else 'Assembled operating pose; print separate STL'
        if App.GuiUp:obj.ViewObject.ShapeColor=COLORS[name]
    doc.recompute();path=OUT/'prototype-fixture-v3.FCStd';doc.saveAs(str(path))
    if not App.GuiUp:save_headless_view_metadata(doc,path)
    Part.Compound(list(MODELS.values())).exportStep(str(OUT/'assembly-reference.step'))


def main():
    OUT.mkdir(exist_ok=True)
    for kind,path in [('controller','cad/kicad9-pcb/controller-E4/mic-controller.kicad_pcb'),('module','cad/kicad9-pcb/module/mic-module.kicad_pcb')]:
        board_path=ROOT.parents[1]/path
        if board_path.exists():
            actual=hashlib.sha256(board_path.read_bytes()).hexdigest()
            check(kind+' reviewed PCB unchanged',actual==H['source_board_sha256'][kind])
        else:
            AUDIT.setdefault('limitations',[]).append(kind+' PCB not present; using packaged reviewed dimensions and recorded PCB hash')
    base_cartridge=cartridge();export('microphone-cartridge-print-eight',base_cartridge,8)
    for side,label in [(-1,'left'),(1,'right')]:
        shape=bank(side);export('bank-frame-'+label,shape)
        placed=shape.copy();placed.translate(V(0,0,Z));add('Bank_frame_'+label,placed,(.2,.29,.37))
    for front,name,y in [(True,'crossbar-front',-END),(False,'crossbar-rear',END)]:
        shape=crossbar(front);export(name,shape)
        placed=shape.copy();placed.translate(V(0,y,Z+T));add(name.replace('-','_'),placed,(.25,.35,.44))
        for side in (-1,1):
            for x in (side*76,side*91):add('Metal_crossbar_pin_'+name+'_'+str(x),cylinder(x,y,Z+T-3.5,1.5,6),(.7,.7,.72))
    mapping=[]
    for i,point in enumerate(G['positions_mm']):
        cartridge_place=module_placement(i,point[2]+SEAT)
        add('Cartridge_'+str(i+1),copy_placed(base_cartridge,cartridge_place))
        height=Z-point[2]-SEAT
        tower_shape=tower(height);export('station-'+str(i+1)+'-tower',tower_shape)
        add('Tower_'+str(i+1),copy_placed(tower_shape,module_placement(i,Z)),(.34,.48,.57))
        for label,base in [('upper',Z),('lower',point[2]+SEAT)]:
            for j,(x,y) in enumerate(KEYS):
                # Upper pins run into the frame; lower pins run into the cartridge.
                pin=cylinder(x,y,-3.5 if label=='upper' else -2.5,1.5,6)
                add('Metal_station_pin_'+str(i+1)+'_'+label+'_'+str(j),copy_placed(pin,module_placement(i,base)),(.7,.7,.72))
        for j,x in enumerate((4,26)):
            pin=cylinder(x,25,3.1,.75,6)
            add('Metal_PCB_locator_'+str(i+1)+'_'+str(j),copy_placed(pin,cartridge_place),(.7,.7,.72))
        anchor_shape=anchor(Z-(point[2]-1),i);export('station-'+str(i+1)+'-cable-anchor',anchor_shape)
        add('Cable_anchor_'+str(i+1),copy_placed(anchor_shape,anchor_placement(i)),(.32,.45,.64))
        screw,pad=mount_length_and_pad(i);anchor_screw,anchor_pad=mount_length_and_pad(i,True)
        route=CABLES['cables'][i]
        mapping.append({'station':i+1,'controller_port':route['controller_port'],'port_x_mm':point[0],'port_y_mm':point[1],
            'port_z_mm':point[2],'module_yaw_deg':G['module_yaw_deg'][i],'tower_height_mm':height,
            'station_M3_screw_length_mm':screw,'anchor_M3_screw_length_mm':anchor_screw,
            'station_head_pad_mm':pad,'anchor_head_pad_mm':anchor_pad,'cable_screen_mm':route['route_screen_mm']})
    carrier_shape=carrier();export('controller-carrier',carrier_shape)
    cx,cy,cz=G['controller_bottom_face_xyz_mm']
    place=App.Placement(V(cx,cy,P['controller_carrier_top_z_mm']),App.Rotation(V(1,0,0),180))
    add('Controller_carrier',copy_placed(carrier_shape,place))
    foot_shape=foot();export('bench-foot-print-three',foot_shape,3)
    for j,(x,y) in enumerate(STAND):
        foot_placed=foot_shape.copy();foot_placed.translate(V(x,y,P['ground_z_mm']));add('Bench_foot_'+str(j+1),foot_placed)
        add('Metal_M4_stand_rod_'+str(j+1),cylinder(x,y,-60,2,125),(.7,.7,.72))
    export('pin-fit-coupon-test-only',coupon(),test=True)
    check_assembly()
    save_native()
    fields=list(mapping[0])
    with (OUT/'nominal-microphone-coordinates.csv').open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=fields,lineterminator='\n');w.writeheader();w.writerows(mapping)
    with (OUT/'assembled-survey-template.csv').open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=['station','controller_port','module_serial','measured_port_x_mm','measured_port_y_mm','measured_port_z_mm','uncertainty_mm','temperature_C','assembly_id','phase_calibration_id','notes'],lineterminator='\n')
        w.writeheader();w.writerows({'station':r['station'],'controller_port':r['controller_port']} for r in mapping)
    AUDIT['parameters_sha256']=hashlib.sha256((ROOT/'parameters.json').read_bytes()).hexdigest()
    AUDIT['builder_sha256']=hashlib.sha256(Path(__file__).read_bytes()).hexdigest()
    AUDIT['geometry_sha256']=hashlib.sha256((ROOT/P['geometry_file']).read_bytes()).hexdigest()
    AUDIT['source_board_sha256']=H['source_board_sha256']
    AUDIT['input_sha256']={k:hashlib.sha256((ROOT/v).read_bytes()).hexdigest() for k,v in P.items() if k.endswith('_file')}
    AUDIT['total_installed_full_solid_volume_cm3']=sum(v['quantity']*v['volume_cm3_each'] for v in AUDIT['parts'].values() if not v['test_only'])
    (OUT/'validation.json').write_text(json.dumps(AUDIT,indent=2)+'\n')
    (OUT/'preview-meshes.json').write_text(json.dumps(mesh_data(MODELS,COLORS),separators=(',',':')))
    (OUT/'print-meshes.json').write_text(json.dumps(mesh_data(PRINTS,{}),separators=(',',':')))
    print('COMPLETE',len(PRINTS),'STLs',AUDIT['total_installed_full_solid_volume_cm3'],'cm3 full solid',flush=True)


if __name__=='__main__':main()
