"""Build with FreeCAD 1.0+ Python (App, Part and Mesh); no GUI required.

Run from FreeCAD's Python console:
    exec(open('/path/to/build_fixture.py').read(), {'__file__':'/path/to/build_fixture.py'})
All input dimensions are in parameters.json. Re-run after changing them.
CAD solids are editable Part features; changing a displayed property alone does
not regenerate geometry. Reference electronics are deliberately simplified.
"""
from pathlib import Path
import csv
import hashlib
import json
import math
import runpy
import time
import xml.etree.ElementTree as ET
import zipfile

import FreeCAD as App
import Part
import Mesh

ROOT = Path(__file__).resolve().parent
P = json.loads((ROOT / 'parameters.json').read_text())
OUT = ROOT / 'output'
OUT.mkdir(exist_ok=True)
V = App.Vector
R = P['aperture_radius_mm']
T = P['frame_thickness_mm']
LOW = P['low_seat_mm']
HIGH = LOW + P['height_step_mm']
PIN = P['locator_pin_diameter_mm']
PCB_T = P['pcb_thickness_reference_mm']
AUDIT = {'revision': P['revision'], 'freecad': App.Version()[:3], 'checks': [], 'parts': {}}
MODELS = {}
COLORS = {}

def check(name, condition, detail=None):
    AUDIT['checks'].append({'check': name, 'passed': bool(condition), 'detail': detail})
    if not condition:
        raise AssertionError((name, detail))

def box(x, y, z, dx, dy, dz):
    return Part.makeBox(dx, dy, dz, V(x, y, z))

def cyl(x, y, z, radius, height):
    return Part.makeCylinder(radius, height, V(x, y, z))

def fuse(items):
    return items[0].multiFuse(items[1:]).removeSplitter() if len(items) > 1 else items[0]

def hole(x, y, diameter, z=-1, h=100):
    return cyl(x, y, z, diameter / 2, h)

def hex_prism(x, y, flats, z, h):
    radius = flats / math.sqrt(3)
    points = [V(x + radius * math.cos(math.radians(30 + i * 60)),
                y + radius * math.sin(math.radians(30 + i * 60)), z) for i in range(6)]
    return Part.Face(Part.makePolygon(points + points[:1])).extrude(V(0, 0, h))

def side_hole(origin, axis, diameter, length):
    return Part.makeCylinder(diameter/2,length,V(*origin),V(*axis))

def side_nut(origin, axis):
    shape = hex_prism(0,0,P['m2_nut_across_flats_mm'],0,P['m2_nut_pocket_depth_mm']+.1)
    shape.rotate(V(0,0,0),App.Rotation(V(0,0,1),V(*axis)).Axis,
                 math.degrees(App.Rotation(V(0,0,1),V(*axis)).Angle))
    shape.translate(V(*origin))
    return shape

def bar(a, b, width, z, h):
    dx, dy = b[0] - a[0], b[1] - a[1]
    length = math.hypot(dx, dy)
    shape = box(0, -width / 2, z, length, width, h)
    shape.rotate(V(0, 0, 0), V(0, 0, 1), math.degrees(math.atan2(dy, dx)))
    shape.translate(V(a[0], a[1], 0))
    return shape

def station_transform(i):
    # Local board x is tangential; board y points radially outwards.
    # Local port (14.68,23) is exactly on the requested aperture circle.
    theta = math.radians(i * 45)
    u = (math.sin(theta), -math.cos(theta))
    v = (math.cos(theta), math.sin(theta))
    offset = V(R * v[0] - 14.68 * u[0] - 23 * v[0],
               R * v[1] - 14.68 * u[1] - 23 * v[1], 0)
    rotation = App.Rotation(V(0, 0, 1), i * 45 - 90)
    return App.Placement(offset, rotation)

def transformed(shape, placement):
    result = shape.copy()
    result.Placement = placement.multiply(result.Placement)
    return result

