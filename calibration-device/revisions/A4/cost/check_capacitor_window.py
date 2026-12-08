#!/usr/bin/env python3
"""Screen final A4 capacitance at voltage corners using archived typical curves.

The allowances are an engineering screen, not a guaranteed production minimum.
"""
import csv
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
BOM = ROOT.parent / 'exports/bom.csv'


def interpolation(points, voltage):
    for (a, x), (b, y) in zip(points, points[1:]):
        if a <= voltage <= b:
            return x + (y - x) * (voltage - a) / (b - a)
    raise ValueError(('Curve does not cover voltage', voltage))


def screen(file, nominal_uF, tolerance_factor, voltage):
    data = json.loads(file.read_text())
    percent = interpolation(data.get('points', data.get('data_x_v_y_percent')), voltage)
    typical = nominal_uF * (1 + percent / 100)
    return dict(voltage_V=voltage, bias_percent=percent, typical_uF=typical,
                screened_uF=typical * tolerance_factor * .85 * .9,
                source=str(file.relative_to(ROOT)),
                source_sha256=hashlib.sha256(file.read_bytes()).hexdigest())


parts = {row['reference']: row for row in csv.DictReader(BOM.open())}
for reference in ['C2', 'C3', 'C4', 'C5', 'C6', 'C8', 'C21']:
    assert parts[reference]['manufacturer_part'] == 'CL21A226MAQNNNE'
    assert parts[reference]['footprint'] == 'Capacitor_SMD:C_0805_2012Metric'
assert parts['C1']['manufacturer_part'] == 'CL05A475MO5NUNC'
assert parts['C7']['manufacturer_part'] == 'CL05A105KA5NQNC'

curve = ROOT / 'datasheets/samsung-CL21A226MAQNNN-dcbias.json'
sys_max = 4.24 + .270  # BQ24072T maximum BAT regulation + OUT tracking offset.
rail_max = 3.40       # Qualified operating allocation; static FB max is 3.39013 V.
bulk_sys = screen(curve, 22, .8, sys_max)
bulk_out = screen(curve, 22, .8, rail_max)
mo5 = ROOT / 'datasheets/samsung-CL05A475MO5NUNC-characteristics.json'
input_4u7 = screen(mo5, 4.7, .8, 5.479)
input_1u = screen(ROOT / 'datasheets/samsung-CL05A105KA5NQN-dcbias.json', 1, .9, 5.479)
checks = {
    'U2_input_C1_C7': dict(screened_uF=input_4u7['screened_uF'] + input_1u['screened_uF'],
                          criterion_uF=1.0, basis='TI IN bypass lower guidance'),
    'U2_BAT_and_OUT_each': dict(screened_uF=bulk_sys['screened_uF'], criterion_uF=4.7,
                               basis='Engineering effective-capacitance screen against TI 4.7uF bypass guidance'),
    'U3_input_C4': dict(screened_uF=bulk_sys['screened_uF'], criterion_uF=4.2,
                        basis='TI effective input-capacitance minimum'),
    'U3_output_C5_C6': dict(screened_uF=2 * bulk_out['screened_uF'], criterion_uF=10.4,
                           basis='TI effective output-capacitance minimum'),
    'U4_bulk_C8_C21': dict(screened_uF=2 * bulk_sys['screened_uF'], criterion_uF=10.0,
                          basis='Engineering effective-capacitance screen against ADI 10uF application bypass guidance'),
}
for result in checks.values():
    result['screen_pass'] = result['screened_uF'] >= result['criterion_uF']
    assert result['screen_pass'], result
report = dict(
    conditional_engineering_screen_pass=True,
    bom_sha256=hashlib.sha256(BOM.read_bytes()).hexdigest(),
    voltage_bounds=dict(SYS_max_V=sys_max, SYS_bound_basis='BAT4.24V + OUT offset270mV; not nominal4.425V',
                        rail_max_V=rail_max, VBUS_screen_V=5.479),
    factors=dict(initial_tolerance_bulk=.8, initial_tolerance_1u=.9,
                 temperature=.85, extra_engineering_aging=.9),
    evaluated_parts=dict(bulk_at_SYS_max=bulk_sys, bulk_at_rail_max=bulk_out,
                         charger_input_4u7=input_4u7, charger_input_1u=input_1u),
    checks=checks,
    limitations=['Manufacturer bias curves are typical, not guaranteed population minima.',
                 'Multiplying tolerance, temperature and aging allowances is a design screen, not a statistical or guaranteed PVT bound.',
                 'Validate actual supply startup, stability, ripple and transients; 3.40V rail transient ceiling requires measurement.'])
(ROOT / 'capacitor-window.json').write_text(json.dumps(report, indent=2) + '\n')
print(json.dumps({name: result['screened_uF'] for name, result in checks.items()}, indent=2))
