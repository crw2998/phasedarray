"""Write one Bambu Studio project (.3mf) per print plate from the verified STLs.

Each file holds one plate's parts, already laid out on a 256 x 256 mm bed
(Bambu Lab P2S, also P1S/X1C/A1), with object names and per-object
wall/infill overrides. No printer/filament/process preset is embedded: the
project uses whatever presets are selected in Bambu Studio when it is
opened (choose Bambu Lab P2S 0.4 nozzle, Bambu PLA Basic, 0.20mm Standard).

Format follows Bambu Studio's own writer (src/libslic3r/Format/bbs_3mf.cpp,
v02.09.01.70) in its non-split layout: mesh objects and component objects
inline in 3D/3dmodel.model, per-object settings and plate in
Metadata/model_settings.config. Needs only NumPy.
"""
from datetime import datetime, timezone
from pathlib import Path
import hashlib, json, zipfile
from xml.sax.saxutils import quoteattr, escape
import numpy as np
from fixture_config import OUT, P, LAYOUT

DEST = OUT / 'bambu-studio'
BED = 256.0          # mm, P2S printable area 0..256 in X and Y
MARGIN = 8.0         # keep parts this far inside the bed edge
GAP = 5.0            # minimum gap between part footprints (bounding boxes)
APP = 'BambuStudio-02.00.00.00'   # older than current releases: no "newer version" prompt

# Print settings layered on the user's process preset (P2S default: 2 walls, 15% grid).
# Frame-type parts carry little load: 3 walls, 15%. Towers set mic positions
# and take RJ45 plug-in loads: 5 walls, 40% (README starting values).
FRAME = {'wall_loops': '3', 'sparse_infill_density': '15%'}
TOWER = {'wall_loops': '5', 'sparse_infill_density': '40%'}

# (file stem, plate name, [(stl stem, centre x, centre y, z rotation deg, settings)])
PLATES = [
    ('plate-1-fit-coupons', 'Fit coupons (print first)', [
        ('key-receiver-coupon-test-only', 128, 150, 0, TOWER),   # receivers live in towers
        ('key-male-coupon-test-only', 128, 105, 0, FRAME)]),     # keys live on the frame
    ('plate-2-trial-towers', 'Trial towers: station 1 (high) and 3 (low)', [
        ('station-1-vertical-tower', 110, 128, 0, TOWER),
        ('station-3-vertical-tower', 146, 128, 0, TOWER)]),
    ('plate-3-left-rail-front-crossbar', 'Left rail + front crossbar (test a keyed joint)', [
        ('side-rail-left', 100, 128, 0, FRAME),
        ('crossbar-front', 165, 128, 90, FRAME)]),
    ('plate-4-right-rail-rear-crossbar-feet', 'Right rail + rear crossbar + 3 feet', [
        ('side-rail-right', 95, 128, 0, FRAME),
        ('crossbar-rear', 155, 128, 90, FRAME),
        ('bench-foot-print-three', 195, 85, 0, FRAME),
        ('bench-foot-print-three', 195, 128, 0, FRAME),
        ('bench-foot-print-three', 195, 171, 0, FRAME)]),
    ('plate-5-towers-2-4-5-6-7-8', 'Remaining towers 2, 4, 5, 6, 7, 8', [
        ('station-2-vertical-tower', 78, 98, 0, TOWER),
        ('station-4-vertical-tower', 128, 98, 0, TOWER),
        ('station-5-vertical-tower', 178, 98, 0, TOWER),
        ('station-6-vertical-tower', 78, 158, 0, TOWER),
        ('station-7-vertical-tower', 128, 158, 0, TOWER),
        ('station-8-vertical-tower', 178, 158, 0, TOWER)]),
    ('plate-6-controller-carrier', 'Controller carrier', [
        ('controller-carrier', 128, 128, 0, FRAME)]),
]


def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()


def read_stl(path):
    data = path.read_bytes()
    n = int(np.frombuffer(data, '<u4', 1, 80)[0])
    assert len(data) == 84 + 50 * n, ('binary STL expected', path)
    rec = np.frombuffer(data, np.dtype([('n', '<f4', 3), ('v', '<f4', (3, 3)), ('a', '<u2')]), n, 84)
    verts, tris = np.unique(rec['v'].reshape(-1, 3), axis=0, return_inverse=True)
    tris = tris.reshape(-1, 3)
    # Closed, consistently oriented: every directed edge appears once and its reverse once.
    e = np.concatenate([tris[:, [0, 1]], tris[:, [1, 2]], tris[:, [2, 0]]])
    fwd = set(map(tuple, e.tolist()))
    assert len(fwd) == len(e) and all((b, a) in fwd for a, b in fwd), ('not a closed oriented mesh', path)
    assert not (tris[:, 0] == tris[:, 1]).any() and not (tris[:, 1] == tris[:, 2]).any() and not (tris[:, 0] == tris[:, 2]).any()
    return verts.astype(float), tris


