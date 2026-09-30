#!/usr/bin/env python3
"""Read-only source-net and version-conversion audit; never edits CAD files."""
import collections
import json
import math
from pathlib import Path
import re
import sys


def parse(path):
    stack = []
    root = None
    for m in re.finditer(r'\s*(\(|\)|"(?:\\.|[^"\\])*"|[^\s()]+)', Path(path).read_text()):
        t = m[1]
        if t == '(':
            n = []
            if stack:
                stack[-1].append(n)
            else:
                root = n
            stack.append(n)
        elif t == ')':
            stack.pop()
        else:
            stack[-1].append(json.loads(t) if t.startswith('"') else t)
    assert not stack
    return root


def children(n, key):
    return [v for v in n if isinstance(v, list) and v and v[0] == key]


def child(n, key):
    return next(iter(children(n, key)), [key])


def value(n, key, default=''):
    a = child(n, key)
    return a[1] if len(a) > 1 else default


def normalized(n, netnames):
    if not isinstance(n, list):
        try:
            return round(float(n), 9)
        except ValueError:
            return n
    if n and n[0] == 'net':
        return ['net', netnames.get(n[1], n[-1])]
    if n and n[0] == 'zone' and children(n, 'keepout'):
        # KiCad 9 explicitly writes the empty net on rule areas. Native files
        # omit it. They describe the same non-electrical keepout geometry.
        n = [x for x in n if not (isinstance(x, list) and x and
             (x == ['net_name', ''] or
              (x[0] == 'net' and netnames.get(x[1], x[-1]) == '')))]
    return [normalized(x, netnames) for x in n
            if not (isinstance(x, list) and x and x[0] in ('uuid', 'tstamp'))]


def snapshot(board):
    names = {n[1]: n[2] for n in children(board, 'net') if len(n) == 3}
    def net(n):
        a = child(n, 'net')
        return names.get(a[1], a[-1]) if len(a) > 1 else ''
    pads, placements, track_lengths, geometry = [], {}, collections.defaultdict(float), []
    for f in children(board, 'footprint'):
        ref = next((p[2] for p in children(f, 'property') if p[1] == 'Reference'), '')
        placements[ref] = child(f, 'at')[1:]
        for p in children(f, 'pad'):
            pads.append((ref, p[1], net(p)))
        keep = ('at', 'layer', 'attr', 'property', 'pad', 'zone', 'fp_line', 'fp_arc', 'fp_poly',
                'fp_circle', 'fp_rect', 'fp_text', 'fp_text_box')
        geometry.append(['footprint', ref, *[normalized(x, names) for x in f
                                          if isinstance(x, list) and x and x[0] in keep]])
    for t in children(board, 'segment'):
        a, b = child(t, 'start'), child(t, 'end')
        track_lengths[net(t)] += math.hypot(float(a[1])-float(b[1]), float(a[2])-float(b[2]))
    for key in ('segment', 'arc', 'via', 'gr_line', 'gr_arc', 'gr_rect', 'gr_circle', 'gr_poly',
                'gr_text', 'gr_text_box', 'zone'):
        for item in children(board, key):
            # Version 9 stores net_name separately; net resolves to its actual name above.
            cleaned = [x for x in item if not (isinstance(x, list) and x and
                       (x[0] in ('net_name', 'tenting', 'covering', 'plugging', 'capping', 'filling')
                        or x == ['filled_areas_thickness', 'no']))]
            geometry.append(normalized(cleaned, names))
    return {'pads': sorted(pads), 'placements': placements,
            'solder_mask_min_width_mm': float(value(child(board,'setup'),'solder_mask_min_width',0)),
            'track_length_sum_mm_by_net': dict(sorted(track_lengths.items())),
            'counts': {key: len(children(board, key)) for key in ('footprint', 'segment', 'arc', 'via', 'zone')},
            'geometry': sorted(json.dumps(g, sort_keys=True) for g in geometry)}


def main():
    source, native = map(parse, sys.argv[1:3])
    expected = {}
    for net in children(child(source, 'nets'), 'net'):
        for node in children(net, 'node'):
            expected[(value(node, 'ref'), value(node, 'pin'))] = value(net, 'name')
    snap = snapshot(native)
    observed = collections.defaultdict(set)
    for ref, pad, net in snap['pads']:
        if pad:
            observed[(ref, pad)].add(net)
    report = {k: v for k, v in snap.items() if k != 'geometry'}
    report['source_pad_net_mismatches'] = [
        {'ref': r, 'pad': p, 'expected': net, 'observed': sorted(observed.get((r,p), set()))}
        for (r,p), net in expected.items() if observed.get((r,p), set()) != {net}]
    source_refs = {value(c, 'ref') for c in children(child(source, 'components'), 'comp')}
    report['missing_source_footprints'] = sorted(source_refs - set(snap['placements']))
    report['extra_footprints'] = sorted(set(snap['placements']) - source_refs)
    board_fps = {next((p[2] for p in children(f,'property') if p[1]=='Reference'),''): f
                 for f in children(native,'footprint')}
    report['source_footprint_id_mismatches'] = []
    report['source_schematic_path_mismatches'] = []
    for c in children(child(source,'components'),'comp'):
        ref=value(c,'ref')
        if ref not in board_fps:
            continue
        f=board_fps[ref]
        expected_id=value(c,'footprint')
        if f[1]!=expected_id:
            report['source_footprint_id_mismatches'].append({'ref':ref,'expected':expected_id,'observed':f[1]})
        expected_path=value(child(c,'sheetpath'),'tstamps').rstrip('/')+'/'+value(c,'tstamps')
        if value(f,'path')!=expected_path:
            report['source_schematic_path_mismatches'].append({'ref':ref,'expected':expected_path,'observed':value(f,'path')})
    if len(sys.argv) > 3:
        compat = snapshot(parse(sys.argv[3]))
        report['conversion_pad_map_equal'] = snap['pads'] == compat['pads']
        report['conversion_counts_equal'] = snap['counts'] == compat['counts']
        report['conversion_placements_equal'] = snap['placements'] == compat['placements']
        report['conversion_geometry_equal'] = snap['geometry'] == compat['geometry']
        report['conversion_mask_web_setting_equal'] = snap['solder_mask_min_width_mm'] == compat['solder_mask_min_width_mm']
        if not report['conversion_geometry_equal']:
            a, b = collections.Counter(snap['geometry']), collections.Counter(compat['geometry'])
            report['conversion_geometry_only_native'] = [x[:500] for x in list((a-b).elements())[:5]]
            report['conversion_geometry_only_compat'] = [x[:500] for x in list((b-a).elements())[:5]]
    print(json.dumps(report, indent=2))


if __name__ == '__main__':
    main()
