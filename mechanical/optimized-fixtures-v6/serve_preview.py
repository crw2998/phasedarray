"""Serve the two standalone CAD previews on a dedicated port."""
import argparse
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit
ROOT=Path(__file__).resolve().parent
INDEX='''<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Optimized fixtures v6</title><style>body{margin:0;font:15px system-ui;background:#edf1f5;color:#17212e}nav{padding:10px 18px;background:#fff;border-bottom:1px solid #cbd4df;display:flex;align-items:center;gap:18px}select{font:inherit;padding:5px}iframe{border:0;width:100%;height:calc(100vh - 52px);display:block}</style><nav><strong>Printable fixtures · v6</strong><label>Layout <select id="layout"><option value="long-05">Long-05 · preferred prototype</option><option value="mass-04">Mass-04 · accuracy reference</option></select></label></nav><iframe id="viewer" src="/long-05" title="Interactive array fixture"></iframe><script>document.querySelector('#layout').onchange=e=>document.querySelector('#viewer').src='/'+e.target.value;</script></html>'''.encode()
class Handler(BaseHTTPRequestHandler):
 def respond(self,body=True):
  route=urlsplit(self.path).path
  if route=='/':data=INDEX
  elif route in ('/long-05','/mass-04'):
   layout=route.lstrip('/');p=ROOT/'variants'/layout/'output/preview.html'
   if not p.is_file():self.send_error(503,'Preview not generated');return
   data=p.read_bytes()
  else:self.send_error(404);return
  self.send_response(200);self.send_header('Content-Type','text/html; charset=utf-8');self.send_header('Content-Length',str(len(data)));self.send_header('Cache-Control','no-store');self.end_headers()
  if body:self.wfile.write(data)
 def do_GET(self):self.respond()
 def do_HEAD(self):self.respond(False)
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--host',default='127.0.0.1');p.add_argument('--port',type=int,default=8339);a=p.parse_args()
 print('CAD preview: '+a.host+':'+str(a.port),flush=True);ThreadingHTTPServer((a.host,a.port),Handler).serve_forever()