def place(verts, rot_deg):
    """Rotate about Z, then put the bbox centre at XY 0 and the bottom at Z 0 (object frame)."""
    a = np.radians(rot_deg); c, s = round(np.cos(a), 12), round(np.sin(a), 12)
    v = verts @ np.array([[c, s, 0], [-s, c, 0], [0, 0, 1.]])
    lo, hi = v.min(0), v.max(0)
    return v - np.array([(lo[0] + hi[0]) / 2, (lo[1] + hi[1]) / 2, lo[2]])


def num(x):
    s = ('%.6f' % x).rstrip('0').rstrip('.')
    return '0' if s in ('-0', '') else s


def model_xml(objects, title):
    out = ['<?xml version="1.0" encoding="UTF-8"?>\n',
           '<model unit="millimeter" xml:lang="en-US" xmlns="http://schemas.microsoft.com/3dmanufacturing/core/2015/02"'
           ' xmlns:BambuStudio="http://schemas.bambulab.com/package/2021"'
           ' xmlns:p="http://schemas.microsoft.com/3dmanufacturing/production/2015/06" requiredextensions="p">\n']
    date = datetime.now(timezone.utc).strftime('%Y-%m-%d')
    for k, v in [('Application', APP), ('BambuStudio:3mfVersion', '1'), ('CreationDate', date), ('ModificationDate', date),
                 ('Title', title), ('Description', 'Phased-array chassis ' + P['revision'] + ': one print plate. Uses the selected printer/filament/process presets.')]:
        out.append(' <metadata name=%s>%s</metadata>\n' % (quoteattr(k), escape(v)))
    out.append(' <resources>\n')
    for o in objects:   # mesh objects first, as Bambu Studio writes them
        out.append('  <object id="%d" p:UUID="%08x-81cb-4c03-9d28-80fed5dfa1dc" type="model">\n   <mesh>\n    <vertices>\n' % (o['mesh_id'], o['backup'] << 16))
        out.extend('     <vertex x="%s" y="%s" z="%s"/>\n' % (num(x), num(y), num(z)) for x, y, z in o['verts'])
        out.append('    </vertices>\n    <triangles>\n')
        out.extend('     <triangle v1="%d" v2="%d" v3="%d"/>\n' % tuple(t) for t in o['tris'].tolist())
        out.append('    </triangles>\n   </mesh>\n  </object>\n')
    for o in objects:
        out.append('  <object id="%d" p:UUID="%08x-61cb-4c03-9d28-80fed5dfa1dc" type="model">\n   <components>\n'
                   '    <component objectid="%d" p:UUID="%08x-b206-40ff-9872-83e8017abed1" transform="1 0 0 0 1 0 0 0 1 0 0 0"/>\n'
                   '   </components>\n  </object>\n' % (o['object_id'], o['backup'], o['mesh_id'], o['backup'] << 16))
    out.append(' </resources>\n <build p:UUID="2c7c17d8-22b5-4d84-8835-1976022ea369">\n')
    for o in objects:
        out.append('  <item objectid="%d" p:UUID="%08x-b1ec-4553-aec9-835e5b724bb4" transform="1 0 0 0 1 0 0 0 1 %s %s 0" printable="1"/>\n'
                   % (o['object_id'], o['object_id'], num(o['x']), num(o['y'])))
    out.append(' </build>\n</model>\n')
    return ''.join(out)


def settings_xml(objects, plate_name):
    out = ['<?xml version="1.0" encoding="UTF-8"?>\n<config>\n']
    for o in objects:
        out.append('  <object id="%d">\n    <metadata key="name" value=%s/>\n    <metadata key="extruder" value="1"/>\n' % (o['object_id'], quoteattr(o['name'])))
        out.extend('    <metadata key=%s value=%s/>\n' % (quoteattr(k), quoteattr(v)) for k, v in o['settings'].items())
        out.append('    <metadata face_count="%d"/>\n' % len(o['tris']))
        out.append('    <part id="%d" subtype="normal_part">\n      <metadata key="name" value=%s/>\n'
                   '      <metadata key="matrix" value="1 0 0 0 0 1 0 0 0 0 1 0 0 0 0 1"/>\n'
                   '      <mesh_stat face_count="%d" edges_fixed="0" degenerate_facets="0" facets_removed="0" facets_reversed="0" backwards_edges="0"/>\n'
                   '    </part>\n  </object>\n' % (o['mesh_id'], quoteattr(o['name']), len(o['tris'])))
    out.append('  <plate>\n    <metadata key="plater_id" value="1"/>\n    <metadata key="plater_name" value=%s/>\n'
               '    <metadata key="locked" value="false"/>\n' % quoteattr(plate_name))
    for o in objects:
        out.append('    <model_instance>\n      <metadata key="object_id" value="%d"/>\n      <metadata key="instance_id" value="0"/>\n'
                   '      <metadata key="identify_id" value="%d"/>\n    </model_instance>\n' % (o['object_id'], 100 + o['object_id']))
    out.append('  </plate>\n  <assemble>\n  </assemble>\n</config>\n')
    return ''.join(out)


