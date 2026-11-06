"""Read-only public JLC catalog lookup. Never places/reserves an order."""
from pathlib import Path
import concurrent.futures
import json
import sys
from urllib.request import Request, urlopen

API = 'https://jlcpcb.com/api/overseas-pcb-order/v1/shoppingCart/smtGood/selectSmtComponentList/v2'
OUT = Path(__file__).parent / 'catalog-2026-11-06'
OUT.mkdir(exist_ok=True)

def query(term):
    try:
        req = Request(API, data=json.dumps(dict(currentPage=1, pageSize=100,
            keyword=term, presaleType='stock', searchType=2, searchSource='search')).encode(),
            headers={'Content-Type':'application/json', 'Origin':'https://jlcpcb.com', 'User-Agent':'Mozilla/5.0'})
        with urlopen(req, timeout=45) as response:
            data = json.load(response)
        (OUT / (term.replace('/', '_') + '.json')).write_text(json.dumps(data, indent=2) + '\n')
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
    with concurrent.futures.ThreadPoolExecutor(max_workers=5) as pool:
        for term, result in pool.map(query, sys.argv[1:]):
            print(term, json.dumps(result), flush=True)
