#!/usr/bin/env python3
"""Read JLCPCB's public component catalog for E4 replacement and source-selected MPNs.

The endpoint and request schema were obtained from JLCPCB's public parts-page
JavaScript on 2026-09-30. This is a read-only catalog lookup, not an order or a
private account inventory check. JLC may change the endpoint without notice.
"""

import json
from datetime import datetime, timezone
from urllib.request import Request, urlopen

API = ('https://jlcpcb.com/api/overseas-pcb-order/v1/shoppingCart/'
       'smtGood/selectSmtComponentList/v2')
MPNS = ('CL05A475MO5NUNC', 'SMF5.0A', 'SN74AUC1G125DCKR',
        '19-217/GHC-YR1S2/3T', 'CTL0603FGR3T', 'BMP390', 'BMP388')


def lookup(mpn):
    body = json.dumps({
        'currentPage': 1,
        'pageSize': 100,
        'keyword': mpn,
        'presaleType': 'stock',
        'searchType': 2,
        'searchSource': 'search',
    }).encode()
    req = Request(API, data=body, headers={
        'Content-Type': 'application/json',
        'Origin': 'https://jlcpcb.com',
    })
    with urlopen(req, timeout=20) as response:
        result = json.load(response)
    if result.get('code') != 200:
        raise RuntimeError(f'JLC catalog returned {result.get("code")}: {result.get("message")}')
    page = result.get('data', {}).get('componentPageInfo') or {}
    return {
        'query': mpn,
        'total': page.get('total', 0),
        'results': [
            {
                'code': p.get('componentCode'),
                'mpn': p.get('componentModelEn'),
                'manufacturer': p.get('componentBrandEn'),
                'package': p.get('componentSpecificationEn'),
                'description': p.get('describe'),
                'public_stock': p.get('stockCount'),
                'available_for_purchase': p.get('canPresaleNumber'),
                'least_patch_quantity': p.get('leastPatchNumber'),
                'loss_number': p.get('lossNumber'),
            }
            for p in page.get('list') or []
        ],
    }


if __name__ == '__main__':
    print(json.dumps({
        'checked_at_utc': datetime.now(timezone.utc).isoformat(),
        'endpoint': API,
        'queries': [lookup(mpn) for mpn in MPNS],
    }, indent=2))