CONTENT_TYPES = ('<?xml version="1.0" encoding="UTF-8"?>\n<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">\n'
                 ' <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>\n'
                 ' <Default Extension="model" ContentType="application/vnd.ms-package.3dmanufacturing-3dmodel+xml"/>\n'
                 ' <Default Extension="png" ContentType="image/png"/>\n <Default Extension="gcode" ContentType="text/x.gcode"/>\n</Types>\n')
RELS = ('<?xml version="1.0" encoding="UTF-8"?>\n<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">\n'
        ' <Relationship Target="/3D/3dmodel.model" Id="rel-1" Type="http://schemas.microsoft.com/3dmanufacturing/2013/01/3dmodel"/>\n</Relationships>\n')


def main():
    DEST.mkdir(exist_ok=True)
    for old in DEST.glob('*.3mf'): old.unlink()
    A = json.loads((OUT / 'validation.json').read_text())
    installed = {n: d['quantity'] for n, d in A['parts'].items() if not d['test_only']}
    counted = {}
    manifest = {'revision': P['revision'], 'layout': LAYOUT, 'bed_mm': [BED, BED], 'application_tag': APP,
                'generator_sha256': sha(Path(__file__)), 'presets_to_select': {
                    'printer': 'Bambu Lab P2S 0.4 nozzle', 'filament': 'Bambu PLA Basic @BBL P2S (or your PLA)',
                    'process': '0.20mm Standard @BBL P2S'},
                'object_overrides': {'frame_parts': FRAME, 'towers': TOWER}, 'plates': []}
    cache = {}
    for idx, (stem, plate_name, parts) in enumerate(PLATES, 1):
        objects = []
        for k, (name, x, y, rot, settings) in enumerate(parts):
            stl = OUT / (name + '.stl')
            if name not in cache: cache[name] = read_stl(stl)
            verts, tris = cache[name]
            v = place(verts, rot)
            label = name if parts.count(parts[k]) == 1 and [p[0] for p in parts].count(name) == 1 else '%s-%d' % (name, [p[0] for p in parts][:k + 1].count(name))
            objects.append({'name': label, 'stl': name, 'verts': v, 'tris': tris, 'x': float(x), 'y': float(y), 'rot': rot,
                            'settings': dict(settings), 'mesh_id': 2 * k + 1, 'object_id': 2 * k + 2, 'backup': k + 1})
            counted[name] = counted.get(name, 0) + 1
        # Bed fit and spacing on bounding boxes of the actual placed meshes.
        boxes = []
        for o in objects:
            lo = o['verts'].min(0) + [o['x'], o['y'], 0]; hi = o['verts'].max(0) + [o['x'], o['y'], 0]
            assert lo[0] >= MARGIN and lo[1] >= MARGIN and hi[0] <= BED - MARGIN and hi[1] <= BED - MARGIN, (stem, o['name'], lo, hi)
            assert abs(lo[2]) < 1e-6 and hi[2] <= 256, (stem, o['name'], lo, hi)
            boxes.append((lo, hi, o['name']))
        for i, (a0, a1, an) in enumerate(boxes):
            for b0, b1, bn in boxes[:i]:
                gap = max(b0[0] - a1[0], a0[0] - b1[0], b0[1] - a1[1], a0[1] - b1[1])
                assert gap >= GAP, (stem, an, bn, gap)
        path = DEST / ('bambu-p2s-%s.3mf' % stem)
        with zipfile.ZipFile(path, 'w', zipfile.ZIP_DEFLATED, compresslevel=6) as z:
            z.writestr('[Content_Types].xml', CONTENT_TYPES)
            z.writestr('_rels/.rels', RELS)
            z.writestr('3D/3dmodel.model', model_xml(objects, 'Chassis ' + P['revision'] + ' - ' + plate_name))
            z.writestr('Metadata/model_settings.config', settings_xml(objects, plate_name))
        manifest['plates'].append({'plate': idx, 'file': path.name, 'name': plate_name, 'sha256': sha(path), 'objects': [
            {'name': o['name'], 'stl': o['stl'] + '.stl', 'stl_sha256': sha(OUT / (o['stl'] + '.stl')), 'rotation_z_deg': o['rot'],
             'bed_center_xy_mm': [o['x'], o['y']], 'settings': o['settings'], 'triangles': len(o['tris'])} for o in objects]})
        print('wrote', path.name, len(objects), 'objects', path.stat().st_size, 'bytes', flush=True)
    assert counted == installed | {'key-receiver-coupon-test-only': 1, 'key-male-coupon-test-only': 1}, (counted, installed)
    (DEST / 'bambu-plates.json').write_text(json.dumps(manifest, indent=2) + '\n')
    print('All', sum(installed.values()), 'installed parts + 2 coupons on', len(PLATES), 'plates')


if __name__ == '__main__':
    main()
