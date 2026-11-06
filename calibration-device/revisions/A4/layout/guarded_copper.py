from pathlib import Path
import json,subprocess,uuid,sys,os
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'generator'))
from sexpr import *
p=Path(os.environ.get('A4_BOARD','/root/workspace/.calibration-routing-a4/cal-source-a4.kicad_pcb'));exe='/root/workspace/kicad-rs-target/debug/pcbr'
def add(net,layer,width,pts):
 current=parse(p.read_text())
 if any(children(z,'filled_polygon')for z in children(current,'zone')):subprocess.run([exe,'unfill','--board',str(p),'--json'],stdout=subprocess.DEVNULL,check=True)
 original=p.read_text();b=parse(original)
 before=json.loads(subprocess.check_output([exe,'conflicts','--board',str(p),'--limit','500','--json'],stderr=subprocess.DEVNULL))
 signature=lambda q:json.dumps(q,sort_keys=True)
 existing={signature(q)for q in before.get('items',[])}
 assert not before.get('truncated'), 'Conflict guard needs a complete baseline'
 for a,z in zip(pts,pts[1:]):b.append(parse(f'(segment(start {a[0]:.6f} {a[1]:.6f})(end {z[0]:.6f} {z[1]:.6f})(width {width})(layer "{layer}")(net "{net}")(uuid "{uuid.uuid4()}"))'))
 p.write_text(dump(b)+'\n');d=json.loads(subprocess.check_output([exe,'conflicts','--board',str(p),'--limit','500','--json'],stderr=subprocess.DEVNULL))
 if d.get('truncated')or any(signature(q)not in existing for q in d.get('items',[])):p.write_text(original);return {'kept':False,**d}
 return {'kept':True,'segments':len(pts)-1}
if __name__=='__main__':print(json.dumps(add(sys.argv[1],sys.argv[2],float(sys.argv[3]),[tuple(map(float,t.split(',')))for t in sys.argv[4].split(';')]),indent=2))
