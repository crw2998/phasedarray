"""Write one Bambu Studio project (.3mf) per print plate from the verified STLs.

Each file holds one plate's parts, already laid out on a 256 x 256 mm bed
(Bambu Lab P2S, also P1S/X1C/A1), with object names and per-object
wall/infill overrides. No printer/filament/process preset is embedded: the
project uses whatever presets are selected in Bambu Studio when it is
opened (choose Bambu Lab P2S 0.4 nozzle, Generic PETG, 0.20mm Standard, Textured PEI).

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
import frame_layout as FL

DEST = OUT / 'bambu-studio'
BED = 256.0          # mm, P2S printable area 0..256 in X and Y
MARGIN = 8.0         # keep parts this far inside the bed edge
GAP = 5.0            # minimum gap between part footprints (bounding boxes)
APP = 'BambuStudio-02.00.00.00'   # older than current releases: no "newer version" prompt

# Print settings layered on the user's process preset (P2S default: 2 walls, 15% grid).
# Frame members are deep closed sections: 3 walls, 15%. Towers set the mic
# positions and hold the M2 thread-forming screws: 5 walls, 40%, the settings
# the 1.9 mm pilot coupon was qualified with (2026-11-30). In the one-piece
# frame the towers get them through per-tower modifier volumes.
FRAME = {'wall_loops': '3', 'sparse_infill_density': '15%'}
TOWER = {'wall_loops': '5', 'sparse_infill_density': '40%'}

# (file stem, plate name, [(stl stem, centre x, centre y, z rotation deg, settings)])
PLATES = [
    ('plate-1-trial-towers', 'Optional trial: station 1 (tall) and station 3 (low) towers on their frame base', [
        ('station-1-trial-tower-test-only', 105, 128, 0, TOWER),
        ('station-3-trial-tower-test-only', 151, 128, 0, TOWER)]),
    ('plate-2-array-frame-one-piece', 'One-piece frame with all eight towers', [
        ('array-frame-one-piece', 128, 128, 0, FRAME)]),
    ('plate-3-controller-carrier-feet', 'Controller carrier for the real E7 board (new 2026-12-01, four seats) + 3 feet (unchanged from v8; reuse the printed feet)', [
        ('controller-carrier', 93, 128, 0, FRAME),
        ('bench-foot-print-three', 207, 80, 0, FRAME),
        ('bench-foot-print-three', 207, 128, 0, FRAME),
        ('bench-foot-print-three', 207, 176, 0, FRAME)]),
]
# Modifier volumes: each tower's footprint (board-local x, y), bed to top, gets TOWER settings.
TOWER_MODIFIER_LOCAL = ((-2.5, 19.5), (32.0, 37.0))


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


def tower_modifiers(name, verts_centre):
    """Prism meshes over every tower footprint, in the placed object's frame."""
    if name != 'array-frame-one-piece': return []
    import math
    A = json.loads((OUT / 'validation.json').read_text())['parts'][name]
    ox, oy, oz = A['print_offset_mm']; top = A['bounds_mm'][2]
    G = json.loads((OUT.parent / P['geometry_file']).read_text())
    (x0, y0), (x1, y1) = TOWER_MODIFIER_LOCAL; out = []
    for i, q in enumerate(G['positions_mm']):
        b = math.radians(G['module_yaw_deg'][i]); co, si = math.cos(b), math.sin(b)
        pts = [(bx + ox - verts_centre[0], by + oy - verts_centre[1])
               for bx, by in (FL.board_xy(i, x, y) for x, y in ((x0, y0), (x1, y0), (x1, y1), (x0, y1)))]
        area = sum(a[0]*b_[1]-b_[0]*a[1] for a, b_ in zip(pts, pts[1:]+pts[:1]))
        if area < 0: pts = pts[::-1]
        v = np.array([(x, y, 0.) for x, y in pts] + [(x, y, top) for x, y in pts])
        t = [[0, 2, 1], [0, 3, 2], [4, 5, 6], [4, 6, 7]] + [[k, (k+1) % 4, 4+(k+1) % 4] for k in range(4)] + [[k, 4+(k+1) % 4, 4+k] for k in range(4)]
        out.append(('tower-%d-modifier' % (i+1), v, np.array(t)))
    return out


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
        for mid, mname, mv, mt in o.get('modifiers', []):
            out.append('  <object id="%d" p:UUID="%08x-81cb-4c03-9d28-80fed5dfa1dc" type="model">\n   <mesh>\n    <vertices>\n' % (mid, mid << 16))
            out.extend('     <vertex x="%s" y="%s" z="%s"/>\n' % (num(x), num(y), num(z)) for x, y, z in mv)
            out.append('    </vertices>\n    <triangles>\n')
            out.extend('     <triangle v1="%d" v2="%d" v3="%d"/>\n' % tuple(t) for t in mt.tolist())
            out.append('    </triangles>\n   </mesh>\n  </object>\n')
    for o in objects:
        out.append('  <object id="%d" p:UUID="%08x-61cb-4c03-9d28-80fed5dfa1dc" type="model">\n   <components>\n'
                   '    <component objectid="%d" p:UUID="%08x-b206-40ff-9872-83e8017abed1" transform="1 0 0 0 1 0 0 0 1 0 0 0"/>\n'
                   % (o['object_id'], o['backup'], o['mesh_id'], o['backup'] << 16))
        for mid, mname, mv, mt in o.get('modifiers', []):
            out.append('    <component objectid="%d" p:UUID="%08x-b206-40ff-9872-83e8017abed1" transform="1 0 0 0 1 0 0 0 1 0 0 0"/>\n' % (mid, mid << 16))
        out.append('   </components>\n  </object>\n')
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
                   '    </part>\n' % (o['mesh_id'], quoteattr(o['name']), len(o['tris'])))
        for mid, mname, mv, mt in o.get('modifiers', []):
            out.append('    <part id="%d" subtype="modifier_part">\n      <metadata key="name" value=%s/>\n'
                       '      <metadata key="matrix" value="1 0 0 0 0 1 0 0 0 0 1 0 0 0 0 1"/>\n' % (mid, quoteattr(mname)))
            out.extend('      <metadata key=%s value=%s/>\n' % (quoteattr(k), quoteattr(v)) for k, v in TOWER.items())
            out.append('      <mesh_stat face_count="%d" edges_fixed="0" degenerate_facets="0" facets_removed="0" facets_reversed="0" backwards_edges="0"/>\n    </part>\n' % len(mt))
        out.append('  </object>\n')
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
    manifest = {'revision': P['revision'], 'layout': LAYOUT, 'bed_mm': [BED, BED], 'application_tag': APP, 'tower_modifier_local_xy_mm': TOWER_MODIFIER_LOCAL,
                'generator_sha256': sha(Path(__file__)), 'presets_to_select': {
                    'printer': 'Bambu Lab P2S 0.4 nozzle', 'filament': 'Generic PETG @BBL P2S (the PETG on the printer); Textured PEI plate',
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
            assert rot == 0 or name != 'array-frame-one-piece'
            a = verts @ np.eye(3); centre = ((a.min(0)[0] + a.max(0)[0]) / 2, (a.min(0)[1] + a.max(0)[1]) / 2)
            label = name if parts.count(parts[k]) == 1 and [p[0] for p in parts].count(name) == 1 else '%s-%d' % (name, [p[0] for p in parts][:k + 1].count(name))
            objects.append({'name': label, 'stl': name, 'verts': v, 'tris': tris, 'x': float(x), 'y': float(y), 'rot': rot,
                            'settings': dict(settings), 'mesh_id': 2 * k + 1, 'object_id': 2 * k + 2, 'backup': k + 1,
                            'modifiers': [(101 + 2 * m + 20 * k, mn, mv, mt) for m, (mn, mv, mt) in enumerate(tower_modifiers(name, centre))]})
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
             'bed_center_xy_mm': [o['x'], o['y']], 'settings': o['settings'], 'triangles': len(o['tris']),
             'modifiers': [{'name': mn, 'settings': TOWER} for _, mn, _, _ in o.get('modifiers', [])]} for o in objects]})
        print('wrote', path.name, len(objects), 'objects', path.stat().st_size, 'bytes', flush=True)
    assert counted == installed | {'station-1-trial-tower-test-only': 1, 'station-3-trial-tower-test-only': 1}, (counted, installed)
    (DEST / 'bambu-plates.json').write_text(json.dumps(manifest, indent=2) + '\n')
    print('All', sum(installed.values()), 'installed parts + 2 trial towers on', len(PLATES), 'plates')


if __name__ == '__main__':
    main()
