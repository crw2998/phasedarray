"""Price the authoritative schematic BOM against saved public catalog responses.

No network/order writes. Quantities are read from ../exports/bom.csv, not copied
into this script. Service fees remain an explicit estimate until factory review.
"""
from pathlib import Path
import csv
import hashlib
import json
import math

ROOT = Path(__file__).parent
catalog = {}
for path in sorted((ROOT / 'catalog-2026-11-06').glob('*.json')):
    data = json.loads(path.read_text())
    for item in (data.get('data', {}).get('componentPageInfo') or {}).get('list') or []:
        catalog[item['componentCode']] = item

BOM = ROOT.parent / 'exports' / 'bom.csv'
bom_hash = hashlib.sha256(BOM.read_bytes()).hexdigest()
with BOM.open(newline='') as handle:
    bom_rows = list(csv.DictReader(handle))
smt_rows = [row for row in bom_rows if row['assembly'].startswith('SMT')]
hand_rows = [row for row in bom_rows if not row['assembly'].startswith('SMT')]
groups = {}
for row in smt_rows:
    code = row['lcsc']
    if not code or code not in catalog:
        raise ValueError(f"No saved catalog match for {row['reference']}: {code}")
    if row['manufacturer_part'] != catalog[code]['componentModelEn']:
        raise ValueError(f"Exact MPN mismatch for {row['reference']}: {row['manufacturer_part']} vs {catalog[code]['componentModelEn']}")
    groups.setdefault(code, []).append(row)
if len(smt_rows) != 60 or len(groups) != 30 or len(hand_rows) != 2:
    raise ValueError('Schematic BOM changed; review counts and update audit expectations before repricing')

KEYS = ['componentCode','componentModelEn','componentBrandEn','componentSpecificationEn',
        'componentLibraryType','preferredComponentFlag','stockCount','canPresaleNumber',
        'leastPatchNumber','lossNumber','encapsulationNumber','minPurchaseNum','preMinPurchaseNum',
        'componentPrices','dataManualOfficialLink','dataManualUrl','urlSuffix']
selected = []
for code, rows in groups.items():
    item = catalog[code]
    selected.append(dict(function=' / '.join(dict.fromkeys(row['value'] for row in rows)),
        references=','.join(row['reference'] for row in rows), quantity_per_board=len(rows),
        assembly=rows[0]['assembly'], footprint=rows[0]['footprint'],
        status='exact MPN and JLC code matched to frozen schematic BOM',
        **{key:item.get(key) for key in KEYS}))
(ROOT / 'selected-parts.json').write_text(json.dumps(selected, indent=2)+'\n')

with (ROOT / 'selected-parts.csv').open('w', newline='') as handle:
    fields = ['references','function','quantity_per_board','assembly','footprint','componentCode','componentModelEn','componentBrandEn',
              'componentSpecificationEn','componentLibraryType','preferredComponentFlag','stockCount',
              'canPresaleNumber','leastPatchNumber','lossNumber','encapsulationNumber','minPurchaseNum',
              'preMinPurchaseNum','componentPrices']
    writer = csv.DictWriter(handle, fieldnames=fields, extrasaction='ignore')
    writer.writeheader()
    for row in selected:
        writer.writerow({**row,'componentPrices':json.dumps(row['componentPrices'])})

def price_at(item, quantity):
    return next(t['productPrice'] for t in item['componentPrices']
                if t['startNumber']<=quantity and (t['endNumber']==-1 or t['endNumber']>=quantity))

results = []
for units in [2,10,100]:
    lines = []
    for item in selected:
        need = units * item['quantity_per_board']
        reel = item.get('encapsulationNumber') or 0
        extra = math.floor(max(0, need-reel)*.002) if reel else 0
        order = max(need + (item.get('lossNumber') or 0) + extra, item.get('leastPatchNumber') or 0)
        unit_price = price_at(item, order)
        if order > item['canPresaleNumber']:
            raise ValueError(f"Insufficient public assembly stock for {item['componentCode']}: need {order}, available {item['canPresaleNumber']}")
        lines.append(dict(code=item['componentCode'],mpn=item['componentModelEn'],references=item['references'],needed=need,charged_quantity=order,
                          unit_price=unit_price,total=round(order*unit_price,4)))
    material = sum(line['total'] for line in lines)
    extended = sum(item['componentLibraryType']!='base' and not item.get('preferredComponentFlag') for item in selected)
    # Budget three underside/hidden-termination packages per PCB for X-ray.
    packages = units*3
    xray_rate = 1.64 if packages<=10 else .82 if packages<=50 else .49 if packages<=200 else .33
    for service in (['Economic','Standard'] if units<=50 else ['Standard']):
        economic = service == 'Economic'
        fees = dict(setup=8.18 if economic else 25.56, stencil=1.53 if economic else 8.21,
                    feeder=extended*3.07 if economic else len(selected)*1.53,
                    xray=round(packages*xray_rate,2),
                    smt_joints_budget=round(units*250*.0016,2),
                    fixtures=0 if economic else (16.42 if units<30 else 41.04),
                    placement_confirmation=0 if economic else .45)
        known_subtotal = material+sum(fees.values())
        external_unit_prices = dict(battery_Adafruit_4237=5.95 if units<10 else 5.36 if units<100 else 4.76,
            thermistor_103JT_025=.67 if units<10 else .635 if units<100 else .503,
            speaker_AS01508MR_6_R=3.61 if units<10 else 2.755 if units<100 else 2.1356)
        results.append(dict(boards=units,service=service+' single-side; process compatibility conditional',
            is_supplier_quote=False,
            quantity_basis='Public assembly-stock allowance: max(usage + fixed API attrition + modeled extra reel attrition, API assembly minimum); not private-inventory purchase quantities or a guaranteed final-order formula',
            bom_source='../exports/bom.csv',bom_sha256=bom_hash,
            matched_unique_types=len(selected),extended_fee_types=extended,placements_per_board=len(smt_rows),
            components_batch=round(material,2),components_each=round(material/units,2),
            service_fee_budget=fees,component_and_service_subtotal_each=round(known_subtotal/units,2),
            service_assumptions=dict(joints_per_board_allowance=250,xray_packages_per_board_allowance=3,
                conditional_handling_batch_allowance=[0,0] if economic else [0,14.93]),
            separately_sourced_material_prices_each=external_unit_prices,
            separately_sourced_material_total_each=round(sum(external_unit_prices.values()),4),
            subtotal_including_external_materials_each=round(known_subtotal/units+sum(external_unit_prices.values()),2),
            excluded='PCB fabrication/panelization, conditional handling, shipping, tax, printed case, wiring/tape and hand assembly; final upload quote may differ',lines=lines))
(ROOT / 'cost-estimates.json').write_text(json.dumps(results,indent=2)+'\n')
(ROOT / 'bom-audit.json').write_text(json.dumps(dict(source='../exports/bom.csv',sha256=bom_hash,
    source_line_items=len(bom_rows),smt_placements=len(smt_rows),smt_unique_mpns=len(selected),
    all_smt_on_bottom=all(row['assembly']=='SMT bottom' for row in smt_rows),
    exact_mpn_and_code_match=True,unmatched=[],hand_fitted=hand_rows,
    battery_is_separately_sourced_not_in_smt_bom=True),indent=2)+'\n')
for row in results:
    print(row['boards'],row['service'],'components_each',row['components_each'],'component+service_each',row['component_and_service_subtotal_each'], 'external_materials_each',row['separately_sourced_material_total_each'])
