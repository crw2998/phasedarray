#!/usr/bin/env python3
"""DC logic margins for the selected Schmitt gate and amplifier shutdown network."""
import json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
parallel=lambda a,b:a*b/(a+b)
high=2.4*parallel(4700*.99,92000)/(2000*1.01+parallel(4700*.99,92000))
low=.1*parallel(4700*1.01,108000)/(2000*.99+parallel(4700*1.01,108000))
off=10e-6*parallel(4700*1.01,108000)
assert high>1.5 and low<.08 and off<.08
report=dict(conditional_pass=True,gate='TI SN74LVC1G97DBVR',
 function='IN1(pin1)=GND: Y(pin4)=IN2(pin6) AND IN0(pin3)',
 SD_high_min_V=high,SD_low_max_V=low,SD_Ioff_max_V=off,B2_max_V=1.5,B0_min_V=.08,
 assumptions=['Gate supply3.0..3.6V for normal operation; VOHmin2.4V at16mA, VOLmax0.1V at100uA',
 'Actual high load<1mA and low load<16uA; R21=2k1%,R24=4.7k1%,internalSDpull92..108k',
 'Gate Ioffmax10uA atVCC=0; intermediate undefined supply intervals are not unconditionally bounded',
 'Controlled OFF/UVLO sequencing requires scope qualification; this is not a general rail-fault guarantee'],
 sources=['https://www.ti.com/lit/ds/symlink/sn74lvc1g97.pdf','https://www.analog.com/media/en/technical-documentation/data-sheets/max98357a-max98357b.pdf'])
(ROOT/'review/amp-shutdown-window.json').write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps(report,indent=2))
