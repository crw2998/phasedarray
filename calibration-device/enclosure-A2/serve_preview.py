"""Only the enclosure preview is public; other paths return 404."""
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit
import argparse
R=Path(__file__).resolve().parent
class H(BaseHTTPRequestHandler):
 def respond(self,body=True):
  if urlsplit(self.path).path not in ['/','/enclosure-A2']:self.send_error(404);return
  p=R/'output/preview.html'
  if not p.is_file():self.send_error(503);return
  b=p.read_bytes();self.send_response(200);self.send_header('Content-Type','text/html; charset=utf-8');self.send_header('Content-Length',str(len(b)));self.send_header('Cache-Control','no-store');self.end_headers()
  if body:self.wfile.write(b)
 def do_GET(self):self.respond()
 def do_HEAD(self):self.respond(False)
if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('--host',default='127.0.0.1');p.add_argument('--port',default=8345,type=int);a=p.parse_args();print(f'A2 enclosure preview: {a.host}:{a.port}',flush=True);ThreadingHTTPServer((a.host,a.port),H).serve_forever()
