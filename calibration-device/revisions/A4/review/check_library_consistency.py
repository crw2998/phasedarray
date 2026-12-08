#!/usr/bin/env python3
"""Verify A4 library consistency and native negative controls after the inventory/style ECO. Use system Python."""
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

    # A3 remains a historical checked revision; A4 is intentionally a real ECO.
    baseline = 'cb585b7'
    checkout = Path(subprocess.check_output(['git', 'rev-parse', '--show-toplevel'], cwd=ROOT, text=True).strip())
    prior_paths = ['calibration-device/revisions/A3', 'calibration-device/enclosure-A3']
    subprocess.run(['git', 'diff', '--quiet', baseline, '--', *prior_paths], cwd=checkout, check=True)
    netlist = parse((ROOT / 'hardware/cal-source-a4.net').read_text())
    expected_refs = {str(child(c, 'ref')[1]) for c in children(child(netlist, 'components'), 'comp')}
    assert len(expected_refs) == 95, 'Review the complete A4 ECO footprint inventory'
    source_sha256 = {}
    for path in sorted((ROOT / 'hardware').rglob('*')):
        if not any(x == '__pycache__' or x == '.history' or x.endswith('.history') for x in path.relative_to(ROOT).parts) and path.is_file() and path.suffix in ['.kicad_sch', '.kicad_pcb', '.kicad_pro', '.kicad_sym', '.kicad_mod', '.net']:
            source_sha256[path.relative_to(ROOT).as_posix()] = sha(path)
    for name in ['sym-lib-table', 'fp-lib-table']:
        path = ROOT / 'hardware' / name
        source_sha256[path.relative_to(ROOT).as_posix()] = sha(path)
    prior_rules = json.loads((ROOT.parent / 'A3/hardware/cal-source-a3.kicad_pro').read_text())
    current_rules = json.loads((ROOT / 'hardware/cal-source-a4.kicad_pro').read_text())
    # One documented CC1 class selects a smaller manufacturable through via.
    # It changes neither the global DRC minima nor any severity/exclusion.
    fine = [c for c in current_rules['net_settings']['classes'] if c['name'] == 'FineSignal']
    assert len(fine) == 1
    expected_fine = dict(clearance=.15, name='FineSignal', pcb_color='rgba(0, 0, 0, 0.000)',
                         priority=0, schematic_color='rgba(0, 0, 0, 0.000)', track_width=.15,
                         tuning_profile='', via_diameter=.46, via_drill=.20)
    assert fine[0] == expected_fine, 'Unexpected fine-signal rule change'
    import copy
    normalized_rules = copy.deepcopy(current_rules)
    normalized_rules['net_settings']['classes'].remove(fine[0])
    assignments = normalized_rules['net_settings']['netclass_assignments']
    assert assignments.pop('/USB-C input and data/CC1') == ['FineSignal']
    assert normalized_rules == prior_rules, 'No other rule, class, exclusion or setting change is approved'
    approved_class = dict(net='/USB-C input and data/CC1', clearance_mm=.15, width_mm=.15,
                          via_mm=.46, drill_mm=.20, annulus_mm=.13,
                          reason='Compact through-via escape within unchanged fabrication/DRC minima')

    board = pcbnew.LoadBoard(str(ROOT / 'review/native9/cal-source-a4.kicad_pcb'))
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
    assert set(checked) == expected_refs

    # Show that native ERC is really checking the local library, without editing
    # the source sheets or accepting any excluded warning.
    with tempfile.TemporaryDirectory(prefix='a4-library-negative-', dir='/root/workspace') as temporary:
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
                                 '--exit-code-violations', '-o', str(output), str(scratch / 'cal-source-a4.kicad_sch')],
                                capture_output=True, text=True)
        assert result.returncode == 5, (result.returncode, result.stdout, result.stderr)
        negative = violations(json.loads(output.read_text()))
        negative_types = collections.Counter(v['type'] for v in negative)
        assert negative_types and set(negative_types) == {'lib_symbol_mismatch'}, negative_types

    fresh_root = args.fresh_dir
    fresh = fresh_root / 'hardware' if (fresh_root / 'hardware').is_dir() else fresh_root
    fresh_reports = fresh_root / 'review' if (fresh_root / 'review').is_dir() else fresh_root
    synchronize(fresh, check=True)
    source_parts = partitions(ROOT / 'hardware/cal-source-a4.net')
    assert partitions(fresh / 'cal-source-a4.net') == source_parts
    assert len(source_parts) == 66 and sum(map(len, source_parts)) == 274
    for name in ['erc-rs.json', 'native9/erc.json']:
        path = fresh_reports / name
        if name == 'native9/erc.json' and not path.exists():
            path = fresh_reports / 'native-erc.json'
        assert not violations(json.loads(path.read_text())), name

    report = dict(passed=True, baseline_commit=baseline, source_board_sha256=sha(ROOT / 'hardware/cal-source-a4.kicad_pcb'),
                  schematic_definitions=23, local_symbol_libraries=6, native_footprints_checked=len(checked),
                  accepted_library_warnings=0, report_counts_zero=reports,
                  source_sha256=source_sha256, prior_A3_tracked_files_unchanged=True, global_rules_and_exclusions_unchanged=True, approved_CC1_class=approved_class,
                  native_negative_controls=dict(pad_drift_detected=sorted(negative_pads),
                                                symbol_drift_detected=dict(negative_types)),
                  fresh_generation=dict(nodes=274, partitions=66, memberships_equal=True,
                                        native_erc_violations=0, rust_erc_violations=0))
    (ROOT / 'review/library-consistency.json').write_text(json.dumps(report, indent=2) + '\n')
    print(json.dumps({k: v for k, v in report.items() if k != 'source_sha256'}, indent=2))


if __name__ == '__main__':
    main()
