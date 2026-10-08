#!/usr/bin/env python3
"""Check the actual plotted USB gap and equivalence of the two impedance tables."""
from pathlib import Path
import csv
import hashlib
import json
import xml.etree.ElementTree as ET
import zipfile
from gerbonara import GerberFile
from gerbonara.utils import MM
from gerbonara.graphic_primitives import ArcPoly
from shapely.geometry import Polygon, box
from shapely.ops import unary_union
from shapely.affinity import scale

ROOT = Path(__file__).resolve().parent.parent
REVIEW = ROOT/'review/controller-E5'
FILES = ROOT/'jlcpcb/E5-D1/controller'
path = FILES/'fabrication/mic-controller-F_Cu.gtl'
window = box(25, -20, 36, -9)
shapes = []
clear = 0
for obj in GerberFile.open(path).objects:
    for primitive in obj.to_primitives(unit=MM):
        arc = primitive if isinstance(primitive,ArcPoly) else primitive.to_arc_poly()
        poly = Polygon(arc.approximate_arcs(max_error=.0001).outline)
        if not poly.is_valid:
            poly = poly.buffer(0)
        if not poly.intersects(window):
            continue
        if not primitive.polarity_dark:
            clear += 1
        else:
            shapes.append(poly)
# Reject a clear/dark overpainting case rather than silently assuming union.
assert clear == 0
copper = scale(unary_union(shapes), yfact=-1, origin=(0,0))
interior = Polygon([(26.353949,11.45),(34.153949,19.25),(34.68,17.98),(26.25,9.55)])
interior = interior.buffer(-(.18288/2+.025)).intersection(box(26.6,9,33.9,20))
residual = copper.intersection(interior).area
assert residual < 1e-7, residual
report = {'file':str(path.relative_to(ROOT)), 'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),
          'interpair_screen_polygon_mm':list(interior.exterior.coords),
          'screened_gap_area_mm2':interior.area, 'copper_area_in_gap_mm2':residual,
          'local_clear_primitives':clear, 'passed':True,
          'scope':'Main uniform top USB diagonal only; excludes pad, protection and via launches.'}
(REVIEW/'gerber-gap-check.json').write_text(json.dumps(report,indent=2)+'\n')

folder = FILES/'impedance'
rows = list(csv.reader((folder/'Required_impedance_control_E5.csv').open()))
with zipfile.ZipFile(folder/'Required_impedance_control_E5.xlsx') as archive:
    q = lambda name:'{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'+name
    xml = ET.fromstring(archive.read('xl/worksheets/sheet1.xml'))
    sheet = []
    for row in xml.find(q('sheetData')):
        cells = []
        for cell in row:
            cells.append(cell.find(q('is')).find(q('t')).text if cell.get('t')=='inlineStr'
                         else cell.find(q('v')).text)
        sheet.append(cells)
    assert len(sheet) == len(rows)
    for row, cells in zip(rows,sheet):
        assert len(row) == len(cells)
        for a,b in zip(row,cells):
            try:
                assert abs(float(a)-float(b)) < 1e-9
            except ValueError:
                assert a == b, (a,b)
(REVIEW/'impedance-document-check.json').write_text(json.dumps({
    'all_csv_xlsx_cells_equal':True, 'calculation_rows':len(rows)-1,
    'file_sha256':{p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in
                   [folder/'Required_impedance_control_E5.csv',folder/'Required_impedance_control_E5.xlsx']},
    'new_order_ids':'Unassigned; no cancelled-order ID used'},indent=2)+'\n')
print('Actual exported USB gap is clear; CSV and XLSX headers and all cells match.')
