"""Read-only public JLC catalog lookup. Never places/reserves an order."""
from pathlib import Path
import concurrent.futures
import argparse
from datetime import datetime, timezone
import json
import sys
import time
from urllib.request import Request, urlopen

API = 'https://jlcpcb.com/api/overseas-pcb-order/v1/shoppingCart/smtGood/selectSmtComponentList/v2'
OUT = Path(__file__).parent / 'catalog-live-2026-11-06'
OUT.mkdir(exist_ok=True)
DELAY = 0

def query(term):
    try:
        if DELAY:
            time.sleep(DELAY)
        req = Request(API, data=json.dumps(dict(currentPage=1, pageSize=100,
            keyword=term, presaleType='stock', searchType=2, searchSource='search')).encode(),
            headers={'Content-Type':'application/json', 'Origin':'https://jlcpcb.com', 'User-Agent':'Mozilla/5.0'})
        with urlopen(req, timeout=45) as response:
            data = json.load(response)
        (OUT / (term.replace('/', '_') + '.json')).write_text(json.dumps(data, indent=2) + '\n')
        if data.get('code') not in (None, 200, '200') and not data.get('success', False):
            raise ValueError(f"Catalog response: {data.get('code')} {data.get('message')}")
        parts = (data.get('data', {}).get('componentPageInfo') or {}).get('list') or []
        def tier(p, qty):
            return next((v['productPrice'] for v in p.get('componentPrices', []) if v['startNumber'] <= qty and (v['endNumber'] == -1 or v['endNumber'] >= qty)), None)
        return term, [dict(code=p.get('componentCode'), mpn=p.get('componentModelEn'), maker=p.get('componentBrandEn'),
            package=p.get('componentSpecificationEn'), available=p.get('canPresaleNumber'), stock=p.get('stockCount'),
            minimum=p.get('leastPatchNumber'), loss=p.get('lossNumber'), library=p.get('componentLibraryType'),
            preferred=p.get('isPreferential'), p1=tier(p, 1), p10=tier(p,10), p100=tier(p,100)) for p in parts[:20]]
    except Exception as exc:
        return term, dict(error=str(exc))

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('terms', nargs='*')
    parser.add_argument('--bom', type=Path, help='Query every exact JLC code in this BOM')
    parser.add_argument('--output', type=Path, default=OUT)
    parser.add_argument('--workers', type=int, default=2)
    parser.add_argument('--delay', type=float, default=0.5, help='Pause before each request; retry rate-limited terms gently')
    args = parser.parse_args()
    OUT = args.output
    DELAY = args.delay
    OUT.mkdir(parents=True, exist_ok=True)
    terms = list(args.terms)
    if args.bom:
        import csv
        with args.bom.open(newline='') as handle:
            terms += [row['lcsc'] for row in csv.DictReader(handle) if row['lcsc']]
    terms = list(dict.fromkeys(terms))
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
        for term, result in pool.map(query, terms):
            print(term, json.dumps(result), flush=True)
    files = sorted(path.name for path in OUT.glob('*.json') if path.name != 'snapshot.json')
    (OUT / 'snapshot.json').write_text(json.dumps(dict(
        queried_at=datetime.now(timezone.utc).isoformat(), endpoint=API,
        request=dict(presaleType='stock', searchType=2, searchSource='search'),
        last_run_terms=terms, response_files=files,
        scope='Read-only public catalog searches; no inventory reserved or order created'), indent=2) + '\n')
