from pathlib import Path
import subprocess,json
script=Path(__file__).with_name('route_inner_a3.py');logs=[]
rows=[
('+3V3',(23.5,35),(23.7,3.1)),('+3V3',(23.7,3.1),(2,4)),('+3V3',(23.7,3.1),(15.15,15.85)),
('VSYS',(16,34.3),(19.875,23.8)),('VSYS',(19.875,23.8),(29.925,19.25)),('VSYS',(29.925,19.25),(26.4,18)),('VSYS',(19.875,23.8),(10.2,15.8)),
('VBUS',(21,27.3),(25.9,26.4)),('VBUS',(25.9,26.4),(25.9,31.2)),('VBUS',(21,27.3),(3.8,26.5)),('VBUS',(3.8,26.5),(2.2,15.8)),
('+BATT',(15.425,26.85),(15.6,20.5)),('+BATT',(15.6,20.5),(6.6,14.5))]
for n,a,b in rows:
 success=False
 for w in [.5,.35]:
  r=subprocess.run(['python3',str(script),n,'In2.Cu',','.join(map(str,a)),','.join(map(str,b)),str(w)],capture_output=True,text=True)
  if r.returncode==0:
   d=json.loads(r.stdout.strip().splitlines()[-1]);logs.append(d);print(n,a,b,'OK',w,len(d['points']),flush=True);success=True;break
  else:print(n,'retry',w,r.stderr[-180:],r.stdout[-180:],flush=True)
 if not success:logs.append(dict(net=n,a=a,b=b,failed=True))
Path('/root/workspace/.calibration-routing-a3/power-inner-routes.json').write_text(json.dumps(logs,indent=2)+'\n')
