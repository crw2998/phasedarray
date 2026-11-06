from pathlib import Path
import json,concurrent.futures,urllib.request
root=Path(__file__).resolve().parents[1]
urls={
'esp32-c3-mini-1.pdf':'https://www.espressif.com/documentation/esp32-c3-mini-1_datasheet_en.pdf',
'c3-layout.html':'https://docs.espressif.com/projects/esp-hardware-design-guidelines/en/latest/esp32c3/pcb-layout-design.html',
'max98357.pdf':'https://www.analog.com/media/en/technical-documentation/data-sheets/max98357a-max98357b.pdf',
'bq24072t.pdf':'https://www.ti.com/lit/ds/symlink/bq24072t.pdf',
'jst-ph.pdf':'https://www.jst-mfg.com/product/pdf/eng/ePH.pdf',
}
for p in (root/'cost/catalog-2026-11-06').glob('*.json'):
 try:d=json.loads(p.read_text());ps=(d.get('data',{}).get('componentPageInfo')or{}).get('list')or[]
 except:continue
 for x in ps:
  if x.get('componentCode')in['C778186','C318884','C882955','C5143397']:
   urls[x['componentCode']+'.pdf']=x.get('dataManualUrl')
def get(kv):
 n,u=kv;p=root/'layout/datasheets'/n
 try:
  req=urllib.request.Request(u,headers={'User-Agent':'Mozilla/5.0'})
  data=urllib.request.urlopen(req,timeout=40).read();p.write_bytes(data);return n,len(data)
 except Exception as e:return n,str(e)
with concurrent.futures.ThreadPoolExecutor(max_workers=5)as ex:
 for r in ex.map(get,urls.items()):print(r)
(root/'layout/datasheets/sources.json').write_text(json.dumps(urls,indent=2)+'\n')
