"""Overlay selected purchased hardware on checked v6 geometry.

Run with FreeCAD Python modules; --allow-proxies makes missing vendor CAD
explicit in the document and report. Without it, all rigid supplier models
are required. Printable STL files and the original assembly are never edited.
"""
import argparse
import csv
import hashlib
import json
import math
import os
from pathlib import Path
import sys
import zipfile
import xml.etree.ElementTree as ET

import FreeCAD as App
import Part

HERE = Path(__file__).resolve().parent
SOURCE = HERE.parent
V = App.Vector


def cylinder(r, h, z=0):
    return Part.makeCylinder(r, h, V(0, 0, z))


def nut(af, height, bore):
    r = af / math.sqrt(3)
    pts = [V(r * math.cos(math.radians(30 + 60 * i)), r * math.sin(math.radians(30 + 60 * i)), 0) for i in range(6)]
    return Part.Face(Part.makePolygon(pts + pts[:1])).extrude(V(0, 0, height)).cut(cylinder(bore / 2, height + .02, -.01))


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--layout', choices=['long-05', 'mass-04'], default='long-05')
    ap.add_argument('--allow-proxies', action='store_true')
    args = ap.parse_args()
    os.environ['ARRAY_LAYOUT'] = args.layout
    sys.path.insert(0, str(SOURCE))
    from fixture_config import P, G, OUT, ROOT
    from build_fixture import tower_mounts, save_headless_view_metadata, COLORS, mesh_data

    specifications = {
        '91292A833': ('screw', 2, 10, 3.8, 2),
        '91274A109': ('screw', 3, 20, 5.5, 3),
        '91274A107': ('screw', 3, 16, 5.5, 3),
        '97773A111': ('nut', 4, 1.6, 2.2),
        '93625A223': ('nut', 5.5, 4, 3.2),
        '97773A114': ('nut', 7, 3.2, 4.3),
        '90940A411': ('washer', 2.1, 4, .5),
        '98269A121': ('washer', 3.2, 6, .5),
        '98269A123': ('washer', 4.3, 8, .5),
        '91595A005': ('pin', 1.5, 6),
        '91595A100': ('pin', 3, 6),
        '2808-0004-0090': ('pin', 4, 90),
    }
    manifest = json.loads((HERE / 'models.json').read_text())
    missing = sorted(set(specifications) - set(manifest))
    if missing and not args.allow_proxies:
        raise RuntimeError('Missing supplier CAD: ' + ', '.join(missing) + '. Retrieve these models or use --allow-proxies for an explicitly partial assembly.')
    models, origins = {}, {}
    for part, spec in specifications.items():
        if part in manifest:
            entry = manifest[part]
            path = HERE / entry['file']
            assert hashlib.sha256(path.read_bytes()).hexdigest() == entry['sha256']
            shape = Part.read(str(path))
            assert shape.isValid() and len(shape.Solids) >= 1, part
            shape.Placement = App.Placement(V(*entry['translation_mm']), App.Rotation(V(*entry['rotation_axis']), entry['rotation_degrees'])).multiply(shape.Placement)
            models[part] = shape
            origins[part] = 'Supplier CAD: ' + entry['supplier']
        else:
            kind, *dim = spec
            if kind == 'screw':
                d, length, hd, hh = dim
                shape = cylinder(d / 2, length, -length).fuse(cylinder(hd / 2, hh))
            elif kind == 'nut':
                shape = nut(*dim)
            elif kind == 'washer':
                inner, outer, height = dim
                shape = cylinder(outer / 2, height).cut(cylinder(inner / 2, height + .02, -.01))
            else:
                d, length = dim
                shape = cylinder(d / 2, length)
            models[part] = shape
            origins[part] = 'DIMENSIONAL PROXY; supplier CAD pending'

    base = OUT / P['native_filename']
    doc = App.openDocument(str(base))
    with zipfile.ZipFile(base) as archive:
        for view in ET.fromstring(archive.read('GuiDocument.xml')).iter('ViewProvider'):
            for prop in view.iter('Property'):
                if prop.get('name') == 'ShapeColor':
                    packed = int(prop.find('PropertyColor').get('value'))
                    COLORS[view.get('name')] = tuple(((packed >> shift) & 255)/255 for shift in (24,16,8))
    # Retain independently checked locator placement before replacing old metal.
    locator_origins = {}
    for obj in doc.Objects:
        label = obj.Label.replace(' ', '_')
        if label.startswith('Metal_PCB_locator_'):
            station, index = label.removeprefix('Metal_PCB_locator_').split('_')
            bb = obj.Shape.BoundBox
            locator_origins[(int(station), int(index))] = ((bb.XMin+bb.XMax)/2, (bb.YMin+bb.YMax)/2, bb.ZMin)
    assert len(locator_origins) == 16
    # Existing locating pins/rods are replaced, not duplicated.
    for obj in list(doc.Objects):
        if obj.Label.replace(' ', '_').startswith('Metal_'):
            doc.removeObject(obj.Name)
    group = doc.addObject('App::DocumentObjectGroup', 'Selected_purchased_hardware')
    instances = []
    shapes, colors, preview_shapes = {}, {}, {}
    identity = App.Rotation()
    flip = App.Rotation(V(1, 0, 0), 180)

    def place(part, xyz, role, rotation=identity):
        shape = models[part].copy()
        shape.Placement = App.Placement(V(*xyz), rotation).multiply(shape.Placement)
        name = 'Purchased_' + str(len(instances) + 1)
        obj = doc.addObject('Part::Feature', name)
        obj.Label = part + ' | ' + role
        obj.Shape = shape
        group.addObject(obj)
        for prop, val in [('SupplierPartNumber', part), ('CADStatus', origins[part]), ('Purpose', 'Reference hardware; DO NOT PRINT')]:
            obj.addProperty('App::PropertyString', prop)
            setattr(obj, prop, val)
        color = (.66, .68, .71) if part in manifest else (.60, .43, .24)
        COLORS[obj.Name] = color
        colors[obj.Name] = color
        shapes[obj.Name] = shape
        preview_shapes[obj.Name] = shape
        if part == '2808-0004-0090':
            # Vendor thread surfaces are expensive for the web mesher. The
            # unaltered supplier solid remains in native CAD and STEP.
            outline = cylinder(2, 90)
            outline.Placement = App.Placement(V(*xyz), rotation)
            preview_shapes[obj.Name] = outline
        instances.append({'part_number': part, 'role': role, 'cad_status': origins[part], 'origin_xyz_mm': list(xyz), 'rotation_quaternion': list(rotation.Q), 'object_name': obj.Name})

    def point(i, x, y, z):
        q = G['positions_mm'][i]
        b = math.radians(G['module_yaw_deg'][i])
        return (q[0] + math.cos(b) * (x - 14.68) + math.sin(b) * (y - 23), q[1] + math.sin(b) * (x - 14.68) - math.cos(b) * (y - 23), z)

    F, T, CB, E = (P[k] for k in ('frame_bottom_z_mm', 'frame_thickness_mm', 'crossbar_thickness_mm', 'crossbar_y_mm'))
    for i, q in enumerate(G['positions_mm']):
        z = q[2]
        yaw = App.Rotation(V(0, 0, 1), G['module_yaw_deg'][i])
        module_rotation = yaw.multiply(flip)
        for x in (4, 26):
            place('91292A833', point(i, x, 30, z + .5), f'station {i+1} PCB clamp {x}', yaw)
            place('90940A411', point(i, x, 30, z), f'station {i+1} PCB washer {x}', yaw)
            place('97773A111', point(i, x, 30, z - 6.4), f'station {i+1} PCB nut {x}', module_rotation)
            place('91595A005', locator_origins[(i+1, 0 if x == 4 else 1)], f'station {i+1} PCB locator {x}')
        bolts, keys = tower_mounts(i)
        for j, (x, y) in enumerate(keys):
            place('91595A100', (x, y, F + T - 3.5), f'station {i+1} frame locator {j+1}')
        for j, (xx, yy) in enumerate(P['tower_bolt_local_xy_by_station'][i]):
            x, y, _ = point(i, xx, yy, 0)
            place('91274A109', (x, y, F - .5), f'station {i+1} frame screw {j+1}', flip)
            place('93625A223', (x, y, F + T + 4.5), f'station {i+1} frame locknut {j+1}')
            for wz in (F - .5, F + T + 4):
                place('98269A121', (x, y, wz), f'station {i+1} frame washer {j+1}/{wz}')
    for y in (-E, E):
        for x in (-91, -76, 76, 91):
            place('91595A100', (x, y, F + T - 3.5), f'crossbar locator {x}/{y}')
        for x in (-97, -83, 83, 97):
            head = F + T + CB + .5
            place('91274A109', (x, y, head), f'crossbar screw {x}/{y}')
            place('93625A223', (x, y, F - .5 - 4), f'crossbar locknut {x}/{y}')
            for wz in (head - .5, F - .5):
                place('98269A121', (x, y, wz), f'crossbar washer {x}/{y}/{wz}')
    cx, cy, cz = G['controller_bottom_face_xyz_mm']
    CT, CD = P['controller_carrier_top_z_mm'], P['controller_carrier_thickness_mm']
    for dx, dy in ((-41, 42), (40.5, 42), (-20, -42)):
        x, y, head = cx + dx, cy + dy, cz - 2.1
        place('91274A107', (x, y, head), f'controller screw {dx}/{dy}', flip)
        place('93625A223', (x, y, CT + .5), f'controller locknut {dx}/{dy}')
        for wz in (head, CT):
            place('98269A121', (x, y, wz), f'controller washer {dx}/{dy}/{wz}')
    for j, (x, y) in enumerate(((-108, -E), (108, -E), (0, E))):
        place('2808-0004-0090', (x, y, P['ground_z_mm'] + 5), f'stand rod {j+1}')
        lower = F - .5 if j < 2 else F + T - .5
        for upper, wz, tag in ((True, CT, 'carrier upper'), (False, CT-CD-.5, 'carrier lower'), (True, F+T+CB, 'frame upper'), (False, lower, 'frame lower')):
            place('98269A123', (x, y, wz), f'stand {j+1} {tag} washer')
            place('97773A114', (x, y, wz + .5 if upper else wz - 3.2), f'stand {j+1} {tag} nut')
        place('97773A114', (x, y, P['ground_z_mm'] + P['foot_height_mm'] - 3.5), f'stand {j+1} foot nut')

    expected = {r['part_number']: int(r['installed_quantity']) for r in csv.DictReader((HERE/'shopping-list.csv').open()) if r['part_number'] != '70215K61'}
    counts = {part: sum(r['part_number'] == part for r in instances) for part in specifications}
    assert counts == expected, (counts, expected)
    doc.recompute()
    output = HERE / args.layout
    output.mkdir(exist_ok=True)
    stem = 'optimized-fixture-v6-' + args.layout + '-purchased-hardware'
    native = output / (stem + '.FCStd')
    doc.saveAs(str(native))
    save_headless_view_metadata(doc, native)
    Part.Compound([o.Shape for o in doc.Objects if o.TypeId == 'Part::Feature']).exportStep(str(output/(stem+'.step')))
    report = {'layout': args.layout, 'base_assembly_sha256': hashlib.sha256(base.read_bytes()).hexdigest(), 'supplier_cad_complete': not missing, 'missing_supplier_models': missing, 'counts': counts, 'instances': instances, 'non_rigid_items_not_modeled': ['70215K61 cable ties; installation shape depends on cable routing'], 'limitations': ['Supplier model orientation and fit must be checked when adding each new CAD file.', 'Proxies do not represent socket recesses, threads or nylon inserts.', 'Original print meshes and microphone positions are unchanged.']}
    (output/'hardware-assembly.json').write_text(json.dumps(report, indent=2)+'\n')
    # Reuse the standalone viewer but substitute the new hardware meshes.
    meshes = json.loads((OUT/'preview-meshes.json').read_text())
    meshes = {k:v for k,v in meshes.items() if not k.startswith('Metal_')}
    meshes.update(mesh_data(preview_shapes, colors))
    (output/'hardware-meshes.json').write_text(json.dumps(meshes,separators=(',',':')))
    from make_previews import HTML, cable_paths
    meshes.update(cable_paths())
    coords = list(csv.DictReader((OUT/'nominal-microphone-coordinates.csv').open()))
    prints = json.loads((OUT/'print-meshes.json').read_text())
    title = args.layout + ' v6 · selected hardware' + (' (supplier CAD incomplete)' if missing else '')
    html = HTML.replace('Optimized __LAYOUT__ fixture v6 — supported braces',title).replace('__LAYOUT__',args.layout).replace('__DATA__',json.dumps(meshes,separators=(',',':'))).replace('__PRINT_DATA__',json.dumps(prints,separators=(',',':'))).replace('__COORDS__',json.dumps(coords)).replace('__PRINT_OPTIONS__',''.join('<option value="'+n+'">Print: '+n+'</option>' for n in prints))
    html = html.replace('scale=145','scale=165')
    html = html.replace('Electronics and hardware simplified.', 'Gray rods: goBILDA CAD in FCStd/STEP; web silhouette simplified. Brown hardware: dimensioned proxies pending McMaster downloads. Do not print hardware.')
    (output/'preview.html').write_text(html)
    print(json.dumps({'output':str(output),'counts':counts,'missing_supplier_models':missing}))


if __name__ == '__main__':
    main()
