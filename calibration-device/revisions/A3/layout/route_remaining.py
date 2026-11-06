from pathlib import Path
import subprocess,json
exe='/root/workspace/kicad-rs-target/debug/pcbr';p='/root/workspace/.calibration-routing-a3/cal-source-a3.kicad_pcb';logs=[]
reserved=['BOOT','STRAP8','MCU_EN','PGOOD_N','USB_500','SPK_P','SPK_N']
rs=json.loads(subprocess.check_output([exe,'ratsnest','--board',p,'--json']))
for e in rs:
 n=e['name']
 if n=='GND' or n in['VBUS','VSYS','+BATT','+3V3'] or any(n.endswith('/'+s) for s in reserved):continue
 a=e['a']['ref']+'.'+e['a']['pad'];b=e['b']['ref']+'.'+e['b']['pad']
 r=subprocess.run([exe,'route','--board',p,'--from',a,'--to',b,'--layer','B.Cu','--width','.15','--max-detour','1.7','--no-retry','--timeout','6','--json'],capture_output=True,text=True)
 try:d=json.loads(r.stdout)
 except:d=dict(raw=r.stdout,error=r.stderr)
 logs.append(dict(net=n,a=a,b=b,**d));print(a,b,d.get('status'),d.get('length_mm'),flush=True)
Path('/root/workspace/.calibration-routing-a3/remaining-routes.json').write_text(json.dumps(logs,indent=2)+'\n')
