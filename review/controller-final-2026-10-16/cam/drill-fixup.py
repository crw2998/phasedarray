import json,math,re
from pathlib import Path
p=Path(__file__).parent;tools={x['NUM']:x for x in json.loads((p/'drill-tools.json').read_text())}
features=[]
for ln in (p/'odb/6756809a_y4/steps/edit/layers/drl/features').read_text().splitlines():
 f=ln.partition(';')[0].split()
 if not f:continue
 if f[0]=='P':x,y=float(f[1])*25.4,94-float(f[2])*25.4;num=f[5];kind='hole';length=0
 elif f[0]=='L':x=(float(f[1])+float(f[3]))*12.7;y=94-(float(f[2])+float(f[4]))*12.7;num=f[7];kind='slot';length=math.hypot(float(f[3])-float(f[1]),float(f[4])-float(f[2]))*25.4
 else:continue
 features.append({'xy':[x,y],'tool_number':num,'tool':tools[num],'kind':kind,'slot_centerline_length':length})
rows=json.loads((p/'holes.json').read_text());unknown=[];bad=[]
for r in rows:
 c=min(features,key=lambda c:math.dist(c['xy'],r['source_xy']));r['tool']=c['tool'];r['tool_number']=c['tool_number'];r['CAM_xy']=c['xy'];r['center_shift']=math.dist(c['xy'],r['source_xy']);r['CAM_kind']=c['kind'];r['slot_centerline_length']=c['slot_centerline_length']
 finished=r['tool']['FINISH_SIZE_MM']
 if finished<0:unknown.append(r)
 elif r['source_kind']=='drill'and abs(finished-r['source_diameter'])>.002:bad.append(r)
 if r['center_shift']>.002:bad.append(r)
 if (r['tool']['TYPE']=='NON_PLATED')==r['source_plated']:bad.append(r)
(p/'holes.json').write_text(json.dumps(rows,indent=2));(p/'drill-mismatches.json').write_text(json.dumps(bad,indent=2));(p/'drill-finish-unknown.json').write_text(json.dumps(unknown,indent=2))
print('FEATURES',len(features),'MATCHED',len(rows),'MISMATCH',len(bad),'UNKNOWN FINISH',len(unknown),'MAX CENTER ERROR',max(r['center_shift']for r in rows));print('SLOTS',[(r['source_xy'],r['tool'])for r in rows if r['source_kind']=='slot'])
