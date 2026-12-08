#!/usr/bin/env python3
"""Build an E7 candidate from preserved E6; promote only after strict DRC review."""
from pathlib import Path
import argparse,hashlib,json,shutil
import pcbnew
ROOT=Path(__file__).resolve().parent.parent
BASE=ROOT/'cad/kicad9-pcb/controller-E6/mic-controller.kicad_pcb'
EXPECTED='5e109b439c1f0b7bce010c81432ef6c5937dec33e8c6750b4a6024ae7dece547'
MOVE_FOOTPRINTS={'F1':(-1,1.5),'D1':(-1,1.5)}
MOVE_VIAS={
 'cec798d0-0f57-41e8-a7b6-ed7918d2e434':(32.25,13.9),
 '529c49ec-3d6b-4c22-b860-b30f022fd2fb':(34.35,16.0),
 '6b4c918e-e661-462f-bcc4-750c86d31177':(24.0,18.5),
 '04eb8f92-98b4-4fd6-8358-e269514f8dae':(23.75,21.25),
 'df935bf3-c303-4a1f-b6c8-7ff67882e8ca':(22.475,23.0),
}
REMOVE={
 # Redundant C18 ground via crowds the new IO18 escape; upper via remains.
 '27cf15d6-6b51-4c7b-af63-cc1e9e2f2fa5',
 # Fuse input connection and old branch/stub to U1 supply.
 '5740e99b-1bab-4021-91c4-4e32fba71995','eebf7043-80df-4a3b-89f6-058af786e584','1afc85ce-4f7a-4500-8287-73a5cbd747e7',
 '8e437c0b-8abe-47cf-a18c-b0e7360fbdda','d5a36695-3c61-4f36-86fd-f0e6b700f8e4',
 # Fuse output trunk and TVS branch.
 '078b3951-c236-4937-8ac8-ade64d4a07ee','46310760-3a0e-471b-a299-7342e54b7fbc','20c2ee04-c6e6-4fa8-a419-16439d499435','ff9e969b-09a5-4277-bb51-a8e7b8eb3679',
 # Simplify the two signal-via escapes.
 '6bdac0c5-dd0d-41e6-9ca7-7efc2edcb07e','8afb609c-8219-45a1-9614-881615fef0fb',
 '06929e16-afc2-4cf6-84c4-1664f628d591','9ea7c7c9-5262-454f-a2e3-17a4a0a9ced9',
}
SHIFT_D1_GND={'8208ff00-e377-44fe-87a6-c14d13bd18c7','8d462eb9-9d05-424a-b077-4a560c43d8fd','a2d130e4-e7db-4617-9cde-1b79a93ab546','c6a8404c-7674-4ba5-b035-dc23f9815100'}
# Explicit route endpoints, layers and widths are recorded for independent review.
ROUTES=[
 ('/USB power/VBUS_RAW','F.Cu',.8,[(17.25,17.2),(21.085,17.2),(22.385,18.5)]),
 ('/USB power/VBUS_RAW','F.Cu',.6,[(22.385,18.5),(24.0,18.5)]),
 ('/USB power/VBUS_RAW','B.Cu',.3,[(24.0,18.5),(24.0,13.437),(20.913,10.35)]),
 ('/USB power/VBUS_FUSED','F.Cu',.8,[(27.615,18.5),(27.615,25.2975),(26.8625,26.05)]),
 ('/USB power/VBUS_FUSED','F.Cu',.8,[(27.615,22.5),(26.5,22.5)]),
 ('Net-(U5-EN)','F.Cu',.2,[(33.52,15),(33.35,15),(32.25,13.9)]),
 ('/ESP32-S3 MCU/SPARE_IO18','F.Cu',.2,[(34.35,16.0),(35.3,16.0),(35.86,15.44),(36.25,15.44)]),
]

