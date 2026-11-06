#!/usr/bin/env python3
"""Conditional R/T and TS-tolerance model; no unprovided TS-leakage guarantee."""
from pathlib import Path
import itertools,json,math
from circuit_parameters import ROOT,PARTS,resistors,together
VALUES=resistors({'R4':49900,'R5':100000,'R6':100000})
assert PARTS['U2']['MPN']=='BQ24072TRGTR' and PARTS['J3']['MPN']=='103JT-025'
together('R4.1','U2.13');together('R4.2','R5.1','R6.1','J3.1')
together('R6.2','U2.1');together('R5.2','J3.2','U2.8')
# Semitec 103JT primary table, ohms; log-resistance interpolation versus Celsius.
RT={0:27700,10:18070,20:12110,25:10000,30:8301,40:5811,50:4147}
def ntc(t,r_tol=0,b_tol=0):
    for a,b in zip(sorted(RT),sorted(RT)[1:]):
        if a<=t<=b:
            nom=math.exp(math.log(RT[a])+(t-a)/(b-a)*math.log(RT[b]/RT[a]))
            return nom*(1+r_tol)*math.exp(3435*b_tol*(1/(t+273.15)-1/298.15))
    raise ValueError(t)
def node(t,top_tol=0,parallel_tol=0,r_tol=0,b_tol=0):
    top=VALUES['R4']*(1+top_tol);par=VALUES['R5']*(1+parallel_tol);rn=ntc(t,r_tol,b_tol)
    low=1/(1/par+1/rn);return low/(top+low),1/(1/top+1/low)
def trip(v_ratio,tols):
    lo=0.;hi=50.
    for _ in range(70):
        t=(lo+hi)/2
        if node(t,*tols)[0]>v_ratio:lo=t
        else:hi=t
    return (lo+hi)/2
corners=list(itertools.product([-.01,.01],repeat=4))
cold=[trip(v,t) for v in [.245,.255] for t in corners]
hot=[trip(v,t) for v in [.120,.130] for t in corners]
# Worst permissible sink/source current at the TS input at the cell's0/45C limits.
# Include100k protection-resistor high tolerance and the actual divider Thevenin R.
cold_leak=min((node(0,*t)[0]-.255)*4.35/(VALUES['R6']*1.01+node(0,*t)[1]) for t in corners)
hot_leak=min((.120-node(45,*t)[0])*4.35/(VALUES['R6']*1.01+node(45,*t)[1]) for t in corners)
assert min(cold)>0 and max(hot)<45
report=dict(conditional_pass=True,source_bound_resistors_ohm=VALUES,source_topology_checked=True,top_ohms=49900,parallel_ohms=100000,series_ohms=100000,
 resistor_tolerance=.01,ntc_R25_tolerance=.01,ntc_B25_85_tolerance=.01,
 nominal_cold_C=trip(.25,(0,0,0,0)),nominal_hot_C=trip(.125,(0,0,0,0)),
 cold_trip_C=[min(cold),max(cold)],hot_trip_C=[min(hot),max(hot)],
 minimum_TS_ratio_at_0C=min(node(0,*t)[0] for t in corners),
 maximum_TS_ratio_at_45C=max(node(45,*t)[0] for t in corners),
 TS_sink_leakage_allowance_nA=cold_leak*1e9,TS_source_leakage_allowance_nA=hot_leak*1e9,
 sensor_open_minimum_ratio=(100000*.99)/(49900*1.01+100000*.99),sensor_short_ratio=0,
 limitations=['TI provides no maximum TS input leakage; allowances are requirements, not measured leakage bounds',
 'Nominal primary R/T interpolation plus R25/B tolerance model does not bound all thermistor curve error/aging',
 'Contact attachment and thermal lag require real-pack charging qualification'])
(ROOT/'review/ts-window.json').write_text(json.dumps(report,indent=2)+'\n')
print(json.dumps(report,indent=2))
