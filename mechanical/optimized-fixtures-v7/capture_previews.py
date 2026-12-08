"""Optional fast WebGL PNG capture. Requires Playwright+Chromium.

The ordinary make_previews.py also renders PNGs offline using NumPy/Pillow.
"""
import asyncio
from pathlib import Path
from playwright.async_api import async_playwright
HERE=Path(__file__).resolve().parent
OUT=HERE/'variants/long-05/output'
async def main():
 async with async_playwright() as p:
  browser=await p.chromium.launch(headless=True,args=['--no-sandbox','--disable-dev-shm-usage','--use-angle=swiftshader','--enable-unsafe-swiftshader'])
  page=await browser.new_page(viewport={'width':1500,'height':1100},device_scale_factor=1)
  errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
  await page.goto((OUT/'preview.html').as_uri(),wait_until='load')
  await page.screenshot(path=str(OUT/'assembly-preview.png'))
  await page.evaluate("for(const id of ['boards','controller','cables','hardware','ports'])document.getElementById(id).checked=false;pitch=-.9;draw()")
  await page.screenshot(path=str(OUT/'printed-frame-preview.png'))
  await page.evaluate("document.getElementById('boards').checked=true;document.getElementById('ports').checked=true;yaw=0;pitch=Math.PI/2;draw()")
  await page.screenshot(path=str(OUT/'top-view.png'))
  for name in ('side-rail-left','station-1-vertical-tower','station-3-vertical-tower','station-2-vertical-tower','crossbar-front','controller-carrier','key-male-coupon-test-only','key-receiver-coupon-test-only'):
   await page.select_option('#view',name)
   await page.screenshot(path=str(OUT/(name+'-print-view.png')))
  assert not errors,errors
  await browser.close()
  print('Captured11 PNG previews; no browser errors')
asyncio.run(main())