def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def vec(xy):return pcbnew.VECTOR2I(*(round(v*1e6) for v in xy))
def describe(t,b):
 d={'uuid':t.m_Uuid.AsString(),'kind':t.GetClass(),'net':t.GetNetname(),'layer':b.GetLayerName(t.GetLayer()),'start_mm':pcbnew.ToMM(t.GetStart()),'end_mm':pcbnew.ToMM(t.GetEnd())}
 d['width_mm']=pcbnew.ToMM(t.GetWidth(pcbnew.F_Cu)) if t.GetClass()=='PCB_VIA' else pcbnew.ToMM(t.GetWidth())
 return d

def build(out):
 assert sha(BASE)==EXPECTED
 out.mkdir(parents=True,exist_ok=True)
 for name in ['mic-controller.kicad_pro','mic-controller.kicad_dru','fp-lib-table']:shutil.copyfile(BASE.parent/name,out/name)
 fp_table=out/'fp-lib-table'
 fp_table.write_text(fp_table.read_text().replace('${KIPRJMOD}/../../footprints',str(ROOT/'cad/footprints')))
 b=pcbnew.LoadBoard(str(BASE));inventory={t.m_Uuid.AsString():t for t in b.GetTracks()}
 assert REMOVE<=inventory.keys() and SHIFT_D1_GND<=inventory.keys()
 changes={'revision':'Controller E7 / unchanged microphone D1','baseline_board_sha256':EXPECTED,'footprint_moves':[],'via_moves':[],'removed_tracks':[],'changed_tracks':[],'added_tracks':[],'controlled_widths':'Inherited E5 widths; fresh manufacturer calculation required'}
 for f in b.GetFootprints():
  if f.GetReference() in MOVE_FOOTPRINTS:
   old=pcbnew.ToMM(f.GetPosition());delta=MOVE_FOOTPRINTS[f.GetReference()];new=tuple(a+d for a,d in zip(old,delta));f.SetPosition(vec(new))
   changes['footprint_moves'].append({'ref':f.GetReference(),'old_mm':old,'new_mm':new,'delta_mm':delta,'rotation_deg':f.GetOrientationDegrees()})
 for uid,pos in MOVE_VIAS.items():
  via=inventory[uid];old=describe(via,b);via.SetPosition(vec(pos));changes['via_moves'].append({'before':old,'after':describe(via,b)})
 for uid in REMOVE:
  t=inventory[uid];changes['removed_tracks'].append(describe(t,b));b.Remove(t)
 for uid in SHIFT_D1_GND:
  t=inventory[uid];old=describe(t,b)
  t.SetStart(t.GetStart()+vec((-1,1.5)));t.SetEnd(t.GetEnd()+vec((-1,1.5)))
  changes['changed_tracks'].append({'before':old,'after':describe(t,b)})
 # Move EN bottom escape without backtracking: vertical, 45-degree arrival,
 # followed by its existing 45-degree line toward the reset switch.
 updates={
  '9760105d-1b07-4342-a665-04524398716d':((31.8,4.655),(31.8,13.45)),
  '84ac299d-25e1-4019-999f-353188e19288':((31.8,13.45),(32.25,13.9)),
  '27156754-9a0d-4842-b427-3615b8a00a52':((32.25,13.9),(29,17.15)),
  'a688953d-e424-41da-90c4-39eb159c4975':((29,17.15),(29,38.85)),
  '64ea773d-04b1-422f-9d87-c4cba0f6d06e':((34.35,25.5),(34.35,16.0)),
 }
 for uid,(a,z) in updates.items():
  t=inventory[uid];old=describe(t,b);t.SetStart(vec(a));t.SetEnd(vec(z));changes['changed_tracks'].append({'before':old,'after':describe(t,b)})
 netcodes={n.GetNetname():n.GetNetCode() for n in b.GetNetInfo().NetsByNetcode().values()}
 for name,layer,width,points in ROUTES:
  for a,z in zip(points,points[1:]):
   t=pcbnew.PCB_TRACK(b);t.SetNetCode(netcodes[name]);t.SetLayer(b.GetLayerID(layer));t.SetStart(vec(a));t.SetEnd(vec(z));t.SetWidth(pcbnew.FromMM(width));b.Add(t);changes['added_tracks'].append(describe(t,b))
 from style_controller_e7 import clean
 exclude_file=out/'style-exclude.json'
 style=clean(b,json.loads(exclude_file.read_text()) if exclude_file.exists() else [])
 (out/'trace-style.json').write_text(json.dumps(style,indent=2)+'\n')
 # Clear the shifted TVS courtyard/silk while keeping the regulator label legible.
 for d in b.GetDrawings():
  if hasattr(d,'GetText') and d.GetText()=='NFC ARRAY E6':d.SetText('NFC ARRAY E7')
  if hasattr(d,'GetText') and d.GetText()=='U26':d.SetPosition(vec((31.1,25.0)))
 # Record the complete delta rather than intermediate edits.
 baseline=pcbnew.LoadBoard(str(BASE));previous={t.m_Uuid.AsString():describe(t,baseline) for t in baseline.GetTracks()};current={t.m_Uuid.AsString():describe(t,b) for t in b.GetTracks()}
 changes['removed_tracks']=[v for k,v in previous.items() if k not in current]
 changes['added_tracks']=[v for k,v in current.items() if k not in previous]
 changes['changed_tracks']=[{'before':v,'after':current[k]} for k,v in previous.items() if k in current and v!=current[k]]
 inherited=json.loads((ROOT/'review/controller-E6/design-changes.json').read_text())
 for key in ['top_copper_pour_keepout_polygon_mm','launch_pour_keepout_polygon_mm','added_ground_bond','main_top_usb_normal_center_pitch_mm','main_top_usb_edge_gap_mm','main_bottom_usb_normal_center_pitch_mm','main_bottom_usb_edge_gap_mm']:changes[key]=inherited[key]
 b.BuildConnectivity();assert pcbnew.ZONE_FILLER(b).Fill(b.Zones())
 target=out/BASE.name;pcbnew.SaveBoard(str(target),b);changes['board_sha256']=sha(target)
 (out/'design-changes.json').write_text(json.dumps(changes,indent=2)+'\n')
 print(json.dumps({'candidate':str(target),'sha256':sha(target),'moved_footprints':changes['footprint_moves'],'moved_vias':len(changes['via_moves'])}))

