#!/usr/bin/env python3
"""Reproduce simple source filter, piezo-current, coin-cell and link budgets.
This is a bounding design calculation, not a transducer/CR2032/SPICE model.
"""
import cmath,csv,json,math
from pathlib import Path
out=Path(__file__).resolve().parents[1]/'review'
fs=31250.;r=3300.;c=2.2e-9
rows=[]
for f in [2500,3000,4000,5000,7500,10000]:
 def h(z):
  q=2j*math.pi*z*r*c
  return 1/(1+3*q+q*q)
 def zoh(z):return math.sin(math.pi*z/fs)/(math.pi*z/fs)
 image=fs+f # Relevant image above 24k that could alias into 48k capture.
 ratio=abs(h(image)*zoh(image)/(h(f)*zoh(f)))
 rows.append(dict(hz=f,rc_db=20*math.log10(abs(h(f))),zoh_db=20*math.log10(abs(zoh(f))),image_hz=image,image_relative_db=20*math.log10(ratio)))
with (out/'filter-budget.csv').open('w') as f:
 w=csv.DictWriter(f,fieldnames=rows[0]);w.writeheader();w.writerows(rows)
# 19.5nF is nominal reference only; +/-50% exploration covers missing guaranteed approval capacitance.
load=[]
for cp in [9.75e-9,19.5e-9,29.25e-9,40e-9]:
 for hz in [2500,4000,10000]:
  ipk=2*math.pi*hz*cp*3 # Maximum possible 3V-peak differential sine at VDD3V, before filtering.
  load.append(dict(capacitance_nF=cp*1e9,hz=hz,peak_mA=ipk*1e3,ideal_classB_rail_mA=2*ipk/math.pi*1e3))
(out/'piezo-load-budget.json').write_text(json.dumps(load,indent=2)+'\n')
coin=[]
for ocv in [3.1,3.0,2.8]:
 for esr in [15,30,80]:
  for avg in [0.003,0.005,0.007]:
   coin.append(dict(ocv=ocv,esr_ohm=esr,average_mA=avg*1000,steady_voltage=ocv-esr*avg,extra_pulse_droop_V=0.008*0.001/80e-6,pulse_voltage=ocv-esr*avg-0.008*0.001/80e-6,nominal_gate=2.325))
(out/'coin-window-scenarios.json').write_text(json.dumps(coin,indent=2)+'\n')
(out/'link-budget.json').write_text(json.dumps(dict(native_rate=fs,pcm16_payload_bps=fs*16,adpcm4_payload_bps=fs*4,ble_payload_target_bps=180000,jitter_buffer_ms=250,compressed_buffer_bytes=math.ceil(fs*.25/2),dma_words_each=512,dma_buffer_lead_ms=512/fs*1000),indent=2)+'\n')
print(json.dumps(rows,indent=2))