def point_world(i, xyz):
    return station_transform(i).multVec(V(*xyz))

def operating(xyz):
    # Proper rotation about X, then translate: acoustic bottom faces point +Z.
    return (xyz[0], -xyz[1], HIGH - xyz[2])

DIGITS = {
    '0':'abcdef', '1':'bc', '2':'abdeg', '3':'abcdg', '4':'bcfg',
    '5':'acdfg', '6':'acdefg', '7':'abc', '8':'abcdefg', '9':'abcdfg'
}

def digit_cut(number, x, y, z, scale=1):
    # Simple engraved seven-segment ID, 0.50 mm strokes at scale=1.
    seg = {'a':(0,0,2.8,.5), 'b':(2.3,.25,.5,1.5), 'c':(2.3,1.75,.5,1.5),
           'd':(0,3,2.8,.5), 'e':(0,1.75,.5,1.5), 'f':(0,.25,.5,1.5),
           'g':(0,1.5,2.8,.5)}
    cuts = [box(x + a*scale, y + b*scale, z, c*scale, d*scale, .8)
            for k in DIGITS[str(number)] for a,b,c,d in [seg[k]]]
    return fuse(cuts)

def module_mount(i, seat):
    # Skeletal U-shaped seat: port window x5.5..24.5,y19..26.
    pieces = [box(-2,26,0,34,12,T), box(-2,14,0,7.5,15,T),
              box(24.5,14,0,7.5,15,T), box(-2,14,0,34,5,T)]
    for x, y in [(4,30),(26,30)]:
        pieces.append(Part.makeCone(5, 2.5, seat - T, V(x,y,T)))
    pieces.append(Part.makeCone(3.5, 1.5, seat - T, V(15,17,T)))
    for x in (4,26):
        # Locator shoulder remains 0.5 mm BELOW the board reference face.
        pieces.append(Part.makeCone(3.3, 2.7, seat - T - .5, V(x,25,T)))
        pieces.append(cyl(x,25,seat-.5,PIN/2,.5 + P['locator_pin_projection_mm']-.3))
        pieces.append(Part.makeCone(PIN/2,max(.4,PIN/2-.2),.3,
                                   V(x,25,seat + P['locator_pin_projection_mm']-.3)))
    # Separate rigid cable/boot anchor, joined around the board's left edge.
    # Connector mouth center is x12.56,y0.50 (manufacturer footprint body).
    # Anchor has two vertical slots for a <=2.5 mm-wide zip tie.
    pieces += [box(-6,-18,0,4,37,T), box(-6,-18,0,27,7,T)]
    # Constant section keeps tie slots wholly inside the post rather than
    # grazing a tapered surface (which produced poor triangulation).
    anchor_top = seat+P['cable_anchor_top_above_seat_mm']
    pieces.append(cyl(12.56,-14.5,T,8,anchor_top-T))
    # Two gentle edge-seating screws keep the round/slot locators engaged while
    # the vertical clamps are tightened. They are NOT dimensional adjusters.
    pieces += [box(-7,25,0,5,8,seat+4),box(10.5,36,0,9,6,seat+4)]
    result = fuse(pieces)
    cuts = []
    for x in (4,26):
        cuts += [hole(x,30,P['m2_clearance_mm']),
                 cyl(x,30,seat-.6,1.5,1.0),
                 hex_prism(x,30,P['m2_nut_across_flats_mm'],-.1,
                           P['m2_nut_pocket_depth_mm']+.1)]
    for x in (7.56,17.56):
        cuts.append(box(x-1.5,-16.5,T-.1,3,4,anchor_top-T+.3))
    cuts += [side_hole((-8,28,seat+.8),(1,0,0),P['m2_clearance_mm'],8),
             side_nut((-7.1,28,seat+.8),(1,0,0)),
             side_hole((15,43,seat+.8),(0,-1,0),P['m2_clearance_mm'],8),
             side_nut((15,42.1,seat+.8),(0,-1,0))]
    cuts.append(digit_cut(i+1,13,34.3,T-.6))
    return result.cut(fuse(cuts)).removeSplitter()

