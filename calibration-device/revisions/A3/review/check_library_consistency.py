#!/usr/bin/env python3
"""Verify the warning cleanup, including native negative controls. Use system Python."""
import argparse
import collections
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

import pcbnew

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'generator'))
from sexpr import A, child, children, dump, parse
from sync_symbol_libraries import synchronize


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def violations(report):
    return report.get('violations', []) + [v for sheet in report.get('sheets', []) for v in sheet['violations']]


def partitions(path):
    doc = parse(path.read_text())
    return sorted(tuple(sorted((str(child(node, 'ref')[1]), str(child(node, 'pin')[1]))
                              for node in children(net, 'node')))
                  for net in children(child(doc, 'nets'), 'net'))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--fresh-dir', type=Path, required=True)
    args = parser.parse_args()
    synchronize(ROOT / 'hardware', check=True)
    reports = ['erc-rs.json', 'pcb-drc.json', 'native9/erc.json', 'native9/pcb-drc.json']
    for name in reports:
        report = json.loads((ROOT / 'review' / name).read_text())
        assert not violations(report), name
        assert not report.get('unconnected_items', []), name
        assert report.get('errors', 0) == report.get('warnings', 0) == report.get('unconnected', 0) == 0, name

    # These exact bytes include the project rule severities and exclusions.
    # A library-only cleanup must not touch the reviewed design or production files.
    baseline = '4bc4232'
    checkout = Path(subprocess.check_output(['git', 'rev-parse', '--show-toplevel'], cwd=ROOT, text=True).strip())
    preserved = sorted((ROOT / 'hardware').glob('*.kicad_sch'))
    preserved += [ROOT / 'hardware' / ('cal-source-a3' + suffix)
                  for suffix in ['.kicad_pcb', '.kicad_pro', '.net']]
    preserved += [ROOT / 'exports/bom.csv']
    preserved += sorted(p for p in (ROOT / 'manufacturing').rglob('*') if p.is_file())
    preserved += [ROOT.parent.parent / 'enclosure-A3/calibration-source-A3-enclosure-print-package.zip']
    immutable = {}
    for path in preserved:
        name = path.relative_to(checkout).as_posix()
        before = subprocess.check_output(['git', 'show', f'{baseline}:{name}'], cwd=checkout)
        assert before == path.read_bytes(), ('Reviewed design changed', name)
        immutable[name] = sha(path)

    board = pcbnew.LoadBoard(str(ROOT / 'review/native9/cal-source-a3.kicad_pcb'))
    table = parse((ROOT / 'hardware/fp-lib-table').read_text())
    libraries = {str(child(row, 'name')[1]): str(child(row, 'uri')[1]).replace('${KIPRJMOD}', str(ROOT / 'hardware'))
                 for row in children(table, 'lib')}
    checked = []
    negative_pads = []
    for footprint in board.GetFootprints():
        identifier = footprint.GetFPID()
        library = pcbnew.FootprintLoad(libraries[str(identifier.GetLibNickname())], str(identifier.GetLibItemName()))
        assert library is not None
        assert not footprint.FootprintNeedsUpdate(library), footprint.GetReference()
        checked.append(footprint.GetReference())
        if footprint.GetReference() in ['J1', 'U1']:
            drift = library.Duplicate()
            pad = next(iter(drift.Pads()))
            size = pad.GetSize()
            pad.SetSize(pcbnew.VECTOR2I(size.x + 10000, size.y))
            assert footprint.FootprintNeedsUpdate(drift), 'Native comparison must catch actual pad drift'
            negative_pads.append(footprint.GetReference())
    assert len(checked) == 90

    # Show that native ERC is really checking the local library, without editing
    # the source sheets or accepting any excluded warning.
    with tempfile.TemporaryDirectory(prefix='a3-library-negative-', dir='/root/workspace') as temporary:
        scratch = Path(temporary)
        native = ROOT / 'review/native9'
        for path in native.iterdir():
            if path.suffix in ['.kicad_sch', '.kicad_sym', '.kicad_pro'] or path.name in ['sym-lib-table', 'fp-lib-table']:
                shutil.copyfile(path, scratch / path.name)
        shutil.copytree(native / 'symbols', scratch / 'symbols')
        (scratch / 'CalSource.pretty').symlink_to(native / 'CalSource.pretty')
        path = scratch / 'symbols/Device.kicad_sym'
        library = parse(path.read_text())
        resistor = next(s for s in children(library, 'symbol') if s[1] == 'R')
        pin = next(p for unit in children(resistor, 'symbol') for p in children(unit, 'pin'))
        child(pin, 'length')[1] = A(str(float(child(pin, 'length')[1]) + 0.01))
        path.write_text(dump(library) + '\n')
        output = scratch / 'negative-erc.json'
        result = subprocess.run(['kicad-cli', 'sch', 'erc', '--format', 'json', '--severity-all',
                                 '--exit-code-violations', '-o', str(output), str(scratch / 'cal-source-a3.kicad_sch')],
                                capture_output=True, text=True)
        assert result.returncode == 5, (result.returncode, result.stdout, result.stderr)
        negative = violations(json.loads(output.read_text()))
        negative_types = collections.Counter(v['type'] for v in negative)
        assert negative_types and set(negative_types) == {'lib_symbol_mismatch'}, negative_types

    fresh = args.fresh_dir
    synchronize(fresh, check=True)
    source_parts = partitions(ROOT / 'hardware/cal-source-a3.net')
    assert partitions(fresh / 'cal-source-a3.net') == source_parts
    assert len(source_parts) == 63 and sum(map(len, source_parts)) == 264
    for name in ['erc-rs.json', 'native-erc.json']:
        assert not violations(json.loads((fresh / name).read_text())), name

    report = dict(passed=True, baseline_commit=baseline, source_board_sha256=sha(ROOT / 'hardware/cal-source-a3.kicad_pcb'),
                  schematic_definitions=22, local_symbol_libraries=6, native_footprints_checked=len(checked),
                  accepted_library_warnings=0, report_counts_zero=reports,
                  immutable_design_files=immutable, project_rules_and_exclusions_unchanged=True,
                  native_negative_controls=dict(pad_drift_detected=sorted(negative_pads),
                                                symbol_drift_detected=dict(negative_types)),
                  fresh_generation=dict(nodes=264, partitions=63, memberships_equal=True,
                                        native_erc_violations=0, rust_erc_violations=0))
    (ROOT / 'review/library-consistency.json').write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps({k: v for k, v in report.items() if k != 'immutable_design_files'}, indent=2))


if __name__ == '__main__':
    main()