def promote(out):
 target=out/BASE.name;drc=json.loads((out/'drc.json').read_text());assert not drc['violations'] and not drc['unconnected_items']
 changes=json.loads((out/'design-changes.json').read_text());assert sha(target)==changes['board_sha256'] and sha(BASE)==EXPECTED
 dests=[ROOT/'cad/native/controller-E7',ROOT/'cad/kicad9-pcb/controller-E7'];assert all(not p.exists() for p in dests)
 for dest in dests:
  dest.mkdir()
  for src in dest.with_name('controller-E6').iterdir():
   if src.is_file() and src.name!='export-comparison.json' and src.suffix!='.kicad_prl':shutil.copyfile(src,dest/src.name)
  for sch in dest.glob('*.kicad_sch'):sch.write_text(sch.read_text().replace('(rev "E6")','(rev "E7")').replace('Controller E6 / module D1','Controller E7 / module D1'))
  shutil.copyfile(target,dest/target.name)
 review=ROOT/'review/controller-E7';review.mkdir()
 for name in ['impedance-template.xlsx','path-queries.json','supplier-response.txt']:shutil.copyfile(ROOT/'review/controller-E6'/name,review/name)
 for name in ['design-changes.json','drc.json','trace-style.json']:shutil.copyfile(out/name,review/name)
 print('Promoted reviewed candidate to E7 source; E6 untouched.')
if __name__=='__main__':
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--output',type=Path,default=Path('/tmp/controller-e7-candidate'));p.add_argument('--promote',action='store_true');a=p.parse_args()
 promote(a.output) if a.promote else build(a.output)