def pcb_module(seat):
    shape = box(0,0,seat,30,34,PCB_T)
    holes = [hole(4,25,2),hole(4,30,2.4),hole(26,30,2.4),hole(14.68,23,.8)]
    # 3 x 2 slot, total length including round ends.
    slot = fuse([cyl(25.5,25,seat-1,1,PCB_T+2),
                 cyl(26.5,25,seat-1,1,PCB_T+2),
                 box(25.5,24,seat-1,1,2,PCB_T+2)])
    holes.append(slot)
    return shape.cut(fuse(holes)).removeSplitter()

def controller_pcb(z):
    shape = box(-45,-47,z,90,94,PCB_T)
    # Outline envelope includes the antenna notch; reference is not production CAD.
    shape = shape.cut(box(-10,-48,z-1,20,2.5,PCB_T+2))
    holes = [hole(x-45,y-47,3.2) for x,y in [(4,5),(85.5,5),(25,89),(60.5,89)]]
    return shape.cut(fuse(holes)).removeSplitter()

ATTACH = [(106*math.cos(math.radians(a)),106*math.sin(math.radians(a))) for a in (0,120,240)]

def tray():
    tt = P['controller_tray_thickness_mm']
    # Three rigid supports only; H4 intentionally absent to avoid board strain.
    pieces = [box(-51,-53,0,102,106,tt)]
    for x,y in ATTACH:
        start = (max(-45,min(45,x)),max(-46,min(46,y)))
        pieces += [bar(start,(x,y),10,0,tt), cyl(x,y,0,6,tt)]
    for x,y in [(-41,-42),(40.5,-42),(-20,42)]:
        pieces.append(cyl(x,y,tt,3,P['controller_seat_above_tray_mm']-tt))
    result = fuse(pieces)
    cuts = [box(-25,-80,-1,50,51,30)]  # Margin beyond the expanded antenna envelope.
    cuts.append(box(-32,-25,-1,64,56,tt+2))
    for x,y in ATTACH + [(-41,-42),(40.5,-42),(-20,42)]:
        cuts.append(hole(x,y,P['m3_clearance_mm']))
    # USB cable access along the NW corridor and front-left port access.
    cuts.append(box(-41,-54,-1,18,10,tt+2))
    return result.cut(fuse(cuts)).removeSplitter()

def coupon():
    # Only the rear board region is covered; microphone aperture stays open.
    diameters = [1.60,1.65,1.70,1.75,1.80,1.85]
    shapes = []
    for n,d in enumerate(diameters):
        x0 = n*35
        items = [box(x0,26.5,0,30,11,3)]
        for x in (4,26):
            items += [cyl(x0+x,25,0,3,3),
                      cyl(x0+x,25,3,d/2,2.3),
                      Part.makeCone(d/2,max(.4,d/2-.2),.3,V(x0+x,25,5.3))]
        if n < len(diameters)-1:
            items.append(box(x0+28,34,0,9,3,3))
        cuts = [digit_cut(n+1,x0+13,32.5,2.4)]
        for x in (4,26):
            cuts += [hole(x0+x,30,P['m2_clearance_mm']),
                     hex_prism(x0+x,30,P['m2_nut_across_flats_mm'],-.1,
                               P['m2_nut_pocket_depth_mm']+.1)]
        shape = fuse(items).cut(fuse(cuts))
        shapes.append(shape)
    return fuse(shapes), diameters

