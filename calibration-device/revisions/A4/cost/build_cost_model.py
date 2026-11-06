#!/usr/bin/env python3
"""Price A4's BOM and post-reflow harness from saved public JLC API responses.

No purchases or reservations. Stock shortages remain visible in volume scenarios.
Manual processing and shipping require a quote; their costs are not assumed zero.
"""
import csv
import hashlib
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CATALOG = ROOT / 'catalog-live-2026-11-06'
BOM = ROOT.parent / 'exports/bom.csv'


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def lookup(code, mpn=None):
    data = json.loads((CATALOG / (code + '.json')).read_text())
    matches = [p for p in (data.get('data', {}).get('componentPageInfo') or {}).get('list', [])
               if p['componentCode'] == code]
    assert len(matches) == 1, ('Exact catalog code missing or duplicated', code)
    part = matches[0]
    assert mpn is None or part['componentModelEn'] == mpn, ('Exact MPN mismatch', code, mpn)
    return part


def priced_line(part, need, references, process):
    reel = part.get('encapsulationNumber') or 0
    extra = math.floor(max(0, need - reel) * .002) if reel else 0
    charged = max(need + (part.get('lossNumber') or 0) + extra, part.get('leastPatchNumber') or 0)
    price = next(t['productPrice'] for t in part['componentPrices']
                 if t['startNumber'] <= charged and (t['endNumber'] == -1 or t['endNumber'] >= charged))
    available = part.get('canPresaleNumber') or 0
    return dict(code=part['componentCode'], mpn=part['componentModelEn'], references=references,
                process=process, needed=need, charged_quantity=charged,
                api_fixed_attrition=part.get('lossNumber'), api_assembly_minimum=part.get('leastPatchNumber'),
                private_purchase_minimum=part.get('minPurchaseNum'),
                presale_purchase_minimum=part.get('preMinPurchaseNum'),
                unit_price=price, total=round(charged * price, 4), fitted_value=round(need * price, 4),
                available=available, stock_covered=charged <= available, shortage=max(0, charged - available),
                manual_process_quantity_rule_confirmed=False if process != 'SMT bottom' else None)


with BOM.open(newline='') as handle:
    rows = list(csv.DictReader(handle))
smt = [r for r in rows if r['assembly'].startswith('SMT')]
hand = [r for r in rows if not r['assembly'].startswith('SMT')]
groups = {}
for row in smt:
    groups.setdefault(row['lcsc'], []).append(row)
checked_bom = json.loads((ROOT.parent / 'review/bom-check.json').read_text())
assert (len(rows), len(smt), len(groups)) == (checked_bom['schematic_parts'], checked_bom['smt_placements'], checked_bom['distinct_smt_mpns'])
assert len(smt) > 0 and all(r['footprint'] for r in smt)
assert {r['reference'] for r in hand} == {'BT1', 'J3', 'LS1'}
battery_row = next(r for r in hand if r['reference'] == 'BT1')
assert battery_row['manufacturer_part'] == 'FLY.502728.390' and battery_row['lcsc'] == 'C5154896'
assert battery_row['footprint'] == '', 'Battery is post-reflow, not an SMT placement'

KEYS = ['componentCode', 'componentModelEn', 'componentBrandEn', 'componentSpecificationEn',
        'componentLibraryType', 'preferredComponentFlag', 'stockCount', 'canPresaleNumber',
        'leastPatchNumber', 'lossNumber', 'encapsulationNumber', 'minPurchaseNum', 'preMinPurchaseNum',
        'componentPrices', 'dataManualOfficialLink', 'dataManualUrl', 'urlSuffix']
selected, raw_smt = [], []
for code, members in groups.items():
    part = lookup(code, members[0]['manufacturer_part'])
    assert all(r['manufacturer_part'] == part['componentModelEn'] for r in members)
    raw_smt.append((part, members))
    selected.append(dict(function=' / '.join(dict.fromkeys(r['value'] for r in members)),
                         references=','.join(r['reference'] for r in members), quantity_per_board=len(members),
                         assembly='SMT bottom', footprint=members[0]['footprint'],
                         status='Exact MPN and C-code matched to A4 BOM and live snapshot',
                         **{k: part.get(k) for k in KEYS}))
(ROOT / 'selected-parts.json').write_text(json.dumps(selected, indent=2) + '\n')
with (ROOT / 'selected-parts.csv').open('w', newline='') as handle:
    writer = csv.DictWriter(handle, fieldnames=['references', 'function', 'quantity_per_board', 'assembly', 'footprint', *KEYS], extrasaction='ignore')
    writer.writeheader()
    for part in selected:
        writer.writerow({**part, 'componentPrices': json.dumps(part['componentPrices'])})

