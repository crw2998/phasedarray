#!/usr/bin/env python3
"""Require all child sheets and every net membership to agree with native KiCad9."""
import json
from pathlib import Path
from sexpr import parse,child,children
ROOT=Path(__file__).resolve().parents[1]
def load(p):
    d=parse(p.read_text());c=children(child(d,'components'),'comp');partitions=[]
    for n in children(child(d,'nets'),'net'):
        partitions.append(tuple(sorted((str(child(k,'ref')[1]),str(child(k,'pin')[1])) for k in children(n,'node'))))
    return len(c),sum(map(len,partitions)),sorted(partitions)
a=load(ROOT/'hardware/cal-source-a4.net');b=load(ROOT/'review/native9/native.net')
assert a[:2]==(95,274),('Source sheet size',a[:2])
assert b[:2]==(95,274),('Native sheet size',b[:2])
assert a[2]==b[2],'Native/rs complete net memberships differ'
r=dict(passed=True,components=95,nodes=274,net_partitions=len(a[2]),partitions_equal=True)
(ROOT/'review/native-netcheck.json').write_text(json.dumps(r,indent=2)+'\n');print(json.dumps(r,indent=2))
