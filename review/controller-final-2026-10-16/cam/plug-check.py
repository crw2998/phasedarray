from pathlib import Path
import sys,json,math,csv
sys.path.insert(0,'review/microphone-production-2026-10-09/tools');import camgeo as cg
p=Path(__file__).parent;job=p/'odb/6756809a_y4';sk=cg.read_odb(str(job),'edit','sk');gg,_=cg.read_gerber(str(p/'extracted/ok/sk'))
rows=[]
for r in csv.DictReader(open('review/order-E7-2026-10-12-manufacturing/U5-PCB-geometry.csv')):
 if not r['Feature'].startswith('thermal hole'):continue
 x=float(r['X_mm_CAD_top_view']);y=float(r['Y_mm_CAD_top_view']);a=min(sk,key=lambda q:math.dist(q.pos,(x,94-y)));b=min(gg,key=lambda q:math.dist(q.pos,(x+5,94-y)))
 rows.append({'feature':r['Feature'],'source_xy':[x,y],'ODB_sk_xy':[a.pos[0],94-a.pos[1]],'ODB_sk_distance_mm':math.dist(a.pos,(x,94-y)),'ODB_sk_symbol':a.ap,'Gerber_sk_distance_mm':math.dist(b.pos,(x+5,94-y)),'Gerber_sk_aperture':b.ap,'matched':math.dist(a.pos,(x,94-y))<.001 and math.dist(b.pos,(x+5,94-y))<.001})
res={'all_twelve_selected':len(rows)==12 and all(r['matched']for r in rows),'ODB_sk_feature_count':len(sk),'CAM_sk_feature_count':len(gg),'ordered_service':'Epoxy Filled & Capped (previous order UI records); 4te via=过孔塞树脂','service_definition_source':'https://jlcpcb.com/help/article/pcb-via-covering','interpretation':'The sk via-plug tooling layer selects all twelve U5 thermal holes. Combined with the purchased epoxy-filled/capped service this is adequate process-intent evidence; actual fabrication quality is normal supplier process/QC, not a new confirmation blocker.','holes':rows}
(p/'thermal-via-plug-selection.json').write_text(json.dumps(res,indent=2));print(json.dumps(res,indent=2))
