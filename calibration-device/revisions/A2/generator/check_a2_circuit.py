"""Independent netlist assertions from the selected parts' primary datasheets."""
from pathlib import Path
import sys, json

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'generator'))
from sexpr import parse, child, children

doc = parse((ROOT / 'hardware/cal-source-a2.net').read_text())
components = {str(child(c, 'ref')[1]): c for c in children(child(doc, 'components'), 'comp')}
by_node = {}
for net in children(child(doc, 'nets'), 'net'):
    nodes = frozenset((str(child(n, 'ref')[1]), str(child(n, 'pin')[1]))
                      for n in children(net, 'node'))
    for node in nodes:
        assert node not in by_node
        by_node[node] = nodes

checks = []
def together(name, *nodes):
    points = [tuple(x.split('.')) for x in nodes]
    assert all(p in by_node for p in points), (name, 'missing node')
    assert all(by_node[p] == by_node[points[0]] for p in points), name
    checks.append(name)

def value(ref, prefix):
    actual = str(child(components[ref], 'value')[1])
    assert actual.startswith(prefix), (ref, actual)
    checks.append(ref + ' value ' + actual)

assert len(components) == 53 and len(by_node) == 153
together('TPS63900 EN and SEL high on raw input', 'U3.1', 'U3.2', 'U3.10', 'Q1.2', 'TP11.1')
value('R3', '30k1'); value('R4', '1k87'); value('R5', '13k3')
together('CFG1 resistor', 'U3.3', 'R3.1')
together('CFG2 resistor', 'U3.4', 'R4.1')
together('CFG3 resistor', 'U3.5', 'R5.1')
together('Configuration resistors grounded', 'R3.2', 'R4.2', 'R5.2', 'U3.8', 'U3.11')
together('LX1 to inductor', 'U3.9', 'L3.1')
together('LX2 to inductor', 'U3.7', 'L3.2')
assert by_node[('U3', '9')] != by_node[('U3', '7')]
together('All active parts on regulated rail', 'U3.6', 'U1.11', 'U2.3', 'U4.4', 'U5.5', 'TP1.1')
assert by_node[('U3', '6')] != by_node[('U3', '10')]
together('All active part grounds', 'U1.1', 'U1.12', 'U1.24', 'U1.39', 'U2.1', 'U3.8', 'U3.11', 'U4.1', 'U4.5', 'U5.3', 'TP2.1')
value('U2', 'TPS3839L30'); value('U4', 'MAX98360AEFB'); value('U5', 'SN74AUP1G08')
together('Supervisor gates audio and is visible to MCU', 'U2.2', 'U5.2', 'U1.2', 'TP10.1')
together('MCU audio request and pulldown', 'U1.28', 'U5.1', 'R1.1', 'TP15.1')
together('Hardware-gated amplifier enable', 'U5.4', 'U4.6', 'TP14.1')
together('MAX98360 configuration A bit clock', 'U1.26', 'U4.9', 'TP6.1')
together('MAX98360 configuration A frame clock', 'U1.25', 'U4.10', 'TP7.1')
together('MAX98360 configuration A data', 'U1.27', 'U4.8', 'TP13.1')
value('R2', '100k')
together('Minus3dB gain strap', 'U4.7', 'R2.1')
together('Gain strap and request pulldown to ground', 'R2.2', 'R1.2', 'U4.1')
together('Speaker positive', 'U4.3', 'LS1.1', 'TP8.1')
together('Speaker negative', 'U4.2', 'LS1.2', 'TP9.1')
assert by_node[('LS1', '1')] != by_node[('LS1', '2')]
assert by_node[('LS1', '1')] != by_node[('U4', '1')]
assert by_node[('LS1', '2')] != by_node[('U4', '1')]
together('Battery ADC divider input', 'R6.1', 'TP11.1')
together('Battery ADC divider and filter', 'R6.2', 'R7.1', 'C17.1', 'U1.7', 'TP12.1')
together('Battery ADC lower leg', 'R7.2', 'C17.2', 'TP2.1')
value('R6', '200k'); value('R7', '100k')
report = {'passed': True, 'components': len(components), 'nodes': len(by_node),
          'net_partitions': len(set(by_node.values())), 'checks': checks}
print(json.dumps(report, indent=2))
