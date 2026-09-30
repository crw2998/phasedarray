#!/usr/bin/env python3
"""Estimate PDM trace loading from unique routed copper, excluding lumped loads.

Quasi-static isolated microstrip estimate only. Ignores solder mask, coplanar
ground, pads, vias, packages, connectors and cables. This is not an upper bound
or proof of the complete load allocation. Lengths are counted once per net,
including branches and stubs, rather than summing overlapping endpoint paths.
Hammerstad/Jensen equations: https://qucs.sourceforge.net/tech/node75.html
"""
import json
import math
import sys
from audit_board import parse, children, child, value

def estimate(width, height, thickness, er):
    u=width/height;tn=thickness/height
    du1=tn/math.pi*math.log(1+4*math.e/tn*math.tanh(math.sqrt(6.517*u))**2)
    ur=u+du1*(1+1/math.cosh(math.sqrt(er-1)))/2
    a=1+math.log((ur**4+(ur/52)**2)/(ur**4+.432))/49+math.log(1+(ur/18.1)**3)/18.7
    b=.564*((er-.9)/(er+3))**.053
    eff=(er+1)/2+(er-1)/2*(1+10/ur)**(-a*b)
    z=376.730313668/(2*math.pi)*math.log((6+(2*math.pi-6)*math.exp(-(30.666/ur)**.7528))/ur+math.sqrt(1+(2/ur)**2))/math.sqrt(eff)
    delay_ps_mm=math.sqrt(eff)/.299792458
    return delay_ps_mm/z  # ps/mm divided by ohm = pF/mm

def copper(path, height, er):
    board=parse(path)
    netnames={n[1]:n[2]for n in children(board,'net')if len(n)==3}
    def net(n):
        x=child(n,'net');return netnames.get(x[1],x[-1])if len(x)>1 else ''
    pads={}
    for f in children(board,'footprint'):
        ref=next(p[2]for p in children(f,'property')if p[1]=='Reference')
        for p in children(f,'pad'):
            if p[1]:pads[ref+'.'+p[1]]=net(p)
    stats={}
    for t in children(board,'segment'):
        layer=value(t,'layer')
        if layer not in ['F.Cu','B.Cu']:raise RuntimeError('Unexpected inner-layer signal/trace')
        a=child(t,'start');b=child(t,'end');length=math.hypot(float(a[1])-float(b[1]),float(a[2])-float(b[2]))
        row=stats.setdefault(net(t),{'length_mm':0.,'trace_pF':0.})
        row['length_mm']+=length
        row['trace_pF']+=length*estimate(float(value(t,'width')),height,.035,er)
    return pads,stats

cp,cs=copper(sys.argv[1],.0994,4.1)
mp,ms=copper(sys.argv[2],1.53,4.5)  # module dielectric assumption, not controlled impedance
def group(pads,stats,pins):
    nets=sorted({pads[p]for p in pins})
    return {'nets':nets,**{k:sum(stats.get(n,{}).get(k,0)for n in nets)for k in ['length_mm','trace_pF']}}
mc=group(mp,ms,['J1.1','MK1.3'])
md=group(mp,ms,['MK1.1','J1.3'])
common=group(cp,cs,['U5.18'])
common['typical_AUC_input_pF']=20.
common['estimated_trace_plus_typical_inputs_pF']=common['trace_pF']+20.
clock=[];raw=[];translated=[]
for n in range(8):
    row=group(cp,cs,[f'U{32+n}.4',f'J{14+n}.1'])
    row.update({'port':n+1,'module_trace_pF':mc['trace_pF'],'allocation_pF':30.,
        'unmodeled_load_allowance_pF':30.-row['trace_pF']-mc['trace_pF']})
    clock.append(row)
for n in range(4):
    row=group(cp,cs,[f'J{14+2*n}.3'])
    row.update({'pair':n+1,'two_modules_trace_pF':2*md['trace_pF'],'allocation_pF':50.,
        'unmodeled_load_allowance_pF':50.-row['trace_pF']-2*md['trace_pF']})
    raw.append(row)
    row=group(cp,cs,[f'U{40+n}.4',f'U5.{5+n}'])
    row.update({'pair':n+1,'allocation_pF':15.,'unmodeled_load_allowance_pF':15.-row['trace_pF']})
    row['typical_ESP_chip_input_pF']=2.
    row['estimated_trace_plus_typical_chip_input_pF']=row['trace_pF']+2.
    row['remaining_after_typical_chip_input_pF']=15.-row['trace_pF']-2.
    translated.append(row)
print(json.dumps({'method':__doc__,'controller':sys.argv[1],'module':sys.argv[2],
    'ESP_input_source':'https://documentation.espressif.com/esp32_s3_datasheet_en.pdf',
    'ESP_input_caveat':'2 pF is typical chip pin capacitance, not a guaranteed maximum including module routing. Remaining allowance is not established margin.',
    'model':{'controller_h_mm':.0994,'controller_Dk':4.1,'module_h_mm':1.53,'module_Dk_assumption':4.5,'copper_mm':.035},
    'common_clock':common,'clock_branches':clock,'paired_raw_data':raw,'translated_data':translated},indent=2))
