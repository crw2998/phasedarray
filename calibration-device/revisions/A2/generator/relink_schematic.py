#!/usr/bin/env python3
"""Link existing footprints to the current schematic; never replace copper.

Run without --write first. The current A2 hierarchy uses each sheet once;
reference uniqueness and footprint library IDs are checked before any write.
"""
import argparse
import copy
import hashlib
import json
from pathlib import Path
from sexpr import A, parse, dump, child, children


def prop(node, name):
    p = next((x for x in children(node, 'property') if x[1] == name), None)
    return p[2] if p is not None else ''


def associations(root_file):
    root = parse(root_file.read_text())
    result = {}

    def walk(file, doc, path, sheetname, ancestors):
        assert file not in ancestors, 'Recursive sheet reference'
        for sym in children(doc, 'symbol'):
            ref = prop(sym, 'Reference')
            if not ref or ref.startswith('#'):
                continue
            fp = prop(sym, 'Footprint')
            if not fp:
                continue
            sym_uuid = child(sym, 'uuid')[1]
            instances = []
            for project in children(child(sym, 'instances') or [], 'project'):
                for instance in children(project, 'path'):
                    if str(instance[1]).rstrip('/') == path:
                        iref = child(instance, 'reference')
                        if iref:
                            instances.append(str(iref[1]))
            if instances:
                assert set(instances) == {ref}, (ref, instances)
            info = dict(path=path + '/' + str(sym_uuid), sheetname=sheetname,
                        sheetfile=file.name, footprint=str(fp))
            if ref in result:
                assert result[ref] == info, ('Ambiguous multi-unit reference', ref)
            result[ref] = info
        for sheet in children(doc, 'sheet'):
            target = (file.parent / str(prop(sheet, 'Sheetfile'))).resolve()
            sub = parse(target.read_text())
            walk(target, sub, path + '/' + str(child(sheet, 'uuid')[1]),
                 str(prop(sheet, 'Sheetname')), ancestors + [file])

    walk(root_file.resolve(), root, '/' + str(child(root, 'uuid')[1]), '', [])
    return result


def without_links(board):
    b = copy.deepcopy(board)
    for f in children(b, 'footprint'):
        f[:] = [x for x in f if not (isinstance(x, list) and x and
                                    x[0] in {'path', 'sheetname', 'sheetfile'})]
    return b


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--schematic', required=True, type=Path)
    p.add_argument('--board', required=True, type=Path)
    p.add_argument('--write', action='store_true')
    p.add_argument('--report', type=Path)
    args = p.parse_args()
    links = associations(args.schematic)
    original = args.board.read_bytes()
    board = parse(original.decode())
    before = without_links(board)
    refs = set()
    for fp in children(board, 'footprint'):
        ref = str(prop(fp, 'Reference'))
        assert ref not in refs, ('Duplicate board reference', ref)
        refs.add(ref)
        assert ref in links, ('No schematic symbol for footprint', ref)
        info = links[ref]
        assert str(fp[1]) == info['footprint'], ('Footprint mismatch', ref, fp[1], info)
        for key in ('path', 'sheetname', 'sheetfile'):
            node = child(fp, key)
            if node is None:
                fp.append([A(key), info[key]])
            else:
                node[:] = [A(key), info[key]]
    assert refs == set(links), ('Schematic/board reference difference', refs ^ set(links))
    assert before == without_links(board), 'Changed non-link board data'
    if args.write:
        assert args.board.read_bytes() == original, 'Board changed while helper ran'
        tmp = args.board.with_suffix(args.board.suffix + '.relink-tmp')
        tmp.write_text(dump(board) + '\n')
        tmp.replace(args.board)
    report = dict(written=args.write, linked_footprints=len(refs),
                  source_board_sha256=hashlib.sha256(original).hexdigest(),
                  non_link_data_unchanged=True, associations=links)
    if args.report:
        args.report.write_text(json.dumps(report, indent=2) + '\n')
    print(('WROTE' if args.write else 'DRY RUN') + ': checked ' + str(len(refs)) +
          ' schematic links; non-link board data unchanged')


if __name__ == '__main__':
    main()
