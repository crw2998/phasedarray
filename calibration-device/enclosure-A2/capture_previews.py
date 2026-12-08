"""Optional screenshot check of the standalone WebGL enclosure preview."""
import asyncio,json,hashlib
from pathlib import Path
from playwright.async_api import async_playwright
O=Path(__file__).resolve().parent/'output'
async def main():
 async with async_playwright() as p:
  b=await p.chromium.launch(headless=True,args=['--no-sandbox','--disable-dev-shm-usage','--use-angle=swiftshader','--enable-unsafe-swiftshader'])
  pg=await b.new_page(viewport={'width':1500,'height':1050},device_scale_factor=1);errors=[];pg.on('pageerror',lambda e:errors.append(str(e)))
  await pg.goto((O/'preview.html').as_uri(),wait_until='load')
  for mode in ['assembly','open','cover','electronics-only','back-shell','front-cover']:
   await pg.select_option('#view',mode);await pg.screenshot(path=str(O/(mode+'-preview.png')))
  await b.close();assert not errors,errors
  (O/'browser-check.json').write_text(json.dumps({'status':'PASS','screenshots':6,'javascript_errors':errors,'preview_html_sha256':hashlib.sha256((O/'preview.html').read_bytes()).hexdigest()},indent=2)+'\n')
  print('Six screenshots captured; no JavaScript errors')
asyncio.run(main())
