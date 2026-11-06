#!/usr/bin/env python3
"""Export bare-PCB fabrication files from the proven native-compatible check copy."""
from pathlib import Path
import subprocess,json,hashlib,shutil
root=Path(__file__).resolve().parents[1];src=root/'hardware/cal-source-a3.kicad_pcb';native=root/'review/native9/cal-source-a3.kicad_pcb';out=root/'manufacturing';gerber=out/'gerbers';gerber.mkdir(parents=True,exist_ok=True)
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
drc=json.loads((root/'review/native9/pcb-drc.json').read_text());assert not drc['unconnected_items']and all(v['severity']=='warning'and v['type']=='lib_footprint_mismatch'for v in drc['violations'])
assert json.loads((root/'review/native9/board-equivalence.json').read_text())['equal']
# Always recreate/prove the native copy from the authoritative final board first.
subprocess.run(['python3',str(root/'layout/convert_board_native9.py')],check=True)
subprocess.run(['kicad-cli','pcb','export','gerbers','--output',str(gerber)+'/', '--layers','F.Cu,In1.Cu,In2.Cu,B.Cu,F.Paste,B.Paste,F.Silkscreen,B.Silkscreen,F.Mask,B.Mask,Edge.Cuts',str(native)],check=True)
subprocess.run(['kicad-cli','pcb','export','drill','--output',str(gerber)+'/', '--format','excellon','--excellon-units','mm','--excellon-separate-th','--generate-map','--map-format','svg',str(native)],check=True)
files=[p for p in gerber.iterdir()if p.is_file()];assert len(files)>=14,len(files)
readme='''A3 calibration speaker — bare-PCB fabrication files\n\n33 x 48 mm, nominal 1.6 mm, four copper layers, standard FR-4.\nPlanned construction: JLC04161H-7628 (see docs/pcb-layout.md).\nAll purchased SMT components are on the bottom; front test pads have no paste.\nVias are tented on both sides. USB uses a short planning-geometry FS link;\nthis package does not request or certify controlled impedance.\nThe radio module intentionally overhangs the PCB top edge 5.4 mm after assembly;\nleave assembly/panel tooling clearance. No special PCB edge fabrication is implied.\n\nThis is NOT a PCBA order package. No supplier-verified CPL is included.\nVerify supplier package origins/rotations and assembled-model preview separately\nbefore ordering assembly. The factory-wired battery plugs into J2; the NTC and speaker are handwired.
See the assembly instructions for polarity and strain relief.\n'''
(out/'README.txt').write_text(readme)
manifest=dict(authoritative_board_sha256=sha(src),native_board_sha256=sha(native),native_kicad='9.0.2',physical_equivalence_report='../review/native9/board-equivalence.json',native_drc_report='../review/native9/pcb-drc.json',files={str(p.relative_to(out)):dict(bytes=p.stat().st_size,sha256=sha(p))for p in sorted(files)},scope='Bare-PCB fabrication only; no supplier CPL or production approval.')
(out/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n');print('Exported',len(files),'fabrication and drill-map files')