battery = lookup('C5154896', 'FLY.502728.390')
housing = lookup('C157955', 'PHR-2')
contacts = lookup('C111515', 'SPH-002T-P0.5S')
thin_contacts = lookup('C160351', 'SPH-004T-P0.5S')
extras = [dict(role='Battery plug housing', references='BT1 harness', quantity_per_device=1,
               mpn='PHR-2', manufacturer='JST', code='C157955', process='Post-reflow mechanical assembly'),
          dict(role='Battery crimp contacts', references='BT1 harness', quantity_per_device=2,
               mpn='SPH-002T-P0.5S', manufacturer='JST', code='C111515',
               process='Post-reflow crimp; actual insulation OD must be 0.9–1.5 mm')]
(ROOT / 'procurement-extras.json').write_text(json.dumps(dict(
    not_pcb_placements=True, not_duplicate_bom_components=True, items=extras,
    alternative=dict(mpn='SPH-004T-P0.5S', code='C160351', quantity_per_device=2,
                     process='Instead of C111515 for qualified AWG28 wire OD0.5–0.9mm'),
    supplier_process_approval=False), indent=2) + '\n')

results = []
for units in [2, 10, 100]:
    lines = [priced_line(p, units * len(members), ','.join(r['reference'] for r in members), 'SMT bottom')
             for p, members in raw_smt]
    manual = [priced_line(battery, units, 'BT1', 'Post-reflow wired battery'),
              priced_line(housing, units, 'BT1 harness', 'Post-reflow plug housing'),
              priced_line(contacts, units * 2, 'BT1 harness', 'Post-reflow crimp contacts')]
    thin = priced_line(thin_contacts, units * 2, 'BT1 harness', 'Post-reflow thin-wire crimp alternative')
    material = sum(v['total'] for v in lines)
    post_material = sum(v['total'] for v in manual)
    packages = units * 3
    xray_rate = 1.64 if packages <= 10 else .82 if packages <= 50 else .49 if packages <= 200 else .33
    # 270 joints is a budgeting allowance for the 65-placement ECO, not a count
    # of soldered lands. The published per-board minimum still dominates it.
    # C5154896 is Standard-only. No full-device Economic eligibility is implied.
    fees = dict(setup=25.56, stencil=8.21, feeder=len(groups) * 1.53,
                xray=round(packages * xray_rate, 2),
                smt_joints_budget=round(max(units * 270 * .0016, units * .48), 2),
                fixtures=16.42 if units < 30 else 24.63 if units < 100 else 41.04,
                placement_confirmation=.45, packing_allowance=.50)
    smt_subtotal = material + sum(fees.values())
    external = dict(thermistor_103JT_025=.67 if units < 10 else .635 if units < 100 else .503,
                    speaker_AS01508MR_6_R=3.61 if units < 10 else 2.755 if units < 100 else 2.1356)
    shortages = [dict(code=v['code'], mpn=v['mpn'], needed=v['charged_quantity'], available=v['available'], shortage=v['shortage'])
                 for v in lines + manual if not v['stock_covered']]
    results.append(dict(boards=units, service='Standard single-side; post-reflow battery/harness process unquoted',
        is_supplier_quote=False, complete_device_economic_eligible=False,
        bom_source='../exports/bom.csv', bom_sha256=digest(BOM), matched_unique_types=len(groups),
        extended_fee_types=sum(p['componentLibraryType'] != 'base' and not p.get('preferredComponentFlag') for p, _ in raw_smt),
        placements_per_board=len(smt), components_batch=round(material, 2), components_each=round(material / units, 2),
        service_fee_budget=fees, component_and_service_subtotal_each=round(smt_subtotal / units, 2),
        post_reflow_material_batch=round(post_material, 4), post_reflow_material_each=round(post_material / units, 4),
        post_reflow_material_thin_contact_variant_each=round((post_material - manual[2]['total'] + thin['total']) / units, 4),
        smt_and_post_reflow_materials_plus_modeled_services_each=round((smt_subtotal + post_material) / units, 2),
        separately_sourced_material_prices_each=external, separately_sourced_material_total_each=round(sum(external.values()), 4),
        subtotal_including_external_materials_each=round((smt_subtotal + post_material) / units + sum(external.values()), 2),
        stock_covered_at_snapshot=not shortages, shortages=shortages, manual_process_cost_usd=None,
        manual_process_quote_required=['Battery lead preparation, crimp, insertion, polarity/pull inspection and mating',
            'HRO USB connector: four plated through-hole shell tabs, selective/hand solder and inspection before battery fitting',
            'Secondary handling/engineering, NTC/case fitting if requested, and lithium-battery shipping'],
        quantity_basis='SMT: max(usage + API fixed attrition + modeled extra reel attrition, API assembly minimum). Post-reflow materials use the same conservative allowance only for budgeting; confirm actual manual consumption/charges. Private purchase minimums are recorded separately.',
        service_assumptions=dict(joints_per_board_allowance=270, joints_allowance_is_exact_pad_count=False,
            previous_pre_inventory_ECO_placements=60, current_SMT_placements=len(smt), usb_through_hole_shell_joints_unquoted=4,
            minimum_smt_charge_each=.48, xray_packages_per_board_allowance=3,
            conditional_handling_batch_allowance=[0, 14.93], optional_stencil_fixture_storage_batch_allowance=[0, 9.86],
            external_sensor_speaker_prices='Retained same-day A3 supplier estimates; separate shipping and labor excluded'),
        excluded='PCB fabrication/panelization, conditional handling, storage, manual crimp, four USB through-hole shell joints, secondary processing/engineering, shipping/tax, case, wire/tape and final hand assembly. Not a complete assembled-device quote.',
        lines=lines, post_reflow_lines=manual, thin_contact_alternative=thin))

