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
PRINT_MODELS = {}
D = P['dock_height_mm']
CB = P['cartridge_base_thickness_mm']
SEAT = LOW-D
MOUNT_BOLTS = [(-4,16),(-4,34),(34,34)]
KEYS = [(-4,25),(34,25)]
ANCHOR_BOLTS = [(.56,-16.5),(24.56,-16.5)]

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

def rounded_slot(x,y,z,diameter,extra,h):
    return fuse([cyl(x-extra/2,y,z,diameter/2,h),
                 cyl(x+extra/2,y,z,diameter/2,h),
                 box(x-extra/2,y-diameter/2,z,extra,diameter,h)])

def key_receivers(z,h,flange=False):
    diameter = P['key_flange_diameter_mm']+.3 if flange else P['key_socket_diameter_mm']
    return [cyl(-4,25,z,diameter/2,h), cyl(34,25,z,diameter/2,h) if flange else rounded_slot(34,25,z,diameter,2,h)]

def mount_outline(h):
    return fuse([box(-8,26,0,46,12,h), box(-8,14,0,13.5,15,h),
                 box(24.5,14,0,13.5,15,h), box(-8,14,0,46,5,h)])

def cartridge():
    # All eight cartridges print identically, with a short 6mm seat stack.
    pieces = [mount_outline(CB)]
    for x,y in [(4,30),(26,30)]:
        pieces.append(Part.makeCone(5,2.5,SEAT-CB,V(x,y,CB)))
    pieces.append(Part.makeCone(3.5,1.5,SEAT-CB,V(15,17,CB)))
    for x in (4,26):
        pieces.append(Part.makeCone(3.3,2.7,SEAT-CB-.5,V(x,25,CB)))
    pieces += [box(-7,25,0,5,8,SEAT+4), box(10.5,36,0,9,6,SEAT+4)]
    cuts = [hole(x,y,P['m3_clearance_mm']) for x,y in MOUNT_BOLTS]
    cuts += key_receivers(-.1,CB+.2)
    for x in (4,26):
        cuts += [hole(x,30,P['m2_clearance_mm']),
                 cyl(x,30,SEAT-.6,1.5,1),
                 hex_prism(x,30,P['m2_nut_across_flats_mm'],-.1,P['m2_nut_pocket_depth_mm']+.1)]
        bottom = SEAT-.5+P['locator_pin_projection_mm']-P['locator_pin_length_mm']
        cuts.append(cyl(x,25,bottom,P['locator_socket_diameter_mm']/2,SEAT-bottom+1))
    # Open-top screw guides and nut wells: no horizontal bore roofs to support.
    cuts += [side_hole((-8,28,SEAT+.8),(1,0,0),P['m2_clearance_mm'],8),
             box(-8,28-P['side_screw_guide_width_mm']/2,SEAT+.8,8,P['side_screw_guide_width_mm'],5),
             side_nut((-7.1,28,SEAT+.8),(1,0,0)),
             box(-7.1,28-P['m2_nut_across_flats_mm']/2,SEAT+.8,P['m2_nut_pocket_depth_mm']+.1,P['m2_nut_across_flats_mm'],5),
             side_hole((15,43,SEAT+.8),(0,-1,0),P['m2_clearance_mm'],8),
             box(15-P['side_screw_guide_width_mm']/2,35,SEAT+.8,P['side_screw_guide_width_mm'],8,5),
             side_nut((15,42.1,SEAT+.8),(0,-1,0)),
             box(15-P['m2_nut_across_flats_mm']/2,42.1-P['m2_nut_pocket_depth_mm']-.1,SEAT+.8,P['m2_nut_across_flats_mm'],P['m2_nut_pocket_depth_mm']+.1,5)]
    return fuse(pieces).cut(fuse(cuts)).removeSplitter()

def riser():
    h=P['height_step_mm']
    # Linked vertical posts: no box roofs or inaccessible support cavities.
    pieces=[bar((-4,16),(-4,34),3,0,h),bar((34,16),(34,34),3,0,h),
            bar((-4,34),(34,34),3,0,h),bar((-4,17),(34,17),3,0,h),
            bar((15,34),(15,38),3,0,h)]
    for x,y in MOUNT_BOLTS+[(34,16),(15,17),(15,38)]:
        pieces.append(cyl(x,y,0,4.5,h))
    for x,y in KEYS:
        pieces += [cyl(x,y,0,4.2,h-2),
                   Part.makeCone(4.2,6,3,V(x,y,h-5)),cyl(x,y,h-2,6,2)]
    cuts = [hole(x,y,P['m3_clearance_mm']) for x,y in MOUNT_BOLTS]
    cuts += key_receivers(-.1,h+.2)
    cuts += key_receivers(h-P['key_flange_recess_mm'],P['key_flange_recess_mm']+.1,flange=True)
    return fuse(pieces).cut(fuse(cuts)).removeSplitter()

