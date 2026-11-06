#!/usr/bin/env python3
"""Independent pin/net assertions from manufacturer pin tables, not ERC settings."""
import json
from pathlib import Path
from sexpr import parse,child,children
ROOT=Path(__file__).resolve().parents[1]
doc=parse((ROOT/'hardware/cal-source-a4.net').read_text())
components={str(child(c,'ref')[1]):c for c in children(child(doc,'components'),'comp')}
by_node={}
for n in children(child(doc,'nets'),'net'):
    nodes=frozenset((str(child(k,'ref')[1]),str(child(k,'pin')[1])) for k in children(n,'node'))
    for k in nodes:
        assert k not in by_node,k;by_node[k]=nodes
checks=[]
def together(name,*nodes):
    points=[tuple(n.split('.')) for n in nodes]
    assert all(p in by_node for p in points),(name,'missing',points)
    assert all(by_node[p]==by_node[points[0]] for p in points),(name,points)
    checks.append(name)
def apart(name,*nodes):
    parts=[by_node[tuple(n.split('.'))] for n in nodes]
    assert len(set(parts))==len(parts),name;checks.append(name)
def val(ref,prefix):
    actual=str(child(components[ref],'value')[1]);assert actual.startswith(prefix),(ref,actual);checks.append(ref+' value '+actual)
# Exact count gates prevent accidentally passing with empty native child sheets.
assert len(components)==95,len(components)
assert len(by_node)==274,len(by_node)
# C3 module pins differ from bare C3 SoC pins.
together('C3 3.3V supply','U1.3','U3.1','C11.1','C12.1','TP4.1')
together('All C3 module grounds and EP49',*[f'U1.{p}' for p in [1,2,11,14,*range(36,54)]],'U2.8','U2.17','U3.7','U4.3','U4.11','U4.15','U4.17','U6.1','TP5.1','J2.2')
assert {p for r,p in by_node if r=='U1'}=={str(p) for p in range(1,54)}
for p in [4,7,9,10,15,17,24,25,28,29,32,33,34,35]: assert len(by_node[('U1',str(p))])==1
together('C3 EN RC and reset button','U1.8','R11.2','C13.1','S2.1','TP10.1')
together('C3 BOOT pullup and button','U1.23','R14.2','S3.1','TP11.1')
together('GPIO2 strap pullup','U1.5','R12.2');together('GPIO8 strap pullup','U1.22','R13.2')
together('Strap and EN pullups to3V3','R11.1','R12.1','R13.1','R14.1','U1.3')
# USB connector doubles D pins and joins all VBUS/ground contacts.
together('USB VBUS and charger input','J1.A4','J1.A9','J1.B4','J1.B9','U2.13','D1.5','R4.1','TP1.1')
together('USB grounded shield/contacts','J1.A1','J1.A12','J1.B1','J1.B12','J1.S1','D1.2','U2.8')
together('USB D+ connector/protection/series','J1.A6','J1.B6','D1.1','R37.1')
together('USB D- connector/protection/series','J1.A7','J1.B7','D1.3','R38.1')
together('USB D+ toGPIO19','R37.2','U1.27','TP30.1');together('USB D- toGPIO18','R38.2','U1.26','TP31.1')
apart('USB differential signals distinct','U1.26','U1.27','U1.3','U2.8')
for cc,top,bottom,lower,cap,gpio,pin,es in [('R31','R33','R35','R39','C31','12','A5','4'),('R32','R34','R36','R40','C32','13','B5','6')]:
    val(cc,'5k1');together('Independent CC pull-down '+cc,f'{cc}.1',f'{top}.1',f'J1.{pin}',f'D1.{es}')
    together('CC ADC divider '+cc,f'{top}.2',f'{bottom}.1',f'{cap}.1',f'U1.{gpio}')
    together('CC 200k lower-leg midpoint '+cc,f'{bottom}.2',f'{lower}.1');val(bottom,'100k');val(lower,'100k')
    together('CC lower legs grounded '+cc,f'{cc}.2',f'{lower}.2',f'{cap}.2','U2.8')