(ROOT / 'cost-estimates.json').write_text(json.dumps(results, indent=2) + '\n')
used = {p['componentCode'] for p, _ in raw_smt} | {'C5154896', 'C157955', 'C111515', 'C160351'}
audit = dict(source='../exports/bom.csv', sha256=digest(BOM), source_line_items=len(rows), smt_placements=len(smt), smt_unique_mpns=len(groups),
             all_smt_on_bottom=all(r['assembly'] == 'SMT bottom' for r in smt), exact_mpn_and_code_match=True, unmatched=[], hand_fitted=hand,
             battery_is_jlc_sourced_post_reflow_not_smt=True, mechanical_extras=extras, catalog_source='catalog-live-2026-11-06',
             snapshot_file_sha256={code + '.json': digest(CATALOG / (code + '.json')) for code in sorted(used)},
             scenario_stock_status={str(r['boards']): r['stock_covered_at_snapshot'] for r in results}, supplier_manual_process_approved=False)
(ROOT / 'bom-audit.json').write_text(json.dumps(audit, indent=2) + '\n')
repo = ROOT.parents[3]
baseline_paths = [repo / 'jlcpcb/E7-D1/controller/jlc-smt-bom.csv', repo / 'jlcpcb/module-D2/jlc-smt-bom.csv']
manufactured = {}
for path in baseline_paths:
    with path.open(newline='') as handle:
        for row in csv.DictReader(handle):
            key = (row['Manufacturer Part Number'], row['LCSC Part #'])
            manufactured.setdefault(key, []).append(dict(board=str(path.relative_to(repo)), references=row['Designator']))
types = []
for part in selected:
    key = (part['componentModelEn'], part['componentCode'])
    types.append(dict(mpn=key[0], code=key[1], a4_references=part['references'], quantity_per_device=part['quantity_per_board'],
                      matches_manufactured=key in manufactured, manufactured_uses=manufactured.get(key, [])))
reuse = dict(status='Exact identity comparison against manufactured BOMs; not an account-inventory balance',
             a4_bom_sha256=digest(BOM), baseline_bom_sha256={str(p.relative_to(repo)): digest(p) for p in baseline_paths},
             unique_smt_types=len(types), reused_unique_types=sum(p['matches_manufactured'] for p in types),
             new_unique_types=sum(not p['matches_manufactured'] for p in types),
             reused_smt_placements=sum(p['quantity_per_device'] for p in types if p['matches_manufactured']),
             total_smt_placements=len(smt), owned_inventory_quantities_verified=False, types=types)
(ROOT / 'inventory-reuse-audit.json').write_text(json.dumps(reuse, indent=2) + '\n')
for result in results:
    print(result['boards'], 'Standard: SMT+service', result['component_and_service_subtotal_each'],
          'battery/harness', result['post_reflow_material_each'], 'modeled subtotal including external sensor/speaker',
          result['subtotal_including_external_materials_each'], 'stock covered', result['stock_covered_at_snapshot'])
