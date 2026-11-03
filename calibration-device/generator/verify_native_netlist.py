#!/usr/bin/env python3
"""Compare complete native/rs net partitions, with nonempty size gates."""
import json
from pathlib import Path
from sexpr import parse, child, children

root = Path(__file__).resolve().parents[1]


def load(path):
    doc = parse(path.read_text())
    components = children(child(doc, 'components'), 'comp')
    partitions = []
    for net in children(child(doc, 'nets'), 'net'):
        nodes = frozenset(
            (str(child(node, 'ref')[1]), str(child(node, 'pin')[1]))
            for node in children(net, 'node')
        )
        partitions.append(tuple(sorted(nodes)))
    return len(components), sum(map(len, partitions)), sorted(partitions)


source = load(root / 'hardware/cal-source-a1.net')
native = load(root / 'review/native9/native.net')
assert source[:2] == (50, 150), ('Unexpected source size', source[:2])
assert native[:2] == (50, 150), ('Unexpected native size', native[:2])
assert source[2] == native[2], 'Native/source net memberships differ'
report = dict(ok=True, native_components=native[0], source_components=source[0],
              native_nodes=native[1], source_nodes=source[1],
              net_partitions=len(source[2]), partitions_equal=True)
(root / 'review/native-netcheck.json').write_text(json.dumps(report, indent=2) + '\n')
print(json.dumps(report, indent=2))