def feature(doc, group, name, shape, color, reference=False):
    obj = doc.addObject('Part::Feature',name)
    obj.Label = name.replace('_',' ')
    obj.Shape = shape
    group.addObject(obj)
    obj.addProperty('App::PropertyString','Purpose','Design')
    obj.Purpose = 'Simplified reference; do not print' if reference else 'Printable solid; millimeters'
    # Headless builds have no ViewObject; view colors are added to GuiDocument.xml later.
    try:
        obj.ViewObject.ShapeColor = color
        obj.ViewObject.LineColor = (.12,.14,.16)
    except AttributeError:
        pass
    MODELS[name] = shape
    COLORS[name] = color
    return obj

def export_part(name, shape):
    check(name+' valid BRep',shape.isValid())
    check(name+' single solid',len(shape.Solids)==1,len(shape.Solids))
    bb = shape.BoundBox
    check(name+' fits P2S with margin',bb.XLength <= 240 and bb.YLength <= 240 and bb.ZLength <= 240,
          [bb.XLength,bb.YLength,bb.ZLength])
    verts, faces = shape.tessellate(P['linear_mesh_tolerance_mm'])
    mesh = Mesh.Mesh([(verts[a],verts[b],verts[c]) for a,b,c in faces])
    if mesh.hasSelfIntersections():
        shape.exportBrep(str(OUT/(name+'-mesh-debug.brep')))
        mesh.write(str(OUT/(name+'-mesh-debug.stl')))
    check(name+' mesh closed',mesh.isSolid())
    check(name+' mesh no self-intersections',not mesh.hasSelfIntersections())
    mesh.write(str(OUT/(name+'.stl')))
    reread = Mesh.Mesh(str(OUT/(name+'.stl')))
    check(name+' exported STL closed/manifold',reread.isSolid() and not reread.hasNonManifolds())
    check(name+' exported STL no intersections',not reread.hasSelfIntersections())
    shape.exportStep(str(OUT/(name+'.step')))
    AUDIT['parts'][name] = {'bounds_mm':[round(bb.XLength,4),round(bb.YLength,4),round(bb.ZLength,4)],
                           'volume_mm3':round(shape.Volume,3),'triangles':len(faces)}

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

