"""Serve only the v8 CAD preview, never arbitrary project files."""
import argparse
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit
ROOT=Path(__file__).resolve().parent
class Handler(BaseHTTPRequestHandler):
 def respond(self,body=True):
  if urlsplit(self.path).path not in ('/','/long-05'):
   self.send_error(404);return
  p=ROOT/'variants/long-05/output/preview.html'
  if not p.is_file():self.send_error(503,'Preview being generated');return
  data=p.read_bytes();self.send_response(200)
  self.send_header('Content-Type','text/html; charset=utf-8');self.send_header('Content-Length',str(len(data)))
  self.send_header('Cache-Control','no-store');self.end_headers()
  if body:self.wfile.write(data)
 def do_GET(self):self.respond()
 def do_HEAD(self):self.respond(False)
if __name__=='__main__':
 p=argparse.ArgumentParser(description=__doc__);p.add_argument('--host',default='127.0.0.1');p.add_argument('--port',type=int,default=8343);a=p.parse_args()
 print('V8 preview on '+a.host+':'+str(a.port),flush=True)
 ThreadingHTTPServer((a.host,a.port),Handler).serve_forever()
