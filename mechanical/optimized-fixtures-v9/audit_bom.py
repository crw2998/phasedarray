"""Count the exported assembly's rigid hardware against the shopping BOM and the packs already ordered."""
from pathlib import Path
import csv,hashlib,json
import FreeCAD as App
ROOT=Path(__file__).resolve().parent
OUT=ROOT/'variants/long-05/output'
path=OUT/json.loads((ROOT/'variants/long-05/parameters.json').read_text())['native_filename']
doc=App.openDocument(str(path))
counts={k:0 for k in ('91292A833','91828A111','91292A123','93625A100','93475A210','91828A211','94185A578')}
for obj in doc.Objects:
 if obj.TypeId!='Part::Feature':continue
 n=obj.Name
 part=None
 if n.startswith('Metal_M3_stand_rod_'):part='94185A578'
 elif n.startswith('Fastener_PCB_nut_'):part='91828A111'
 elif n.startswith('Fastener_PCB_'):part='91292A833'
 elif n.startswith(('Fastener_tower_','Fastener_cross_')):raise AssertionError('v9 has no tower or crossbar screws: '+n)
 elif n.startswith('Fastener_controller_'):
  part='93625A100' if n.endswith('_nut') else '93475A210' if n.endswith('_washer') else '91292A123'
 elif n.startswith('Fastener_stand_'):
  part='93475A210' if n.endswith('_washer') else '91828A211'
 if part:counts[part]+=1
expected={r['part_number']:int(r['installed_quantity']) for r in csv.DictReader((ROOT/'hardware-shopping-list.csv').open()) if r['part_number']}
assert counts==expected,(counts,expected)
assert sum(counts.values())==58   # 55 until 2026-12-01; the real E7 board uses all four controller holes
# Ordered 2026-11-25: one pack of 100 of each fastener and one 300 mm rod (3 x 90 mm).
ordered={'91292A833':100,'91828A111':100,'91292A123':100,'93625A100':100,'93475A210':100,'91828A211':100,'94185A578':3}
assert set(counts)==set(ordered) and all(counts[k]<=ordered[k] for k in counts),('exceeds the ordered packs',counts)
result={'passed':True,'ordered_2026_11_25':ordered,'within_ordered_packs':True,'unused_ordered_items':[k for k,v in counts.items() if v==0],'physical_rigid_hardware_pieces':sum(counts.values()),'native_assembly_sha256':hashlib.sha256(path.read_bytes()).hexdigest(),'shopping_list_sha256':hashlib.sha256((ROOT/'hardware-shopping-list.csv').read_bytes()).hexdigest(),'installed_counts_by_supplier_part':counts,'qualification':'Nominal DIN solid references; no supplier CAD is claimed. Soft cable ties are not rigid CAD instances.'}
(OUT/'assembly-bom-check.json').write_text(json.dumps(result,indent=2)+'\n')
print('PASS exported assembly BOM:',sum(counts.values()),'rigid physical parts')
