"""Count the exported assembly's rigid hardware against the shopping BOM."""
from pathlib import Path
import csv,hashlib,json
import FreeCAD as App
ROOT=Path(__file__).resolve().parent
OUT=ROOT/'variants/long-05/output'
path=OUT/'optimized-fixture-v7-long-05.FCStd'
doc=App.openDocument(str(path))
counts={k:0 for k in ('6365','7362','23065','23070','4792','4524','4774','4525','2808-0004-0090')}
for obj in doc.Objects:
 if obj.TypeId!='Part::Feature':continue
 n=obj.Name
 part=None
 if n.startswith('Metal_M4_stand_rod_'):part='2808-0004-0090'
 elif n.startswith('Fastener_PCB_nut_'):part='7362'
 elif n.startswith('Fastener_PCB_'):part='6365'
 elif n.startswith(('Fastener_tower_','Fastener_cross_')):
  part='4792' if n.endswith('_nut') else '4524' if '_washer_' in n else '23065'
 elif n.startswith('Fastener_controller_'):
  part='4792' if n.endswith('_nut') else '4524' if n.endswith('_washer') else '23070'
 elif n.startswith('Fastener_stand_'):
  part='4525' if n.endswith('_washer') else '4774'
 if part:counts[part]+=1
expected={r['part_number']:int(r['installed_quantity']) for r in csv.DictReader((ROOT/'hardware-shopping-list.csv').open()) if r['part_number']}
assert counts==expected,(counts,expected)
assert sum(counts.values())==167
result={'passed':True,'physical_rigid_hardware_pieces':sum(counts.values()),'native_assembly_sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'shopping_list_sha256':hashlib.sha256((ROOT/'hardware-shopping-list.csv').read_bytes()).hexdigest(),'installed_counts_by_supplier_part':counts,'qualification':'Nominal DIN solid references; no supplier CAD is claimed. Soft cable ties are not rigid CAD instances.'}
(OUT/'assembly-bom-check.json').write_text(json.dumps(result,indent=2)+'\n')
print('PASS exported assembly BOM:',sum(counts.values()),'rigid physical parts')
