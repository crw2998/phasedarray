#!/usr/bin/env python3
"""Make a disposable schematic-only KiCad 9 copy; never edits the routed PCB."""
import shutil,argparse
from pathlib import Path
from sexpr import A, parse, dump, child
ROOT=Path(__file__).resolve().parents[1]
args=argparse.ArgumentParser(description=__doc__)
args.add_argument('--hardware',type=Path,default=ROOT/'hardware')
args.add_argument('--output',type=Path,default=ROOT/'review/native9')
args=args.parse_args();HARDWARE=args.hardware
OUT=args.output; OUT.mkdir(parents=True,exist_ok=True)
DROP={'in_pos_files','duplicate_pin_numbers_are_jumpers','show_name','do_not_autoplace','net_chain'}
def convert(node):
    if not isinstance(node,list): return
    node[:]=[x for x in node if not(isinstance(x,list) and x and x[0] in DROP)]
    if node and node[0]=='body_style': node[0]=A('convert')
    if node and node[0]=='power' and len(node)>1: node[:]=[A('power')]
    if node and node[0]=='property':
        hide=child(node,'hide')
        if hide:
            node.remove(hide); effects=child(node,'effects')
            if effects is None: effects=[A('effects')];node.append(effects)
            effects.append(hide)
    for x in node: convert(x)
for f in HARDWARE.iterdir():
    if f.suffix in {'.kicad_sch','.kicad_sym'}:
        d=parse(f.read_text()); child(d,'version')[1]=A('20250114' if f.suffix=='.kicad_sch' else '20241209');convert(d);(OUT/f.name).write_text(dump(d)+'\n')
    elif f.name in {'sym-lib-table','fp-lib-table'} or f.suffix=='.kicad_pro':shutil.copyfile(f,OUT/f.name)
fp=HARDWARE/'CalSource.pretty'
if fp.exists():shutil.copytree(fp,OUT/fp.name,dirs_exist_ok=True)
for f in (HARDWARE/'symbols').glob('*.kicad_sym'):
    d=parse(f.read_text());child(d,'version')[1]=A('20241209');convert(d)
    target=OUT/'symbols'/f.name;target.parent.mkdir(exist_ok=True)
    target.write_text(dump(d)+'\n')
print(OUT)
