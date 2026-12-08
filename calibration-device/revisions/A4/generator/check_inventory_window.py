#!/usr/bin/env python3
"""Reproduce approved inventory-ECO tolerance bounds; keep physical limits explicit."""
from pathlib import Path
import itertools,json
from sexpr import parse,child,children
from circuit_parameters import resistors,together
MODELED=resistors({'R21':1000,'R24':2200,'R17':1000000,'R18':100000,'R19':100000,'R33':1000000,'R34':1000000,'R35':100000,'R36':100000,'R39':100000,'R40':100000,'R8':10000})
together('U7.4','R21.1');together('R21.2','R24.1','U4.4')
together('R24.2','U4.3')
ROOT=Path(__file__).resolve().parents[1]
def parallel(a,b):return a*b/(a+b)
parts={}
for f in (ROOT/'hardware').glob('*.kicad_sch'):
 d=parse(f.read_text());assert child(d,'paper')[1]=='A3',f
 for s in children(d,'symbol'):
  p={str(q[1]):str(q[2]) for q in children(s,'property')};parts[p['Reference']]=p
  for q in children(s,'property'):
   if q[1] not in {'Reference','Value'}:assert child(child(q,'effects'),'hide')[1]=='yes',(f,p['Reference'],q[1])
assert parts['R1']['MPN']=='0603WAF2941T5E' and parts['R10']['MPN']=='0603WAF5603T5E'
for ref in ['R18','R19','R35','R39','R36','R40']:assert parts[ref]['MPN']=='0402WGF1003TCE'
for ref in ['R17','R33','R34']:assert parts[ref]['MPN']=='0402WGF1004TCE'
ratio=[(100000*a+100000*b)/(1000000*c+100000*a+100000*b) for a,b,c in itertools.product([.99,1.01],repeat=3)]
pdmin=parallel(MODELED['R24']*.99,92000);pdmax=parallel(MODELED['R24']*1.01,108000)
high=2.4*pdmin/(1010+pdmin);low=.1*pdmax/(990+pdmax);off=10e-6*pdmax
assert high>1.5 and low<.080 and off<.080
# TPS3839G33 VOH >= SYS-.4, +5uA worst gate leakage, R8 10k and R9 100k.
en=(3.003-.4-5e-6*10100)*99000/(10100+99000)
r=dict(conditional_pass=True,preserved_precision_values={'R1':'2.94k','R10':'560k'},
 adc=dict(nominal_ratio=1/6,ratio_corner=[min(ratio),max(ratio)],maximum_input_V_at4_24V=4.24*max(ratio),calibrated_0dB_upper_V=.750,
 static_error_estimate_V_at3_65V=3.65*(max(ratio)/(1/6)-1)+.010*6,retained_static_guard_V=.16,
 battery_nominal_RC_s=parallel(1e6,2e5)*100e-9,CC_nominal_RC_s=parallel(1e6,2e5)*4.7e-9),
 amp_SD=dict(series_ohm=1000,pulldown_ohm=2200,high_minimum_V=high,low_maximum_V=low,power_off_leakage_maximum_V=off,
 high_required_over_V=1.5,shutdown_required_below_V=.080,abnormal_series_current_bound_A=3.40/990),
 buck_enable=dict(isolation_ohm=10000,minimum_high_V_with_output_and_input_leakage=en),
 USB_series=dict(nominal_ohm=22,tolerance_used=.05,range_ohm=[20.9,23.1]),
 input_cap_nominal_upper_F=4.7e-6*1.2+1e-6*1.1,
 limitations=['ADC calibrated error assumes the datasheet test conditions; RF-active noise, source impedance and latency require measurements.',
 'Discrete Schmitt threshold data do not create an independently guaranteed interpolation over all gate supplies; verify enable/mute with slow ramps.',
 'SD input absolute-current comparison is not a general fault-voltage or arbitrary-sequencing guarantee.',
 'Capacitance bias/aging screening uses typical manufacturer curves, not guaranteed minima; verify actual transient stability.'])
assert r['adc']['maximum_input_V_at4_24V']<.750
assert r['input_cap_nominal_upper_F']<10e-6
(ROOT/'review/inventory-logic-window.json').write_text(json.dumps(r,indent=2)+'\n');print(json.dumps(r,indent=2))
