#!/usr/bin/env python3
from pathlib import Path
from sexpr import parse,child,children
b=parse((Path(__file__).resolve().parents[1]/'hardware/cal-source-a1.kicad_pcb').read_text());nets={}
for f in children(b,'footprint'):
 rf=next((v[2] for v in children(f,'property') if v[1]=='Reference'),None)
 for p in children(f,'pad'):
  n=child(p,'net');nets[rf+'.'+p[1]]=n[-1] if n else ''
groups=['U4.4 U5.10 U3.5 U6.5 U2.3 U1.11 Q1.2 C17.1','U4.5 U5.4 U3.3 U6.3 U2.1 U1.1 U1.12 U1.24 U1.39 Q1.1 BT1.2','U4.1 U1.25 TP7.1','U4.2 U3.4 TP6.1','U4.3 U1.27','U3.2 U1.26','U5.1 U5.2 R4.1 R6.1','U5.9 R5.2 R7.1','U5.8 R4.2 R5.1','U5.3 C10.1 R3.2','U5.7 R9.2 R10.1 C12.1','U5.5 U5.6 U6.4','U6.1 U1.28 R1.1','U6.2 U2.2 U1.2 TP10.1','BZ1.1 C11.2 R8.1 TP8.1','BZ1.2 R7.2 R8.2 TP9.1','R6.2 C11.1','U1.9 L2.2 C4.1','U1.10 L1.1','L1.2 L2.1','Q1.3 S1.1','S1.2 BT1.1']
for line in groups:
 pads=line.split();values={nets[p] for p in pads};assert len(values)==1,(pads,values)
print(f'PASS: {len(groups)} independent electrical intent groups across{len(nets)} logical pads')
