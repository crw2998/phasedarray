#!/usr/bin/env python3
"""Verify local datasheet links actually resolve in the frozen A4 project."""
from pathlib import Path
import hashlib,json
from sexpr import parse,children
ROOT=Path(__file__).resolve().parents[1];HW=ROOT/'hardware'
expected='${KIPRJMOD}/../battery/FLY-502728-390-C5154896.pdf'
checked=[]
for sheet in HW.glob('*.kicad_sch'):
 for s in children(parse(sheet.read_text()),'symbol'):
  p={str(x[1]):str(x[2]) for x in children(s,'property')};link=p.get('Datasheet','')
  if not link.startswith('${KIPRJMOD}/'):continue
  path=(HW/link.removeprefix('${KIPRJMOD}/')).resolve()
  assert path.is_file(),(p['Reference'],'Missing local datasheet',path)
  assert path.read_bytes().startswith(b'%PDF'),(p['Reference'],'Not an archived PDF')
  checked.append(dict(reference=p['Reference'],link=link,sha256=hashlib.sha256(path.read_bytes()).hexdigest()))
assert len(checked)==1 and checked[0]['reference']=='BT1' and checked[0]['link']==expected
for source in ['src/main.rs','add_wired_battery.py']:
 assert expected in (ROOT/'generator'/source).read_text(),source
report=dict(passed=True,local_datasheets=checked,generator_metadata_matches=True)
(ROOT/'review/metadata-source-check.json').write_text(json.dumps(report,indent=2)+'\n');print(json.dumps(report,indent=2))
