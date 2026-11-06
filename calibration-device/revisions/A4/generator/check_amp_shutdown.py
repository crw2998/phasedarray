#!/usr/bin/env python3
"""Source-bound DC margins for the actual Schmitt-gate shutdown network."""
import json
from pathlib import Path
from circuit_parameters import ROOT,PARTS,resistors,together
v=resistors({'R21':1000,'R24':2200,'R22':100000})
assert PARTS['U7']['MPN']=='SN74LVC1G97DBVR' and PARTS['U4']['MPN']=='MAX98357AETE+T'
together('U7.4','R21.1');together('R21.2','R24.1','U4.4')
together('R24.2','R22.2','U7.1','U7.2','U4.3')
together('U7.5','U1.3')
together('U7.3','R22.1','U1.16');together('U7.6','U3.5','S1.2')
parallel=lambda a,b:a*b/(a+b)
series=v['R21'];pulldown=v['R24']
pdmin=parallel(pulldown*.99,92000);pdmax=parallel(pulldown*1.01,108000)
high=2.4*pdmin/(series*1.01+pdmin)
low=.1*pdmax/(series*.99+pdmax)
off=10e-6*pdmax
# The VOH test condition is 16mA. Bound actual source current at the full
# 3.6V qualified gate supply, rather than using the VOH minimum as its ceiling.
high_load=3.6/(series*.99+pdmin);low_load=.1/(series*.99+pdmin)
assert high>1.5 and low<.08 and off<.08
assert high_load<1.5e-3<16e-3 and low_load<100e-6
report=dict(conditional_pass=True,source_bound_resistors_ohm=v,source_topology_checked=True,
 gate='TI SN74LVC1G97DBVR',function='IN1(pin1)=GND: Y(pin4)=IN2(pin6) AND IN0(pin3)',
 SD_high_min_V=high,SD_low_max_V=low,SD_Ioff_max_V=off,B2_max_V=1.5,B0_min_V=.08,
 maximum_gate_high_load_A=high_load,maximum_gate_low_load_A=low_load,
 assumptions=['Gate supply 3.0..3.6V for normal operation; VOHmin2.4V at16mA, VOLmax0.1V at100uA',
 'Actual worst resistive high load is about1.16mA, bounded below1.5mA; low load below33uA; R21=1k1%, R24=2.2k1%, internalSDpull92..108k',
 'Gate Ioffmax10uA atVCC=0; intermediate undefined supply intervals are not unconditionally bounded',
 'Controlled OFF/UVLO sequencing requires scope qualification; this is not a general rail-fault guarantee'],
 sources=['https://www.ti.com/lit/ds/symlink/sn74lvc1g97.pdf','https://www.analog.com/media/en/technical-documentation/data-sheets/max98357a-max98357b.pdf'])
(ROOT/'review/amp-shutdown-window.json').write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps(report,indent=2))