def alignment_key(diameter=None):
    diameter=P['key_diameter_mm'] if diameter is None else diameter
    ft=P['key_flange_thickness_mm']
    return fuse([cyl(0,0,0,P['key_flange_diameter_mm']/2,ft),
                 cyl(0,0,ft,diameter/2,P['key_projection_mm']-.3),
                 Part.makeCone(diameter/2,diameter/2-.3,.3,V(0,0,ft+P['key_projection_mm']-.3))])

def cable_anchor(height):
    pieces=[box(-4.44,-24.5,0,34,16,3),cyl(12.56,-16.5,3,8,height-3)]
    cuts=[hole(x,y,P['m3_clearance_mm']) for x,y in ANCHOR_BOLTS]
    for y in (-19.5,-13.5):
        for x in (8.56,16.56):
            cuts.append(box(x-1.5,y-1.3,-.1,3,2.6,height+.2))
    return fuse(pieces).cut(fuse(cuts)).removeSplitter()

def station_dock(i):
    # Two connected rails give each cable anchor two paths back to the ring.
    pieces=[bar((-4,-16.5),(-4,34),6,0,D),bar((34,-16.5),(34,34),6,0,D),
            bar((-4,-16.5),(34,-16.5),12,0,D),bar((-4,17),(34,17),6,0,D),
            bar((-4,32),(34,32),12,0,D)]
    for x,y in KEYS:pieces.append(cyl(x,y,0,6,D))
    for x,y in MOUNT_BOLTS+[(34,16)]:pieces.append(cyl(x,y,0,5,D))
    cuts=[hole(x,y,P['m3_clearance_mm']) for x,y in MOUNT_BOLTS+ANCHOR_BOLTS]
    cuts += key_receivers(D-P['key_flange_recess_mm'],P['key_flange_recess_mm']+.1,flange=True)
    cuts += [hole(x,30,3.8) for x in (4,26)]
    for y in (-19.5,-13.5):
        cuts.append(box(6.96,y-1.4,D-2,11.2,2.8,2.1))
    cuts.append(digit_cut(i+1,13,34.3,D-.6))
    return fuse(pieces).cut(fuse(cuts)).removeSplitter()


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

