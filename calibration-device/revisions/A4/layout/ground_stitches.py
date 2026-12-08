from pathlib import Path
import subprocess,json
p='/root/workspace/.calibration-routing-a4/cal-source-a4.kicad_pcb';e='/root/workspace/kicad-rs-target/debug/pcbr'
ats=[(12,1.6),(16,1.6),(20,1.6),(15.5125,4.6125),(17.4875,4.6125),(15.5125,6.5875),(17.4875,6.5875),(8.9,6.5),(8.9,11.3),(25.8,25),(25.8,29.6),(19.5,31.8),(16.1,31.3),(27.2,36.7),(27.2,39.5),(19.4,22.8),(10,26.5),(18.75,24.6),(19.4,29.4),(10,42.5),(10,37.5),(15.4,18.2),(17.5,22.8),(22,21.7)]
logs=[]
for x,y in ats:
 r=subprocess.run([e,'via','--board',p,'--net','GND','--at',f'{x},{y}','--via-size','.6','--via-drill','.3','--json'],text=True,capture_output=True)
 try:d=json.loads(r.stdout)
 except:d={'stderr':r.stderr}
 print((x,y),r.returncode,d.get('status'),d.get('reason',''),flush=True);logs.append(dict(at=[x,y],code=r.returncode,result=d))
Path('/root/workspace/.calibration-routing-a4/ground-stitches.json').write_text(json.dumps(logs,indent=2)+'\n')
