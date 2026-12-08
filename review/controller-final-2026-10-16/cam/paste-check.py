from pathlib import Path
import sys,json
sys.path.insert(0,'review/microphone-production-2026-10-09/tools');import camgeo as cg
from shapely import affinity
from shapely.geometry import box
p=Path(__file__).parent;job=p/'odb/6756809a_y4';oo=cg.read_odb(str(job),'edit','gtp');g=affinity.translate(cg.paint(oo),0,-94);rr,_=cg.read_gerber('jlcpcb/E7-D1/controller/fabrication/mic-controller-F_Paste.gtp');r=cg.paint(rr)
res={'source_vs_ODB_paste_area_difference_mm2':r.symmetric_difference(g).area,'scope':'ODB gtp only: may be imported paste reference rather than actual stencil manufacturing artwork; cannot prove chosen stencil thickness/process.'}
for ref,b in [('U5_EP',(41.55,-12.41,45.45,-8.51)),('U24',(54.9,-60.1,57.1,-57.9))]:
 crop=box(*b);sub=g.intersection(crop);parts=[sub]if sub.geom_type=='Polygon'else list(sub.geoms);res[ref]={'paste_area_mm2':sub.area,'region_area_mm2':crop.area,'paste_coverage_percent':sub.area/crop.area*100,'pieces':[{'bounds':x.bounds,'area':x.area}for x in parts if not x.is_empty]}
(p/'paste-check.json').write_text(json.dumps(res,indent=2));print(json.dumps(res,indent=2))
