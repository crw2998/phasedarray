#!/usr/bin/env python3
"""Make a supplier clarification accepting JLC's datasheet-based ESP stencil.

Read-only CAD operation. Requires pcbnew, pymupdf and shapely.
"""
import csv
import hashlib
import json
from pathlib import Path
import shutil
import sys
import zipfile
import pcbnew
import pymupdf
from shapely.geometry import box

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT/'review/order-E7-2026-10-12-manufacturing'
BOARD = ROOT/'cad/kicad9-pcb/controller-E7/mic-controller.kicad_pcb'
EXPECTED = '364307e33fc007aa36418acc8b6bf958a1db51c36a82d9edc0e1bad65df0c681'
sys.path.insert(0, str(ROOT/'review/microphone-production-2026-10-09/tools'))
import camgeo as cg

def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def mm(v): return tuple(pcbnew.ToMM(v))

def main():
    assert sha(BOARD) == EXPECTED
    OUT.mkdir(exist_ok=True)
    board = pcbnew.LoadBoard(str(BOARD))
    fps = {f.GetReference(): f for f in board.GetFootprints()}
    u5 = fps['U5']
    holes = sorted(mm(p.GetPosition()) for p in u5.Pads()
                   if p.GetNumber() == '41' and p.GetDrillSize().x)
    assert len(holes) == 12
    central = next(p for p in u5.Pads() if p.GetNumber() == '41' and mm(p.GetSize()) == (3.9,3.9))
    assert mm(central.GetPosition()) == (43.5,10.46)
    gerbers = ROOT/'jlcpcb/E7-D1/controller/fabrication'
    region = box(41.55,-12.41,45.45,-8.51)
    bottom_mask = cg.paint(cg.read_gerber(gerbers/'mic-controller-B_Mask.gbs')[0])
    assert bottom_mask.intersection(region).area < 1e-9
    top_mask = cg.paint(cg.read_gerber(gerbers/'mic-controller-F_Mask.gts')[0])
    assert top_mask.intersection(region).symmetric_difference(region).area < 1e-9
    with (OUT/'U5-PCB-geometry.csv').open('w',newline='') as stream:
        writer=csv.writer(stream,lineterminator='\n')
        writer.writerow(['Feature','X_mm_CAD_top_view','Y_mm_CAD_top_view','width_mm','height_mm','note'])
        writer.writerow(['EP copper/mask center',43.5,10.46,3.9,3.9,'PCB geometry only; JLC selects stencil apertures'])
        for i,(x,y) in enumerate(holes,1): writer.writerow([f'thermal hole {i}',x,y,.2,.2,'plated PCB hole; bottom masked; confirm filled/capped treatment'])
    doc=pymupdf.open()
    blue=(.05,.36,.68); grey=(.87,.91,.94); red=(.75,.15,.12); ink=(.1,.14,.18)
    def page(title, subtitle):
        p=doc.new_page(width=595,height=842)
        p.insert_text((40,42),title,fontsize=17,color=ink)
        p.insert_text((40,62),subtitle,fontsize=10,color=ink)
        p.insert_text((40,816),'Clarification V2 | E7 / SMT026100864536 / Y4-6756809A | 12 October 2026',fontsize=8)
        return p
    def text(p,x,y,t,size=10): p.insert_text((x,y),t,fontsize=size,color=ink)
    def lines(p,x,y,items,size=10,step=16):
        for item in items: text(p,x,y,item,size); y+=step
    p=page('U5 PCB geometry and stencil acceptance','PCB dimensions in mm. Top view, X right / Y down. JLC selects stencil apertures.')
    x0,y0,s=92,130,75
    xy=lambda x,y:pymupdf.Point(x0+(x-41.55)*s,y0+(y-8.51)*s)
    p.draw_rect(pymupdf.Rect(xy(41.55,8.51),xy(45.45,12.41)),color=ink,fill=grey,width=.7)
    for x,y in holes:
        p.draw_circle(xy(x,y),.1*s,color=red,fill=(1,1,1),width=1)
    def dim(a,b,label):
        p.draw_line(a,b,color=ink,width=.6)
        for v in [a,b]: p.draw_line(v+pymupdf.Point(0,-4),v+pymupdf.Point(0,4),color=ink,width=.6)
        text(p,(a.x+b.x)/2-20,a.y-6,label,10)
    dim(pymupdf.Point(x0,110),pymupdf.Point(x0+3.9*s,110),'3.90 copper')
    lines(p,410,145,['Grey: PCB copper','3.90 x 3.90 land','and F.Mask opening','','Red: 12 plated holes','finished dia. 0.20','B.Mask closed','','PCB geometry only.','No stencil dimensions','are prescribed here.'],9,16)
    lines(p,40,460,[
        'We accept JLCPCB\'s datasheet-based ESP32-S3-WROOM-1 stencil approach.',
        'No custom stencil aperture pattern is required from us for U5.',
        'JLC may choose U5 apertures, reductions, stencil thickness and paste volume',
        'using the module datasheet, actual E7 land geometry and its assembly process.',
        'The submitted U5 F.Paste windows are reference geometry, not a requirement',
        'to reproduce those exact dimensions. This supersedes the V1 stencil request',
        'and the earlier instruction to preserve ESP paste windows without changes.',
        'Account for the continuous central copper land and thermal holes shown above.',
        'Use appropriate EP paste volume to avoid lifting the module/perimeter joints.',
        'EP center: board X=43.500, Y=10.460. Copper and hole positions stay unchanged.',
        'PCB order uses epoxy-filled/capped vias. Please confirm the 12 EP thermal holes',
        'are included in that fabrication treatment; they are listed in the PTH drill file.',
        'Keep bottom-side solder mask closed over these holes. Top EP mask is open.',
        'Stencil acceptance does not authorize PCB copper, drill or mask changes.'
    ],10,18)
    p=page('Assembly scope and placement checks','Five controller PCBs fabricated; two populated on top; three remaining bare.')
    lines(p,40,100,[
        'Populate exactly the submitted 111-reference SMT BOM/CPL on each of two boards.',
        'One lead-free top-side reflow; follow ESP MSL3 handling and the module reflow profile.',
        'Use no-clean materials; no liquid board washing, ultrasonic cleaning or coating.',
        'U24 BMP388: keep vent unobstructed; no flux/liquid/adhesive/coating in the vent.',
        'Project target: measured sensor solder standoff >=0.050 mm; Bosch minimum 0.020 mm.',
        'Confirm feasibility and quote any extra measurement or process service first.',
        'J14-J21 RJ45 sockets and J3 GPIO header are excluded: customer fits them later.',
        'No firmware programming or board-level functional test is requested.',
        'Finish with supported depaneling, normal assembly inspection and ESD packaging.'
    ],10,19)
    text(p,40,305,'J1 USB-C: reflow signal lands, then solder/inspect four shield tabs',12)
    j1=fps['J1']; shell=[pad for pad in j1.Pads() if pad.GetNumber()=='S1']
    assert len(shell)==4 and all(not pad.IsOnLayer(pcbnew.F_Paste) for pad in shell)
    sx,sy,scale=70,335,15
    tx=lambda x,y:pymupdf.Point(sx+(x-8)*scale,sy+(y-1.2)*scale)
    for pad in j1.Pads():
        if not pad.GetNumber():continue
        x,y=mm(pad.GetPosition()); w,h=mm(pad.GetSize())
        p.draw_rect(pymupdf.Rect(tx(x-w/2,y-h/2),tx(x+w/2,y+h/2)),
                    color=red if pad.GetNumber()=='S1' else blue,
                    fill=grey if pad.GetNumber()=='S1' else blue,width=.8)
    lines(p,260,345,['Shield-slot centers, CAD top view:',
                       'X=8.675 / 17.325', 'Y=2.110 / 6.290',
                       'No stencil paste on these slots.',
                       'Complete all four barrel/tab joints',
                       'after reflow, with inspection.'],10,18)
    text(p,40,475,'F1 / D1: use the revised E7 locations and diode polarity',12)
    lines(p,40,500,[
        'F1: CAD X=25.000, Y=18.500. Supplier CPL X=25.000, Y=-18.500, rot=0 deg.',
        'D1: CAD X=25.050, Y=22.500. Supplier CPL X=25.050, Y=-22.500, rot=180 deg.',
        'D1 cathode / pad 1 (banded end) is at CAD (26.500,22.500), on VBUS_FUSED.',
        'D1 anode / pad 2 is at CAD (23.600,22.500), on GND. Band faces board +X.',
        'F1 is nonpolar. Preserve the E7 positions, not those of the previous controller order.',
        'U5 supplier placement uses (45.000,-11.626731) mm at 0 deg. Its supplier origin',
        'differs from the CAD footprint origin (45.000,+8.000); do not replace the CPL datum.',
        'The attached coordinates use CAD top-view +Y down; they are not a new CPL.'
    ],10,19)
    text(p,40,685,'Production hold and service confirmation',12)
    lines(p,40,710,[
        'Return final DFM placement/polarity files for review before production.',
        'Confirm Parts Placement was already selected in the submitted order.',
        'If a separate DFM service/add-on is needed, identify it and quote the fee first.',
        'Manual approval remains required. This drawing does not authorize production.',
        'All existing PCB impedance/CAM approvals remain separate requirements.'
    ],10,17)
    doc.save(OUT/'E7-assembly-clarification.pdf')
    for i,p in enumerate(doc): p.get_pixmap(matrix=pymupdf.Matrix(1.5,1.5)).save(OUT/f'drawing-page-{i+1}.png')
    for name in ['mic-controller-F_Mask.gts','mic-controller-B_Mask.gbs']:
        shutil.copyfile(gerbers/name,OUT/name)
    (OUT/'ATTACHMENT-README.txt').write_text('V2 engineering clarification for SMT026100864536 / controller E7.\n'
        'Supersedes V1 and the earlier instruction to preserve the exact ESP paste windows.\n'
        'We accept JLCPCB\'s datasheet-based U5 ESP stencil approach; no custom U5 pattern is required.\n'
        'JLC may adapt U5 apertures/reductions and paste volume to the actual PCB geometry.\n'
        'The two mask Gerbers are exact submitted E7 layers, for PCB reference only.\n'
        'Do not upload this partial set as a replacement PCB fabrication archive.\n'
        'The PDF and CSV identify existing PCB copper/holes/masking, not mandatory paste apertures.\n'
        'Via treatment, assembly scope, sensor precautions and manual DFM approval remain required.\n'
        'No PCB design, BOM or CPL change; no final DFM or production approval.\n')
    bundle=OUT/'E7-manufacturing-clarification-v2.zip'
    names=['E7-assembly-clarification.pdf','U5-PCB-geometry.csv','ATTACHMENT-README.txt',
           'mic-controller-F_Mask.gts','mic-controller-B_Mask.gbs']
    with zipfile.ZipFile(bundle,'w',zipfile.ZIP_DEFLATED) as archive:
        for name in names: archive.write(OUT/name,name)
    with zipfile.ZipFile(bundle) as archive: assert archive.testzip() is None
    # Keep the previously shared download path current too.
    shutil.copyfile(bundle,OUT/'E7-manufacturing-clarification.zip')
    manifest={'board_sha256':EXPECTED,'source_board_unchanged':sha(BOARD)==EXPECTED,
              'clarification_revision':'V2','ESP_stencil_policy':'Accept JLC datasheet-based approach',
              'exact_submitted_U5_paste_windows_required':False,'thermal_holes':len(holes),
              'bottom_mask_has_no_EP_opening':True,'source_files':{name:sha(OUT/name) for name in names},
              'bundle_sha256':sha(bundle),'sent':False,'production_approved':False}
    (OUT/'attachment-manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
    print(json.dumps({'PDF':str(OUT/'E7-assembly-clarification.pdf'),'bundle':str(bundle),
                      'board_unchanged':sha(BOARD)==EXPECTED},indent=2))

if __name__=='__main__':main()
