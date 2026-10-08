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
from shapely.affinity import scale

import os
REVISION = os.environ.get('CONTROLLER_REVISION', 'E5')
assert REVISION in ('E5','E6','E7')
ROOT = Path(__file__).resolve().parent.parent
REVIEW = ROOT/(f'review/controller-{REVISION}')
FILES = ROOT/(f'jlcpcb/{REVISION}-D1/controller')
path = FILES/'fabrication/mic-controller-F_Cu.gtl'
window = box(21, -20, 36, -8) if REVISION in ('E6','E7') else box(25,-20,36,-9)
ordered = []
clear = 0
for obj in GerberFile.open(path).objects:
    for primitive in obj.to_primitives(unit=MM):
        arc = primitive if isinstance(primitive,ArcPoly) else primitive.to_arc_poly()
        poly = Polygon(arc.approximate_arcs(max_error=.0001).outline)
        if not poly.is_valid:
            poly = poly.buffer(0)
        if not poly.intersects(window):
            continue
        ordered.append((poly, primitive.polarity_dark))
        if not primitive.polarity_dark:
            clear += 1
# Honor primitive drawing order, including any clear-polarity overpainting.
if REVISION=='E5':assert clear == 0
plotted = Polygon()
for shape,dark in ordered:
    plotted=plotted.union(shape) if dark else plotted.difference(shape)
copper = scale(plotted, yfact=-1, origin=(0,0))
interior = Polygon([(26.353949,11.45),(34.153949,19.25),(34.68,17.98),(26.25,9.55)])
interior = interior.buffer(-(.18288/2+.025)).intersection(box(26.6,9,33.9,20))
residual = copper.intersection(interior).area
assert residual < 1e-7, residual
report = {'file':str(path.relative_to(ROOT)), 'sha256':hashlib.sha256(path.read_bytes()).hexdigest(),
          'interpair_screen_polygon_mm':list(interior.exterior.coords),
          'screened_gap_area_mm2':interior.area, 'copper_area_in_gap_mm2':residual,
          'local_clear_primitives':clear, 'passed':True,
          'scope':'Main uniform top USB diagonal only; excludes pad, protection and via launches.'}
if REVISION in ('E6','E7'):
    from shapely.geometry import LineString
    launch=box(23.62,9.55+.18288/2+.025,24.19,11.45-.18288/2-.025)
    launch_residual=copper.intersection(launch).area
    assert launch_residual<1e-7, launch_residual
    bond=LineString([(22.1375,10.5),(23.237,10.4)])
    assert copper.buffer(.0002).covers(bond.buffer(.249)), 'Plotted ESD ground bond is not continuous at declared width'
    report.update(launch_screen_polygon_mm=list(launch.exterior.coords),launch_copper_area_in_gap_mm2=launch_residual,plotted_ground_bond_continuous=True,scope='Main diagonal and U1-to-resistor excess-pour gap; explicit ESD GND bond retained and verified in plotted copper.')
(REVIEW/'gerber-gap-check.json').write_text(json.dumps(report,indent=2)+'\n')

folder = FILES/'impedance'
rows = list(csv.reader((folder/(f'Required_impedance_control_{REVISION}.csv')).open()))
with zipfile.ZipFile(folder/(f'Required_impedance_control_{REVISION}.xlsx')) as archive:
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
                   [folder/(f'Required_impedance_control_{REVISION}.csv'),folder/(f'Required_impedance_control_{REVISION}.xlsx')]},
    'new_order_ids':'Unassigned; no cancelled-order ID used'},indent=2)+'\n')
print('Actual exported USB gap is clear; CSV and XLSX headers and all cells match.')
