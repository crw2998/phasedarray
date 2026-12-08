#!/usr/bin/env python3
"""Readable IC/probe identifiers and a small reverse-side functional legend."""
import subprocess,sys
from pathlib import Path
from sexpr import parse,dump,child,children,A
root=Path(__file__).resolve().parents[1];p=root/'hardware/cal-source-a1.kicad_pcb';exe='/root/workspace/kicad-rs-target/debug/pcbr'
subprocess.run([exe,'text','--board',str(p),'--ref','*','--field','both','--offset','0,0','--hide','--json'],stdout=subprocess.DEVNULL,check=True)
# Set normal production text sizes, without changing electrical fields.
b=parse(p.read_text()); b[:]=[v for v in b if not (isinstance(v,list) and v and v[0]=='gr_text')]
for f in children(b,'footprint'):
 for pr in children(f,'property'):
  e=child(pr,'effects')
  if e and child(e,'font'):
   font=child(e,'font');size=child(font,'size');size[1:]=[A('0.8'),A('0.8')];th=child(font,'thickness')
   if th:th[1]=A('0.15')
# Add functional legend on the reverse above the battery contact.
for txt,x,y,sz in [('CAL A1',16.5,7,1.1),('CR2032 ONLY / ENIG',20,10,.8),('TP1 VDD  TP2 GND',24,12,.8),('3 CLK  4 DIO  5 RST',24,14,.8),('6 SCK  7 LRCK  10 PG',24,16,.8),('8 PZ+  9 PZ-',24,17.5,.8)]:
 b.append([A('gr_text'),txt,[A('at'),A(str(x)),A(str(y)),A('0')],[A('layer'),'B.SilkS'],[A('effects'),[A('font'),[A('size'),A(str(sz)),A(str(sz))],[A('thickness'),A('0.15')]],[A('justify'),A('mirror')]]])
p.write_text(dump(b)+'\n')
positions={'U1':(5.5,5.7),'U2':(9,12),'U3':(23.7,10.3),'U4':(23.7,17.5),'U5':(28.3,27.2),'U6':(1.3,19),'BT1':(14,17),'BZ1':(14,24),'S1':(6.6,34),'TP1':(29.5,6.5),'TP2':(29.5,8.7),'TP3':(20.7,8),'TP4':(20.7,13.6),'TP5':(21,4.5),'TP6':(29.5,13),'TP7':(30,18.5),'TP8':(17,17.9),'TP9':(20.5,17.7),'TP10':(2.2,8.6)}
for ref,(x,y)in positions.items():subprocess.run([exe,'text','--board',str(p),'--ref',ref,'--at',f'{x},{y}','--rot','0','--show','--json'],stdout=subprocess.DEVNULL,check=True)