ATTACH = [(106*math.cos(math.radians(a)),106*math.sin(math.radians(a))) for a in P['controller_support_angles_deg']]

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
    # Receiver coupon stays separate from keys; print actual keys beside it.
    shapes=[]
    diameters=[1.45,1.50,1.55,1.60,1.65,1.70]
    for n,d in enumerate(diameters):
        shape=box(n*12,0,0,11,14,6)
        shape=shape.cut(cyl(n*12+5.5,5,2.1,d/2,4.1))
        shape=shape.cut(digit_cut(n+1,n*12+4,9,5.4))
        shapes.append(shape)
    shapes.append(box(0,14,0,71,3,2))
    # A mating stack for the nominal key (flange well below, shaft receiver above).
    shapes.append(box(77,0,0,16,22,4))
    shapes.append(box(93,0,0,16,22,3))
    shape=fuse(shapes)
    shape=shape.cut(fuse([cyl(85,8,4-P['key_flange_recess_mm'],(P['key_flange_diameter_mm']+.3)/2,P['key_flange_recess_mm']+.1),
                          cyl(101,8,-.1,P['key_socket_diameter_mm']/2,3.2),
                          hex_prism(85,17,P['m2_nut_across_flats_mm'],-.1,P['m2_nut_pocket_depth_mm']+.1),
                          hole(85,17,P['m2_clearance_mm'])])).removeSplitter()
    # Couple the two test pads to the pin strip by a low connecting runner.
    shape=fuse([shape,box(70,14,0,39,3,2)])
    return shape,diameters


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
    PRINT_MODELS[name] = shape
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
    print('Building v2 modular fixture',flush=True)
    check('positive seat heights',LOW>T+.5 and HIGH>=LOW)
    check('locator fits nominal minimum hole/slot',PIN<1.80,PIN)
    check('tray spacer stack',abs(P['controller_tray_base_z_mm']-T-P['controller_spacer_length_mm'])<1e-8)
    doc = App.newDocument('PrototypeFixtureV2')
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
    docks=[transformed(station_dock(i),station_transform(i)) for i in range(8)]
    global_clearances=[hole(x,y,P['m3_clearance_mm']) for x,y in ATTACH]
    for i in range(8):
        global_clearances += [transformed(hole(x,y,P['m3_clearance_mm']),station_transform(i)) for x,y in MOUNT_BOLTS+ANCHOR_BOLTS]
        global_clearances += [transformed(hole(x,30,3.8),station_transform(i)) for x in (4,26)]
    # Cut after union: the ring must not refill a dock's mounting bores.
    main_frame=fuse([base]+docks).cut(fuse(global_clearances)).removeSplitter()
    feature(doc,print_group,'Main_frame',main_frame,(.18,.27,.36))
    export_part('main-frame',main_frame)
    print('Flat frame exported',flush=True)
    mount=cartridge()
    riser_shape=riser()
    key=alignment_key()
    anchor_low=cable_anchor(LOW+P['cable_anchor_top_above_seat_mm']-D)
    anchor_high=cable_anchor(HIGH+P['cable_anchor_top_above_seat_mm']-D)
    for name,shape in [('microphone-cartridge-print-eight',mount),('height-riser-print-four',riser_shape),
                       ('alignment-key-print-24-plus-spares',key),('cable-anchor-low-print-four',anchor_low),
                       ('cable-anchor-high-print-four',anchor_high)]:
        export_part(name,shape)
        print('Exported',name,flush=True)
    seats=[]
    fixture_solids=[main_frame]
    for i in range(8):
        seat=LOW if i%2==0 else HIGH
        seats.append(seat)
        station=station_transform(i)
        high=i%2==1
        parts=[('Microphone_cartridge_'+str(i+1),mount,D+(P['height_step_mm'] if high else 0),(.18,.43,.67)),
               ('Cable_anchor_'+str(i+1),anchor_high if high else anchor_low,D,(.28,.44,.62))]
        if high:parts.append(('Height_riser_'+str(i+1),riser_shape,D,(.36,.45,.54)))
        for name,shape,z,color in parts:
            placed=shape.copy();placed.translate(V(0,0,z));placed=transformed(placed,station)
            feature(doc,print_group,name,placed,color);fixture_solids.append(placed)
        for level in ([D,D+P['height_step_mm']] if high else [D]):
            for n,(x,y) in enumerate(KEYS):
                placed=key.copy();placed.translate(V(x,y,level-P['key_flange_recess_mm']));placed=transformed(placed,station)
                feature(doc,print_group,'Alignment_key_'+str(i+1)+'_'+str(int(level))+'_'+str(n+1),placed,(.85,.53,.19))
                fixture_solids.append(placed)
        pin_bottom=seat-.5+P['locator_pin_projection_mm']-P['locator_pin_length_mm']
        for n,x in enumerate((4,26)):
            pin=transformed(cyl(x,25,pin_bottom,PIN/2,P['locator_pin_length_mm']),station)
            feature(doc,ref_group,'Metal_locator_'+str(i+1)+'_'+str(n+1),pin,(.65,.67,.71),True)
            fixture_solids.append(pin)
    frame=Part.Compound(fixture_solids)
    # Interfaces must be touching without positive-volume overlap.
    for a in range(len(fixture_solids)):
        for b in range(a):
            sa,sb=fixture_solids[a],fixture_solids[b]
            if sa.BoundBox.intersect(sb.BoundBox):
                overlap=sa.common(sb).Volume
                check('fixture solids '+str(a)+' / '+str(b)+' do not intersect',overlap<1e-5,round(overlap,8))
    check('cartridge stack matches configured seat',abs(D+SEAT-LOW)<1e-9)
    check('metal locator socket floor >= 2mm',SEAT-.5+P['locator_pin_projection_mm']-P['locator_pin_length_mm']>=2)
    check('key flange captured by smaller cartridge hole',P['key_flange_diameter_mm']>P['key_socket_diameter_mm']+2)
    check('key stays below cartridge upper face',P['key_flange_thickness_mm']+P['key_projection_mm']-P['key_flange_recess_mm']<CB)
    print('Assembly interference checks complete',flush=True)
    # Broad planar load-bearing contact, rather than resting on keys or bolt tips.
    dock=station_dock(0)
    low_mount=mount.copy();low_mount.translate(V(0,0,D))
    high_riser=riser_shape.copy();high_riser.translate(V(0,0,D))
    high_mount=mount.copy();high_mount.translate(V(0,0,D+P['height_step_mm']))
    for label,lower,upper,z in [('low mount / dock',dock,low_mount,D),
                              ('riser / dock',dock,high_riser,D),
                              ('high mount / riser',high_riser,high_mount,D+P['height_step_mm'])]:
        lower_faces=[f for f in lower.Faces if abs(f.CenterOfMass.z-z)<1e-6 and f.normalAt(0,0).z>.99]
        upper_faces=[f for f in upper.Faces if abs(f.CenterOfMass.z-z)<1e-6 and f.normalAt(0,0).z<-.99]
        contact_area=sum(a.common(b).Area for a in lower_faces for b in upper_faces)
        check(label+' has >=200mm2 actual planar contact',contact_area>200,round(contact_area,3))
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
    station_test=fuse([mount_outline(D)]+[cyl(x,y,0,6,D) for x,y in KEYS])
    station_test=station_test.cut(fuse(key_receivers(D-P['key_flange_recess_mm'],P['key_flange_recess_mm']+.1,flange=True)+[hole(x,y,P['m3_clearance_mm']) for x,y in MOUNT_BOLTS]+[hole(x,30,3.8) for x in (4,26)])).removeSplitter()
    export_part('station-fit-base-test-only',station_test)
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
        check('station '+str(i+1)+' MEMS body clear of fixture',frame.common(mic).Volume<1e-5)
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
                    if n in ('Main_frame','Controller_tray') or n.startswith(('Microphone_cartridge_','Height_riser_','Cable_anchor_','Alignment_key_')) or n.startswith(('Controller_spacer_','Controller_bench_foot_'))}
    check('controller antenna 15mm expanded envelope clear of fixture',
          sum(antenna_hits.values()) < 1e-5, antenna_hits)
    for name,shape in list(MODELS.items()):
        if name=='Controller_tray' or name.startswith(('Controller_spacer_','Controller_bench_foot_')):
            for other,other_shape in MODELS.items():
                if name!=other and shape.BoundBox.intersect(other_shape.BoundBox):
                    overlap=shape.common(other_shape).Volume
                    check(name+' clears '+other,overlap<1e-5,round(overlap,8))
    check('array origin lies inside support triangle',all(ATTACH[i][0]*ATTACH[(i+1)%3][1]-ATTACH[i][1]*ATTACH[(i+1)%3][0]>0 for i in range(3)))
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
    previous=ROOT.parent/'prototype-fixture-v1/output/nominal-microphone-coordinates.csv'
    if previous.is_file():
        prior=list(csv.DictReader(previous.open()))
        check('all operating coordinates and channel mapping match v1',all(a.keys()==b.keys() and all(a[k]==str(b[k]) or (k!='controller_port' and abs(float(a[k])-float(b[k]))<1e-8) for k in a) for a,b in zip(prior,coords)))
    check('actual coordinate set noncoplanar',abs(determinant)>1,round(determinant,3))
    foot_end=P['controller_tray_base_z_mm']+P['controller_tray_thickness_mm']+length
    # Envelope screen only: actual controller height must also be checked.
    check('bench feet clear conservative controller component height',foot_end>ctrl_z+PCB_T+14+5,
          round(foot_end-(ctrl_z+PCB_T+14),2))
    AUDIT['coupon_socket_diameters_mm']=diameters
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
    print('Clearance and source checks complete',flush=True)
    doc.recompute()
    doc.saveAs(str(OUT/'prototype-fixture-v2.FCStd'))
    if not App.GuiUp:
        save_headless_view_metadata(doc,OUT/'prototype-fixture-v2.FCStd')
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
    print_preview={}
    for name,shape in PRINT_MODELS.items():
        verts,faces=shape.tessellate(.24)
        print_preview[name]={'color':[.18,.43,.67],
            'vertices':[[round(p.x,4),round(p.y,4),round(p.z,4)] for p in verts],'faces':faces}
    (OUT/'print-meshes.json').write_text(json.dumps(print_preview,separators=(',',':')))
    (OUT/'preview-meshes.json').write_text(json.dumps(preview,separators=(',',':')))
    quantities={'main-frame':1,'microphone-cartridge-print-eight':8,'height-riser-print-four':4,
        'alignment-key-print-24-plus-spares':24,'cable-anchor-low-print-four':4,'cable-anchor-high-print-four':4,
        'controller-tray':1,'controller-spacer-print-three':3,'bench-foot-print-three':3,'locator-fit-coupon':1,'station-fit-base-test-only':1}
    material={'qualification':'Full-solid CAD volumes, not slicer filament estimates; excludes supports, brim and spares',
        'parts':{n:{'quantity':quantities[n],'volume_cm3_each':round(v['volume_mm3']/1000,3)} for n,v in AUDIT['parts'].items()}}
    material['total_full_solid_volume_cm3']=round(sum(quantities[n]*v['volume_mm3']/1000 for n,v in AUDIT['parts'].items()),3)
    (OUT/'print-plan.json').write_text(json.dumps(material,indent=2)+'\n')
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
