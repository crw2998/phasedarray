#!/usr/bin/env python3
"""Expose only the A3 CAD preview and an explicit list of printable/CAD artifacts."""
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit
import argparse,mimetypes
R=Path(__file__).resolve().parent
ALLOWED={name:R/'output'/name for name in ['back-shell.stl','front-cover.stl','rear-cap.stl','assembly-reference.step','calibration-source-A3-enclosure.FCStd','orientation-guide.svg']}
ALLOWED['calibration-source-A3-enclosure-print-package.zip']=R/'calibration-source-A3-enclosure-print-package.zip'
ALLOWED.update({'':R/'output/preview.html','enclosure-A3':R/'output/preview.html'})
class H(BaseHTTPRequestHandler):
 def respond(self,body=True):
  p=ALLOWED.get(urlsplit(self.path).path.lstrip('/'))
  if p is None:self.send_error(404);return
  if not p.is_file():self.send_error(503);return
  b=p.read_bytes();typ={'.html':'text/html; charset=utf-8','.svg':'image/svg+xml','.stl':'model/stl','.step':'application/step','.zip':'application/zip'}.get(p.suffix,'application/octet-stream')
  self.send_response(200);self.send_header('Content-Type',typ);self.send_header('Content-Length',str(len(b)));self.send_header('Cache-Control','no-store')
  if p.suffix not in ['.html','.svg']:self.send_header('Content-Disposition','attachment; filename="'+p.name+'"')
  self.end_headers()
  if body:self.wfile.write(b)
 def do_GET(self):self.respond()
 def do_HEAD(self):self.respond(False)
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--host',default='127.0.0.1');p.add_argument('--port',default=8347,type=int);a=p.parse_args();print(f'A3 enclosure preview: {a.host}:{a.port}',flush=True);ThreadingHTTPServer((a.host,a.port),H).serve_forever()
