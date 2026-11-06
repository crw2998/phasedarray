#!/usr/bin/env python3
"""Independent TS tolerance screen; no claimed maximum TS input leakage.

Semitec JT primary R/T table, log(R) interpolation in temperature. R25 and
B25/85 tolerances are applied independently. Beta scaling between table points
is a model, not a guaranteed limit for every temperature. Thermal lag is omitted.
"""
import itertools,json,math
from pathlib import Path
ROOT=Path(__file__).resolve().parent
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
   values.append(4.35*m/(101000+rth));ratios.append(p)
  margins[str(t)+'C']={'TS_ratio_range':[min(ratios),max(ratios)],'opposing_leakage_direction':sign,'minimum_leakage_budget_nA':min(values)*1e9}
 return {'top_ohm':top,'parallel_ohm':par,'series_ohm':100000,'nominal_trip_C':[inverse(top,par,.25,1,1),inverse(top,par,.125,1,1)],**ranges,'leakage_at_VBUS_4_35V':margins}
r={'status':'analytical model; thermal/charge-inhibit qualification remains required','tolerances':'1% each resistor, R25 and B; cold threshold24.5–25.5%VIN; hot12–13%VIN; series101k for leakage stress','sources':['https://www.semitec-global.com/uploads/2022/01/P9-JT-Thermistor.pdf','https://www.ti.com/lit/ds/symlink/bq24072t.pdf'],'previous_30k_18k':evaluate(30000,18000),'selected_39k_30k':evaluate(39000,30000),'omitted':['Maximum TS input leakage is not specified by TI','Thermal attachment, lag and temperature gradients','Long-term drift and exact between-table R/T shape'],'selection_reason':'Earlier warm cutoff improves room-temperature charging margin without new area or component count. Reuse Basic30k and add Basic39k instead of18k.'}
assert r['selected_39k_30k']['cold_trip_C'][0]>0
assert r['selected_39k_30k']['hot_trip_C'][1]<40
(ROOT/'temperature-window-check.json').write_text(json.dumps(r,indent=2)+'\n')
for name in ['previous_30k_18k','selected_39k_30k']:
 q=r[name];print(name,'nominal',q['nominal_trip_C'],'cold',q['cold_trip_C'],'hot',q['hot_trip_C'])
 print('leakage budgets nA',{k:v['minimum_leakage_budget_nA']for k,v in q['leakage_at_VBUS_4_35V'].items()})