apart('CC channels remain distinct','J1.A5','J1.B5')
# Charger exact T voltage-TS variant, charge termination and timers enabled.
val('U2','BQ24072T');val('R1','2k94');val('R2','2k2')
together('Protected battery + pin1','J2.1','U2.2','U2.3','C2.1','R17.1','TP2.1')
together('PowerPath SYS feeds amp/regulator/UVLO','U2.10','U2.11','U3.4','U3.6','U4.7','U4.8','U6.3','R23.2','C3.1','C4.1','C21.1','TP3.1')
apart('Battery SYS and regulated rail distinct','J2.1','U2.10','U1.3')
together('Charge enable/termination/EN2 low','U2.4','U2.5','U2.15','U2.8','R1.2','R2.2')
together('Charge resistor','U2.16','R1.1');together('Input resistor','U2.12','R2.1')
assert len(by_node[('U2','14')])==1, 'TMR must be explicitly unconnected, not grounded'
together('Safe default input selection','U2.6','U1.18','R15.1')
together('USB current selection pull-down','R15.2','U2.8')
together('Power-good readback','U2.7','U1.30','R3.2','TP13.1')
together('Charge status LED cathode','U2.9','D2.1','TP7.1')
val('R4','49k9');val('R5','100k');val('R6','100k')
together('Cell-contact NTC divider','R4.2','R5.1','R6.1','J3.1','TP6.1')
together('TS protection series resistor','R6.2','U2.1')
together('External NTC return','J3.2','R5.2','U2.8')
# UVLO and switch gate only the buck EN; supervisor output is never directly shorted.
val('U6','TPS3839G33');together('UVLO isolated through resistor','U6.2','R8.1')
together('Switch ON throws from isolation resistor','R8.2','S1.1')
together('Switch OFF throw grounded','S1.3','U2.8')
together('Switch common EN and default pulldown','S1.2','R9.1','U3.5','TP8.1','U7.6')
apart('No direct UVLO output short in switch','U6.2','S1.1','S1.3','S1.2')
together('Buck inductor LX1','U3.3','L1.1');together('Buck inductor LX2','U3.2','L1.2');apart('Inductor nodes separate','U3.2','U3.3')
val('R10','560k');val('R16','100k');together('Feedback divider midpoint','R10.2','R16.1','U3.8')
together('Feedback top and bulk output','R10.1','C5.1','C6.1','U3.1');together('Feedback ground','R16.2','U3.7')
together('Battery ADC divider','R17.2','R18.1','C10.1','U1.6','TP16.1')
together('Battery 200k lower-leg midpoint','R18.2','R19.1');together('Battery ADC lower return','R19.2','C10.2','U2.8');val('R18','100k');val('R19','100k')
together('Input extra parallel bypass','C1.1','C7.1','U2.13');together('Input bypass grounds','C1.2','C7.2','U2.8')
together('Amplifier extra parallel bulk','C8.1','C21.1','U4.7');together('Amplifier bulk grounds','C8.2','C21.2','U2.8')
val('R8','10k');val('R10','560k')
# I2S clocks and data, shutdown/channel/gain and BTL speaker.
for pin,amp,tp in [('19','16','20'),('20','14','21'),('21','1','22')]:together('I2S '+pin,f'U1.{pin}',f'U4.{amp}',f'TP{tp}.1')
together('AMP request and pulldown','U1.16','U7.3','R22.1')
together('Hardware-gated request','U7.4','R21.1')
together('Schmitt AND configuration and ground','U7.1','U7.2','C23.2','U4.3','R24.2')
together('Schmitt gate supply','U7.5','C23.1','U1.3')
apart('Gate isolates MCU request and amp SD','U7.3','U7.4','U4.4')
val('U7','SN74LVC1G97')
together('AMP SD through protection resistor','R21.2','U4.4','TP23.1','R24.1')
together('AMP disabled during MCU reset','R22.2','U4.3')
val('R21','1k');val('R24','2k2');val('R23','100k');together('3dB gain strap','U4.2','R23.1')
together('BTL speaker positive','U4.9','LS1.1','TP25.1');together('BTL speaker negative','U4.10','LS1.2','TP26.1')
apart('Neither speaker wire is ground or other terminal','LS1.1','LS1.2','U4.3')
report=dict(passed=True,components=len(components),nodes=len(by_node),net_partitions=len(set(by_node.values())),checks=checks)
(ROOT/'review/circuit-check.json').write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps(report,indent=2))
