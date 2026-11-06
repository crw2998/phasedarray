#!/usr/bin/env python3
"""Keep the reviewed generated symbols in portable project-local libraries.

The builder changes presentation when it resolves stock symbols. Those resolved
definitions belong in the project's libraries too. This preserves the schematic
instances, UUIDs, pins and wiring and keeps native library checking enabled.
"""
import argparse
import copy
from pathlib import Path

from sexpr import A, child, children, dump, parse


def synchronize(root, check=False):
    definitions = {}
    instances = 0
    for path in sorted(root.glob('*.kicad_sch')):
        doc = parse(path.read_text())
        for symbol in children(child(doc, 'lib_symbols') or [], 'symbol'):
            identifier = str(symbol[1])
            assert ':' in identifier, identifier
            if identifier in definitions:
                assert definitions[identifier] == symbol, (identifier, 'conflicting sheet caches')
            definitions[identifier] = symbol
        for instance in children(doc, 'symbol'):
            assert child(instance, 'lib_id') is not None
            instances += 1
    assert definitions and instances, 'Refuse to create libraries from an empty schematic'
    libraries = {}
    for identifier, source in sorted(definitions.items()):
        nickname, name = identifier.split(':', 1)
        symbol = copy.deepcopy(source)
        symbol[1] = name
        libraries.setdefault(nickname, []).append(symbol)
    table = [A('sym_lib_table'), [A('version'), A('7')]]
    for nickname, symbols in sorted(libraries.items()):
        relative = Path('CalSource.kicad_sym') if nickname == 'CalSource' else Path('symbols') / (nickname + '.kicad_sym')
        path = root / relative
        library = [A('kicad_symbol_lib'), [A('version'), A('20241209')],
                   [A('generator'), 'cal-source-a3'], *symbols]
        if check:
            actual = parse(path.read_text())
            assert children(actual, 'symbol') == symbols, ('Library differs from sheet cache', path)
        else:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text('(' + dump(library[0]) + '\n' + '\n'.join('  ' + dump(v) for v in library[1:]) + '\n)\n')
        table.append([A('lib'), [A('name'), nickname], [A('type'), 'KiCad'],
                      [A('uri'), '${KIPRJMOD}/' + relative.as_posix()], [A('options'), ''],
                      [A('descr'), 'Reviewed A3 generated symbol definitions']])
    table_path = root / 'sym-lib-table'
    if check:
        assert parse(table_path.read_text()) == table, 'Project must resolve these local libraries'
    else:
        table_path.write_text('(' + dump(table[0]) + '\n' + '\n'.join('  ' + dump(v) for v in table[1:]) + '\n)\n')
    print(f'{"Checked" if check else "Synchronized"} {len(definitions)} definitions in {len(libraries)} project libraries; {instances} instances untouched')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('directory', type=Path)
    parser.add_argument('--check', action='store_true')
    args = parser.parse_args()
    synchronize(args.directory, args.check)