def main():
    started = time.time()
    # A rebuild must not leave previews for an older geometry in place.
    for name in ('preview.html','assembly-preview.png','printed-frame-preview.png','top-view.png'):
        (OUT/name).unlink(missing_ok=True)
    check('positive seat heights',LOW>T+.5 and HIGH>=LOW)
    check('locator fits nominal minimum hole/slot',PIN<1.80,PIN)
    check('tray spacer stack',abs(P['controller_tray_base_z_mm']-T-P['controller_spacer_length_mm'])<1e-8)
    doc = App.newDocument('PrototypeFixtureV1')
    print_group = doc.addObject('App::DocumentObjectGroup','Printable')
    ref_group = doc.addObject('App::DocumentObjectGroup','Reference_electronics_DO_NOT_PRINT')
    config = doc.addObject('App::FeaturePython','Design_inputs')
    config.addProperty('App::PropertyString','Generator','Inputs')
    config.Generator = 'Edit parameters.json and re-run build_fixture.py; no live recompute of Part solids'
    for key,value in P.items():
        if isinstance(value,(float,int)):
            prop = ''.join(p.capitalize() for p in key.split('_'))
            config.addProperty('App::PropertyFloat',prop,'Inputs')
            setattr(config,prop,value)
            config.setEditorMode(prop,1)
    base = cyl(0,0,0,P['ring_outer_radius_mm'],T).cut(cyl(0,0,-1,P['ring_inner_radius_mm'],T+2))
    local_mounts = []
    seats = []
    for i in range(8):
        seat = LOW if i%2==0 else HIGH
        seats.append(seat)
        print('Building station',i+1,'seat',seat,flush=True)
        mount = module_mount(i,seat)
        local_mounts.append(mount)
    frame = fuse([base]+[transformed(s,station_transform(i)) for i,s in enumerate(local_mounts)])
    frame = frame.cut(fuse([hole(x,y,P['m3_clearance_mm']) for x,y in ATTACH])).removeSplitter()
    feature(doc,print_group,'Array_frame',frame,(.18,.40,.65))
    export_part('array-frame',frame)
    tray_shape = tray()
    tray_obj = feature(doc,print_group,'Controller_tray',tray_shape,(.18,.40,.65))
    tray_obj.Placement.Base.z = P['controller_tray_base_z_mm']
    MODELS['Controller_tray'] = transformed(tray_shape,tray_obj.Placement)
    export_part('controller-tray',tray_shape)
    spacer = cyl(0,0,0,4,P['controller_spacer_length_mm']).cut(hole(0,0,P['m3_clearance_mm'])).removeSplitter()
    export_part('controller-spacer-print-three',spacer)
    for n,(x,y) in enumerate(ATTACH):
        s = spacer.copy()
        s.translate(V(x,y,T))
        feature(doc,print_group,'Controller_spacer_'+str(n+1),s,(.28,.44,.62))
    length=P['bench_foot_length_mm']
    foot=Part.makeCone(8,6,length)
    foot=foot.cut(fuse([hole(0,0,P['m3_clearance_mm']),
                       hex_prism(0,0,P['m3_nut_across_flats_mm'],length-3.2,3.3)])).removeSplitter()
    export_part('bench-foot-print-three',foot)
    for n,(x,y) in enumerate(ATTACH):
        placement=App.Placement(V(x,y,P['controller_tray_base_z_mm']+
                                   P['controller_tray_thickness_mm']+length),
                                App.Rotation(V(1,0,0),180))
        feature(doc,print_group,'Controller_bench_foot_'+str(n+1),transformed(foot,placement),(.28,.44,.62))
    coupon_shape,diameters = coupon()
    export_part('locator-fit-coupon',coupon_shape)
    # Coupon is separate from assembly; keep it at the side of the document.
    coupon_obj = feature(doc,print_group,'Fit_coupon',coupon_shape,(.68,.47,.20))
    coupon_obj.Placement.Base.x = 260
    if App.GuiUp:
        coupon_obj.ViewObject.Visibility = False
    MODELS.pop('Fit_coupon')
    coords = []
    support_volumes = []
    for i,seat in enumerate(seats):
        placement = station_transform(i)
        board = transformed(pcb_module(seat),placement)
        ref = feature(doc,ref_group,'Microphone_board_'+str(i+1),board,(.15,.50,.26),True)
        ref.addProperty('App::PropertyString','Port','Mapping')
        ref.Port = P['port_order_by_station'][i]
        check('station '+str(i+1)+' PCB has no fixture penetration',frame.common(board).Volume<1e-5,
              round(frame.common(board).Volume,8))
        # A cylindrical acoustic keepout is open through the full printed fixture height.
        acoustic_keepout = transformed(cyl(14.68,23,-1,1.5,100),placement)
        check('station '+str(i+1)+' acoustic R1.5 clear',frame.common(acoustic_keepout).Volume<1e-5)
        # Actual contact mask: only the allowed annuli and S3 disk may reach the board plane.
        contact_slice = transformed(box(-.2,-.2,seat-.001,30.4,34.4,.002),placement)
        allowed = []
        for x,y in [(4,30),(26,30)]:
            annulus = cyl(x,y,seat-.01,2.501,.02).cut(cyl(x,y,seat-.02,1.499,.04))
            allowed.append(annulus)
        allowed.append(cyl(15,17,seat-.01,1.501,.02))
        # Pins enter locator holes but aren't additional support contacts.
        for x in (4,26):
            allowed.append(cyl(x,25,seat-.01,PIN/2+.001,.02))
        unwanted = frame.common(contact_slice).cut(transformed(fuse(allowed),placement))
        check('station '+str(i+1)+' exactly prescribed support areas',unwanted.Volume<1e-5,
              round(unwanted.Volume,8))
        # Connector envelope from the manufacturer footprint, height conservative 14 mm.
        connector = transformed(box(4.305,.5,seat+PCB_T,16.51,15.75,14),placement)
        feature(doc,ref_group,'Module_RJ45_envelope_'+str(i+1),connector,(.48,.50,.53),True)
        check('station '+str(i+1)+' RJ45 clear of frame',frame.common(connector).Volume<1e-5)
        check('station '+str(i+1)+' RJ45 clear of tray',MODELS['Controller_tray'].common(connector).Volume<1e-5)
        mic = transformed(box(12,21.5,seat+PCB_T,4,3,1.5),placement)
        feature(doc,ref_group,'MEMS_body_reference_'+str(i+1),mic,(.70,.70,.66),True)
        datum = point_world(i,(4,25,seat))
        port = point_world(i,(14.68,23,seat))
        second = point_world(i,(26,25,seat))
        op_port = operating((port.x,port.y,port.z))
        op_datum = operating((datum.x,datum.y,datum.z))
        op_second = operating((second.x,second.y,second.z))
        coords.append({'station':i+1,'controller_port':P['port_order_by_station'][i],
                       'port_x_mm':round(op_port[0],6),'port_y_mm':round(op_port[1],6),'port_z_mm':round(op_port[2],6),
                       'normal_x':0,'normal_y':0,'normal_z':1,
                       'datum_A_x_mm':round(op_datum[0],6),'datum_A_y_mm':round(op_datum[1],6),'datum_A_z_mm':round(op_datum[2],6),
                       'datum_B_x_mm':round(op_second[0],6),'datum_B_y_mm':round(op_second[1],6),'datum_B_z_mm':round(op_second[2],6)})
    # Three-support controller, components behind the acoustic plane in operating pose.
    ctrl_z = P['controller_tray_base_z_mm']+P['controller_seat_above_tray_mm']
    ctrl_board = controller_pcb(ctrl_z)
    feature(doc,ref_group,'Controller_board_reference',ctrl_board,(.13,.43,.24),True)
    check('controller PCB clear of tray',MODELS['Controller_tray'].common(ctrl_board).Volume<1e-5)
    # Board antenna XY from production notes, conservative 4mm package height.
    # Expand its rectangular envelope by 15mm in all three directions.
    antenna_keepout = box(-24,-66.75,ctrl_z+PCB_T-15,48,36,34)
    antenna_hits = {n: round(s.common(antenna_keepout).Volume,8) for n,s in MODELS.items()
                    if n in ('Array_frame','Controller_tray') or n.startswith(('Controller_spacer_','Controller_bench_foot_'))}
    check('controller antenna 15mm expanded envelope clear of fixture',
          sum(antenna_hits.values()) < 1e-5, antenna_hits)
    # Component-side module references do not claim exact 3D model fidelity.
    # A 15.24cm harness screen uses approximate mouth centers, 20mm straight
    # departure at both ends, and 20mm additional routing allowance.
    jack_y = {'1A':24,'1B':44,'2A':64,'2B':84,'3A':17,'3B':37,'4A':57,'4B':77}
    cable_checks = []
    for i,seat in enumerate(seats):
        port = P['port_order_by_station'][i]
        side = -1 if port in ('1A','1B','2A','2B') else 1
        mouth_y = jack_y[port] + (3.56 if side>0 else -3.56) - 47
        a = V(side*44.5,mouth_y,ctrl_z+7)
        a_out = a + V(side*20,0,0)
        b = point_world(i,(12.56,.5,seat+7))
        b_out = point_world(i,(12.56,-19.5,seat+7))
        screen = (b_out-a_out).Length+40+20
        cable_checks.append({'station':i+1,'port':port,'routing_screen_mm':round(screen,2),
                             'under_152_4_mm':screen<152.4,
                             'qualification':'Approximate connector mouths; not a plug-envelope or bend-radius certification'})
    check('all nominal cable routing screens below 15.24cm',all(c['under_152_4_mm'] for c in cable_checks),cable_checks)
    (OUT/'cable-routing-screen.json').write_text(json.dumps(cable_checks,indent=2)+'\n')
    with (OUT/'nominal-microphone-coordinates.csv').open('w',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=list(coords[0]));writer.writeheader();writer.writerows(coords)
    survey_fields=['station','controller_port','module_serial','measured_port_x_mm','measured_port_y_mm','measured_port_z_mm',
                   'position_uncertainty_mm','measurement_method','temperature_C','assembly_id','phase_calibration_id','notes']
    with (OUT/'assembled-survey-template.csv').open('w',newline='') as f:
        writer=csv.DictWriter(f,fieldnames=survey_fields);writer.writeheader()
        writer.writerows({'station':r['station'],'controller_port':r['controller_port']} for r in coords)
    a,b,c,d = [V(r['port_x_mm'],r['port_y_mm'],r['port_z_mm']) for r in coords[:4]]
    determinant = (b-a).dot((c-a).cross(d-a))
    check('actual coordinate set noncoplanar',abs(determinant)>1,round(determinant,3))
    foot_end=P['controller_tray_base_z_mm']+P['controller_tray_thickness_mm']+length
    # Envelope screen only: actual controller height must also be checked.
    check('bench feet clear conservative controller component height',foot_end>ctrl_z+PCB_T+14+5,
          round(foot_end-(ctrl_z+PCB_T+14),2))
    AUDIT['coupon_pin_diameters_mm']=diameters
    AUDIT['source_board_hashes']={}
    AUDIT['source_board_hash_status']={}
    for label,path in [('controller','cad/kicad9-pcb/controller-E4/mic-controller.kicad_pcb'),
                       ('module','cad/kicad9-pcb/module/mic-module.kicad_pcb')]:
        src=ROOT.parent.parent/path
        expected=P['source_board_hashes'][label]
        if src.is_file():
            actual=hashlib.sha256(src.read_bytes()).hexdigest()
            check(label+' mechanical source snapshot unchanged',actual==expected)
            AUDIT['source_board_hashes'][label]=actual
            AUDIT['source_board_hash_status'][label]='verified against local PCB'
        else:
            # Portable download: source PCB is not required to rebuild this fixture.
            AUDIT['source_board_hashes'][label]=expected
            AUDIT['source_board_hash_status'][label]='expected snapshot; source PCB unavailable here'
    doc.recompute()
    doc.saveAs(str(OUT/'prototype-fixture-v1.FCStd'))
    if not App.GuiUp:
        save_headless_view_metadata(doc,OUT/'prototype-fixture-v1.FCStd')
    # STEP assembly includes the actual fitted pose, not the print coupon.
    Part.Compound(list(MODELS.values())).exportStep(str(OUT/'prototype-assembly-reference.step'))
    (OUT/'validation.json').write_text(json.dumps(AUDIT,indent=2)+'\n')
    # Portable preview mesh data, used by the static browser without FreeCAD.
    preview={}
    for name,shape in MODELS.items():
        verts,faces=shape.tessellate(.24)
        # Convert to operating pose so the shown ports face upwards.
        preview[name]={'color':COLORS[name],
                       'vertices':[[round(v,4) for v in operating((p.x,p.y,p.z))] for p in verts],
                       'faces':faces}
    (OUT/'preview-meshes.json').write_text(json.dumps(preview,separators=(',',':')))
    try:
        runpy.run_path(str(ROOT/'make_previews.py'),run_name='__main__')
    except ImportError:
        print('Optional previews require Pillow; CAD/STLs and coordinates were rebuilt.',flush=True)
    if App.GuiUp:
        import FreeCADGui as Gui
        Gui.activeDocument().activeView().viewAxonometric()
        Gui.activeDocument().activeView().fitAll()
    print('Complete:',len(AUDIT['checks']),'checks;',round(time.time()-started,1),'seconds',flush=True)
    return doc

if __name__ == '__main__':
    main()
