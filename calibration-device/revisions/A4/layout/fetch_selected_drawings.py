from pathlib import Path
import json,concurrent.futures,urllib.request
root=Path(__file__).resolve().parents[1];wanted=['C778186','C318884','C882955','C5143397','C2838502','C910544']
urls={}
for p in (root/'cost/catalog-2026-11-06').glob('*.json'):
 try:d=json.loads(p.read_text());ps=(d.get('data',{}).get('componentPageInfo')or{}).get('list')or[]
 except:continue
 for x in ps:
  if x.get('componentCode')in wanted:urls[x['componentCode']+'.pdf']=x.get('dataManualFileAccessIdUrl')
urls['esp32-c3-mini-1.pdf']='https://documentation.espressif.com/esp32-c3-mini-1_datasheet_en.pdf'
def get(kv):
 n,u=kv
 try:
  d=urllib.request.urlopen(urllib.request.Request(u,headers={'User-Agent':'Mozilla/5.0'}),timeout=40).read()
  if not d.startswith(b'%PDF'):return n,'NOTPDF'
  (root/'layout/datasheets'/n).write_bytes(d);return n,len(d)
 except Exception as e:return n,str(e)
with concurrent.futures.ThreadPoolExecutor(max_workers=6)as ex:
 for r in ex.map(get,urls.items()):print(r)
