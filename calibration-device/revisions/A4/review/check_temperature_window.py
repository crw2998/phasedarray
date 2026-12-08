#!/usr/bin/env python3
"""Independent TS tolerance screen; no claimed maximum TS input leakage.

Semitec JT primary R/T table, log(R) interpolation in temperature. R25 and
B25/85 tolerances are applied independently. Beta scaling between table points
is a model, not a guaranteed limit for every temperature. Thermal lag is omitted.
"""
import itertools,json,math,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT.parent/'generator'))
from circuit_parameters import PARTS,resistors,together
VALUES=resistors({'R4':49900,'R5':100000,'R6':100000})
assert PARTS['U2']['MPN']=='BQ24072TRGTR' and PARTS['J3']['MPN']=='103JT-025'
together('R4.1','U2.13');together('R4.2','R5.1','R6.1','J3.1')
together('R6.2','U2.1');together('R5.2','J3.2','U2.8')
TABLE=[(-20,71020),(-10,43670),(0,27700),(10,18070),(20,12110),(25,10000),(30,8301),(40,5811),(50,4147),(60,3011)]
def resistance(t,rscale=1,bscale=1):
 for (t0,r0),(t1,r1) in zip(TABLE,TABLE[1:]):
  if t0<=t<=t1:
   r=math.exp(math.log(r0)+(t-t0)/(t1-t0)*math.log(r1/r0))
   return r*rscale*math.exp(3435*(bscale-1)*(1/(t+273.15)-1/298.15))
 raise ValueError(t)
def ratio(top,par,r):
 q=1/(1/par+1/r);return q/(top+q)
def inverse(top,par,threshold,rs,bs):
 a,b=-20.,60.
 for _ in range(60):
  t=(a+b)/2
  if ratio(top,par,resistance(t,rs,bs))>threshold:a=t
  else:b=t
 return (a+b)/2
corners=list(itertools.product([.99,1.01],repeat=4))
def evaluate(top,par):
 ranges={}
 for kind,ths in [('cold',[.245,.255]),('hot',[.120,.130])]:
  vals=[inverse(top*a,par*b,th,c,d)for a,b,c,d in corners for th in ths]
  ranges[kind+'_trip_C']=[min(vals),max(vals)]
 margins={}
 for t,threshold,sign in [(0,.255,'sink'),(40,.120,'source'),(45,.120,'source')]:
  values=[];ratios=[]
  for a,b,c,d in corners:
   rp=resistance(t,c,d);p=ratio(top*a,par*b,rp)
   rth=1/(1/(top*a)+1/(par*b)+1/rp)
   m=p-threshold if sign=='sink' else threshold-p
   values.append(4.35*m/(VALUES['R6']*1.01+rth));ratios.append(p)
  margins[str(t)+'C']={'TS_ratio_range':[min(ratios),max(ratios)],'opposing_leakage_direction':sign,'minimum_leakage_budget_nA':min(values)*1e9}
 return {'top_ohm':top,'parallel_ohm':par,'series_ohm':100000,'nominal_trip_C':[inverse(top,par,.25,1,1),inverse(top,par,.125,1,1)],**ranges,'leakage_at_VBUS_4_35V':margins}
r={'status':'independent source-bound analytical model; thermal/charge-inhibit qualification remains required',
 'source_bound_resistors_ohm':VALUES,'source_topology_checked':True,
 'tolerances':'1% each resistor, R25 and B; cold threshold24.5–25.5%VIN; hot12–13%VIN; series101k for leakage stress',
 'sources':['https://www.semitec-global.com/uploads/2022/01/P9-JT-Thermistor.pdf','https://www.ti.com/lit/ds/symlink/bq24072t.pdf'],
 'selected_49k9_100k':evaluate(VALUES['R4'],VALUES['R5']),
 'omitted':['Maximum TS input leakage is not specified by TI','Thermal attachment, lag and temperature gradients','Long-term drift and exact between-table R/T shape'],
 'selection_reason':'Reuse exact controller inventory while deliberately restricting charging to a guarded room-temperature window.'}
selected=r['selected_49k9_100k']
assert selected['cold_trip_C'][0]>0 and selected['hot_trip_C'][1]<45
(ROOT/'temperature-window-check.json').write_text(json.dumps(r,indent=2)+'\n')
print('selected_49k9_100k','nominal',selected['nominal_trip_C'],'cold',selected['cold_trip_C'],'hot',selected['hot_trip_C'])
print('leakage budgets nA',{k:v['minimum_leakage_budget_nA'] for k,v in selected['leakage_at_VBUS_4_35V'].items()})
