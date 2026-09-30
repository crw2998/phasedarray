#!/usr/bin/env python3
"""Estimate public-stock JLC component charges; does not create an order.

Uses the formula shown by JLC's BOM tool:
max(boards * placements + attrition, minimum assembly quantity).
The tool lists extra attrition as floor((usage - full reel quantity) * .002).
Public componentPrices are used, rather than private-library buyComponentPrices.
Fabrication, stencil, assembly, feeder fees, shipping and tax are excluded.
"""
import argparse
import csv
import json
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from decimal import Decimal, ROUND_FLOOR
from pathlib import Path
from urllib.request import Request, urlopen

API = ('https://jlcpcb.com/api/overseas-pcb-order/v1/shoppingCart/'
       'smtGood/selectSmtComponentList/v2')


def lookup(code):
    request = Request(API, data=json.dumps({
        'currentPage': 1, 'pageSize': 100, 'keyword': code,
        'presaleType': 'stock', 'searchType': 2, 'searchSource': 'search',
    }).encode(), headers={'Content-Type': 'application/json', 'Origin': 'https://jlcpcb.com'})
    with urlopen(request, timeout=30) as response:
        result = json.load(response, parse_float=Decimal)
    if result.get('code') != 200:
        raise RuntimeError(f'{code}: API error {result.get("code")}')
    parts = (result.get('data', {}).get('componentPageInfo') or {}).get('list') or []
    exact = [p for p in parts if p.get('componentCode') == code]
    if len(exact) != 1:
        return code, {'error': 'Exact code not returned by public stock search'}
    p = exact[0]
    keys = ('componentCode', 'componentModelEn', 'componentBrandEn',
            'componentSpecificationEn', 'componentLibraryType', 'stockCount',
            'canPresaleNumber', 'leastPatchNumber', 'lossNumber',
            'encapsulationNumber', 'minPurchaseNum', 'preMinPurchaseNum',
            'componentPrices', 'buyComponentPrices', 'urlSuffix')
    return code, {k: p.get(k) for k in keys}


def tier_price(tiers, quantity):
    matches = [t for t in tiers or [] if int(t['startNumber']) <= quantity
               and (int(t['endNumber']) == -1 or quantity <= int(t['endNumber']))]
    if not matches:
        raise ValueError(f'No price tier covers quantity {quantity}')
    return Decimal(str(max(matches, key=lambda t: int(t['startNumber']))['productPrice']))


def price_bom(path, boards, catalog):
    groups = defaultdict(list)
    with path.open(newline='') as handle:
        for row in csv.DictReader(handle):
            groups[row['LCSC Part #']].append(row)
    output = []
    for code, sites in sorted(groups.items()):
        part = catalog[code]
        row = {'code': code, 'mpn': sites[0]['Manufacturer Part Number'],
               'refs': ','.join(s['Designator'] for s in sites),
               'per_board': len(sites), 'boards': boards, 'usage': boards * len(sites)}
        if 'error' in part:
            row['error'] = part['error']
            output.append(row)
            continue
        if any(s['Manufacturer Part Number'] != part['componentModelEn'] for s in sites):
            row['error'] = f'MPN mismatch: API {part["componentModelEn"]}'
            output.append(row)
            continue
        required = ('lossNumber', 'leastPatchNumber', 'encapsulationNumber', 'canPresaleNumber')
        if any(part[k] is None for k in required):
            row['error'] = 'Missing quantity data'
            output.append(row)
            continue
        basic_loss = int(part['lossNumber'])
        reel = int(part['encapsulationNumber'])
        extra = int((Decimal(max(0, row['usage'] - reel)) * Decimal('.002')).to_integral_value(rounding=ROUND_FLOOR)) if reel > 0 else 0
        minimum = int(part['leastPatchNumber'])
        qty = max(row['usage'] + basic_loss + extra, minimum)
        unit = tier_price(part['componentPrices'], qty)
        row.update({'library': part['componentLibraryType'], 'minimum_assembly': minimum,
                    'basic_attrition': basic_loss, 'extra_attrition': extra,
                    'charge_quantity': qty, 'unit_usd': str(unit),
                    'total_usd': str(unit * qty),
                    'available': int(part['canPresaleNumber']),
                    'stock_sufficient': int(part['canPresaleNumber']) >= qty})
        output.append(row)
    return {'bom': str(path), 'boards': boards, 'rows': output,
            'component_total_usd': str(sum((Decimal(r['total_usd']) for r in output if 'total_usd' in r), Decimal(0))),
            'complete': not any('error' in r for r in output),
            'all_stock_sufficient': all(r.get('stock_sufficient', False) for r in output)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--controller-qty', type=int, default=2)
    parser.add_argument('--module-qty', type=int, default=2)
    parser.add_argument('--handoff', type=Path, default=Path('jlcpcb/E4-D1'))
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    if min(args.controller_qty, args.module_qty) <= 0:
        parser.error('Board quantities must be positive')
    paths = [args.handoff / name / 'jlc-smt-bom.csv' for name in ('controller', 'module')]
    codes = set()
    for path in paths:
        with path.open(newline='') as handle:
            codes.update(r['LCSC Part #'] for r in csv.DictReader(handle))
    with ThreadPoolExecutor(max_workers=6) as pool:
        catalog = dict(pool.map(lookup, sorted(codes)))
    report = {'checked_at_utc': datetime.now(timezone.utc).isoformat(), 'endpoint': API,
              'currency': 'USD', 'price_basis': 'componentPrices at calculated assembly charge quantity',
              'formula': 'max(usage + basic_attrition + extra_attrition, minimum_assembly)',
              'excluded': ['PCB fabrication', 'assembly labor', 'extended-part feeder fees',
                           'stencil', 'manual assembly and parts', 'shipping', 'tax'],
              'catalog': catalog,
              'orders': [price_bom(p, n, catalog) for p, n in zip(paths, (args.controller_qty, args.module_qty))]}
    # Two controllers require sixteen microphone modules for two complete arrays.
    report['two_complete_arrays'] = [price_bom(paths[0], 2, catalog), price_bom(paths[1], 16, catalog)]
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / 'pricing.json').write_text(json.dumps(report, indent=2, default=str) + '\n')
    fields = list(report['orders'][0]['rows'][0])
    fields += [k for r in report['orders'][0]['rows'] for k in r if k not in fields]
    fields = list(dict.fromkeys(fields))
    for label, order in zip(('controller', 'module'), report['orders']):
        with (args.out / f'{label}-pricing.csv').open('w', newline='') as handle:
            writer = csv.DictWriter(handle, fieldnames=fields, extrasaction='ignore', lineterminator='\n')
            writer.writeheader()
            writer.writerows(order['rows'])
        print(f'{label}: {order["boards"]} boards, ${order["component_total_usd"]}, complete={order["complete"]}, stock={order["all_stock_sufficient"]}')
    arrays_total = sum(Decimal(o['component_total_usd']) for o in report['two_complete_arrays'])
    print(f'Two complete arrays (2 controllers + 16 modules): ${arrays_total}')


if __name__ == '__main__':
    main()
